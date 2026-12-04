#!/usr/bin/env python3
"""本末 M0701A111 RS-485 单电机空载台架测试。仅依赖 Linux 和 Python 标准库。"""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import select
import signal
import stat
import sys
import termios
import time


STATUS = 0x74
DRIVE = 0x64
LEGACY_HEADER = 0xC8
SPEED_MODE = 0x02
MODES = {0x01: "电流环", SPEED_MODE: "速度环", 0x03: "位置环"}
PL2303GC = "067b:23a3"
FRAME_SIZE = 10
MAX_RPM = 30
MAX_SECONDS = 2.0
RAMP = 100  # 每变化 1 rpm 用 10 ms；见 M0701A111 规格书。
PERIOD = 0.05
SERIAL_ERRORS = (OSError, termios.error)


class MotorError(Exception):
    pass


class ReplyTimeout(MotorError):
    pass


def crc8(data):
    """CRC-8/MAXIM：按低位处理，多项式 0x31 的反射形式为 0x8C。"""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x8C if crc & 1 else 0)
    return crc


def frame(address, command, payload=b""):
    body = bytes((address, command)) + payload.ljust(7, b"\0")
    return body + bytes((crc8(body),))


def speed_frame(motor_id, rpm, ramp=0):
    return frame(motor_id, DRIVE, rpm.to_bytes(2, "big", signed=True) + bytes((0, 0, ramp)))


def signed(data):
    return int.from_bytes(data, "big", signed=True)


def hexstr(data):
    return data.hex(" ").upper()


@dataclass(frozen=True)
class Adapter:
    path: Path
    usb_id: str
    driver: str


def usb_ports():
    adapters = []
    for tty in sorted(Path("/sys/class/tty").glob("ttyUSB*")):
        path = Path("/dev") / tty.name
        if not path.exists():
            continue
        usb_id = "未知 USB ID"
        for dev in (tty / "device").resolve().parents:
            try:
                vendor = (dev / "idVendor").read_text().strip()
                product = (dev / "idProduct").read_text().strip()
            except OSError:
                continue
            usb_id = f"{vendor}:{product}"
            break
        driver = (tty / "device" / "driver").resolve().name
        adapters.append(Adapter(path, usb_id, driver))
    return adapters


def choose_port(explicit):
    if explicit:
        return Path(explicit)
    matches = [adapter.path for adapter in usb_ports() if adapter.usb_id == PL2303GC]
    if len(matches) == 1:
        return matches[0]
    raise MotorError(
        "没找到 PL2303GC 串口（067b:23a3）。请把转换器的 USB 插到运行本程序的设备上，再运行 ports。"
        if not matches
        else "检测到多个 PL2303GC，请运行 ports 后用 --port 指定目标串口。"
    )


@contextmanager
def serial_port(path):
    if not stat.S_ISCHR(path.stat().st_mode):
        raise MotorError(f"{path} 不是字符设备。")
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    locked = False
    try:
        fcntl.ioctl(fd, termios.TIOCEXCL)
        locked = True
        config = termios.tcgetattr(fd)
        config[:6] = [
            0, 0, termios.CS8 | termios.CLOCAL | termios.CREAD, 0,
            termios.B115200, termios.B115200,
        ]
        config[6][termios.VMIN] = 0
        config[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW, config)
        yield fd
    finally:
        if locked:
            try:
                fcntl.ioctl(fd, termios.TIOCNXCL)
            except OSError:
                pass  # 设备可能已经拔掉；仍需关闭文件描述符。
        os.close(fd)


def matching_reply(buffer, request, motor_id, codes, on_drive=None, *, on_status=None):
    while len(buffer) >= FRAME_SIZE:
        candidate = bytes(buffer[:FRAME_SIZE])
        if candidate == request:
            # 有些转换器回显自己的发送数据；回显不是电机应答。
            del buffer[:FRAME_SIZE]
        elif candidate[0] == motor_id and candidate[1] in codes and crc8(candidate[:-1]) == candidate[-1]:
            return candidate
        else:
            observe = on_drive if candidate[1] == DRIVE else on_status if candidate[1] == STATUS else None
            if (observe is not None and candidate[0] == motor_id
                    and crc8(candidate[:-1]) == candidate[-1]):
                del buffer[:FRAME_SIZE]
                observe(candidate)
            else:
                del buffer[0]
    return None


def exchange(fd, request, motor_id, codes, timeout=0.18, *, record=None, on_drive=None, on_status=None):
    deadline = time.monotonic() + timeout
    termios.tcflush(fd, termios.TCIFLUSH)
    pending = memoryview(request)
    while pending:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
            raise ReplyTimeout(f"串口写入超时：{hexstr(request)}")
        try:
            count = os.write(fd, pending)
        except BlockingIOError:
            continue
        if record:
            record("TX", hexstr(pending[:count]))
        pending = pending[count:]
    incoming = bytearray()
    trace = bytearray()
    while (remaining := deadline - time.monotonic()) > 0 and select.select([fd], [], [], remaining)[0]:
        try:
            chunk = os.read(fd, 128)
        except BlockingIOError:
            continue
        if not chunk:
            raise MotorError("串口已断开。")
        if record:
            record("RX", hexstr(chunk))
        incoming.extend(chunk)
        trace.extend(chunk)
        del trace[:-48]
        reply = matching_reply(incoming, request, motor_id, codes, on_drive, on_status=on_status)
        if reply is not None:
            if record:
                record("匹配回包", hexstr(reply))
            return reply
    message = f"无有效回包；发送 {hexstr(request)}，接收 {hexstr(trace) or '无数据'}"
    if record:
        record("超时", message)
    raise ReplyTimeout(message)


def status(fd, motor_id):
    # 按 ID 查询可能只回显功能码 0x74；规格书的 C8 查询可返回模式字节。
    # C8 只用于单电机台架的只读查询，从不用于发出转动命令。
    direct = None
    try:
        direct = exchange(fd, frame(motor_id, STATUS), motor_id, (STATUS, *MODES), 0.3)
    except ReplyTimeout as exc:
        direct_error = exc
    if direct and (direct[1] in MODES or direct[8]):
        return direct
    try:
        return exchange(fd, frame(LEGACY_HEADER, STATUS), motor_id, MODES, 0.3)
    except ReplyTimeout as exc:
        if direct is not None:
            return direct
        raise ReplyTimeout(
            f"电机 ID {motor_id} 未应答。按 ID 查询：{direct_error}；C8 查询：{exc}"
        ) from exc


def print_status(reply):
    temp = signed(reply[6:7])
    print(
        f"电机 ID {reply[0]}，模式：{MODES.get(reply[1], '未返回')}，"
        f"实测转速 {signed(reply[4:6])} rpm，绕组温度 {temp} °C，故障码 0x{reply[8]:02X}",
        flush=True,
    )
    print(f"回包：{hexstr(reply)}", flush=True)


def check_fault(reply):
    if reply[8]:
        raise MotorError(f"电机报告故障码 0x{reply[8]:02X}；回包：{hexstr(reply)}")


def stop_and_check(fd, motor_id):
    zero = speed_frame(motor_id, 0, RAMP)
    last = "尚无有效转速反馈"
    consecutive = 0
    for _ in range(5):
        try:
            reply = exchange(fd, zero, motor_id, (DRIVE, SPEED_MODE), 0.15)
            check_fault(reply)
            rpm = signed(reply[4:6])
            last = f"最后一次反馈转速 {rpm} rpm"
            consecutive = consecutive + 1 if abs(rpm) <= 1 else 0
            if consecutive == 2:
                return rpm
        except (*SERIAL_ERRORS, MotorError) as exc:
            consecutive = 0
            last = str(exc)
        time.sleep(PERIOD)
    raise MotorError(f"未能确认停转，请立即切断电机的独立电源。{last}")


def jog(fd, motor_id, rpm, seconds, interrupted):
    initial = status(fd, motor_id)
    print_status(initial)
    check_fault(initial)
    if initial[1] != SPEED_MODE:
        raise MotorError("没有确认电机处于速度环，不发送转动指令。")
    if abs(signed(initial[4:6])) > 1:
        raise MotorError("电机反馈仍在转动，不进行试转。")

    command = speed_frame(motor_id, rpm, RAMP)
    attempted = False
    last_rpm = None
    print(f"试转设定：{rpm} rpm，最长 {seconds:g} 秒。", flush=True)
    deadline = time.monotonic() + seconds
    try:
        while not interrupted() and time.monotonic() < deadline:
            attempted = True
            reply = exchange(fd, command, motor_id, (DRIVE, SPEED_MODE))
            check_fault(reply)
            last_rpm = signed(reply[4:6])
            if abs(last_rpm) > abs(rpm) + 10:
                raise MotorError(f"反馈速度异常（{last_rpm} rpm），结束试转。")
            delay = min(PERIOD, deadline - time.monotonic())
            if delay <= 0.01:
                break
            time.sleep(delay)
    finally:
        if attempted:
            stopped_rpm = stop_and_check(fd, motor_id)
            print(f"已发送零速，电机连续两次回报接近 0 rpm（末次 {stopped_rpm} rpm）。", flush=True)
    if last_rpm is not None:
        print(f"最后一次试转反馈：{last_rpm} rpm。", flush=True)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("ports", help="列出 USB 串口，不打开串口")
    for name, help_text in (("probe", "只读查询状态，不让电机转动"), ("jog", "短时低速空载试转")):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("--port", help="如 /dev/ttyUSB0；默认自动选唯一的 PL2303GC")
        sub.add_argument("--id", type=int, default=1, help="电机 ID，默认 1")
        if name == "jog":
            sub.add_argument("--rpm", type=int, default=10, help="目标转速，默认 10；最多正反 30 rpm")
            sub.add_argument("--seconds", type=float, default=1.0, help="默认 1 秒，最多 2 秒")
            sub.add_argument("--confirm", action="store_true", required=True, help="已固定定子、卸载并能立即断电")
    args = parser.parse_args(argv)
    if args.command != "ports" and not (1 <= args.id <= 254 and args.id != LEGACY_HEADER):
        parser.error("电机 ID 应为 1–254，不能为兼容查询保留地址 200。")
    if args.command == "jog":
        if not 1 <= abs(args.rpm) <= MAX_RPM:
            parser.error("试转转速绝对值必须在 1–30 rpm。")
        if not 0.1 <= args.seconds <= MAX_SECONDS:
            parser.error("试转时长必须在 0.1–2 秒。")
    return args


def main(argv=None):
    args = parse(argv)
    if args.command == "ports":
        ports = usb_ports()
        for info in ports:
            print(f"{info.path}\tUSB {info.usb_id}\t驱动 {info.driver}")
        if not ports:
            print("未检测到 /dev/ttyUSB*。请先插入 USB 转 RS-485 模块，再运行 ports。")
        return 0 if ports else 1

    received_signal = 0

    def interrupt(signum, _):
        nonlocal received_signal
        received_signal = signum

    try:
        if args.command == "jog":
            for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(signum, interrupt)
        port = choose_port(args.port)
        print(f"串口：{port}，115200 8N1，无流控。", flush=True)
        with serial_port(port) as fd:
            if args.command == "probe":
                reply = status(fd, args.id)
                print_status(reply)
                check_fault(reply)
            else:
                jog(fd, args.id, args.rpm, args.seconds, lambda: received_signal)
        return 128 + received_signal if received_signal else 0
    except PermissionError as exc:
        print(f"串口权限不足：{exc}。确认当前用户在 dialout 组内，改组后需要重新登录。", file=sys.stderr)
    except (*SERIAL_ERRORS, MotorError) as exc:
        print(f"操作未完成：{exc}", file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
