#!/usr/bin/env python3
"""M0701A111 单电机台架：持续输出小正向转矩；需与 m0701a.py 放在同一目录。"""

import argparse
from datetime import datetime
import os
import signal
import sys
import time
from pathlib import Path

import m0701a as m


CURRENT = 1
ID = 1
# M0701A111 V1.3.2，第 9、14 页；给定值是电流，不是测力计读数。
DEFAULT_NM = 0.10
NM_PER_AMP = 0.65
RAW_PER_AMP = 32767 / 8
MAX_AMPS = 1.0
MAX_NM = NM_PER_AMP * MAX_AMPS
MODE_CHECK_PERIOD = .25
MODE_REPLY_TIMEOUT = .18


def raw_target(nm):
    if not 0 <= nm <= MAX_NM:
        raise ValueError(f"--torque-nm 必须是 0 至 {MAX_NM:g} 之间的有限数值（N·m）")
    # 边界处向下取整，避免最大给定因量化而超过 1 A。
    return min(round(nm / NM_PER_AMP * RAW_PER_AMP), int(MAX_AMPS * RAW_PER_AMP))


def guard(reply, record=None):
    amps = m.signed(reply[2:4]) / RAW_PER_AMP
    if record:
        record("反馈", f"类型={m.MODES.get(reply[1], '驱动反馈')} 电流={amps:+.5f} A "
               f"转速={m.signed(reply[4:6])} rpm 故障码=0x{reply[8]:02X}")
    m.check_fault(reply)
    if abs(amps) > MAX_AMPS:
        raise m.MotorError(f"反馈电流 {amps:+.5f} A，绝对值超过 1 A")


class ModeReader:
    """确认当前模式；迟到的驱动帧或无模式的状态帧只用于判断链路和故障。"""
    def __init__(self, fd, stopping, record):
        self.fd, self.stopping, self.record = fd, stopping, record
        self.preferred = m.LEGACY_HEADER

    def read(self, *, startup=False):
        if self.stopping():
            return None
        other_feedback = set()

        def observe(reply):
            guard(reply, self.record)
            other_feedback.add(reply[1])

        def query(address, timeout):
            reply = m.exchange(self.fd, m.frame(address, m.STATUS), ID, m.MODES, timeout,
                               record=self.record, on_drive=observe, on_status=observe)
            # 下次先用能返回实际模式的查询格式，不反复等待不适配的格式超时。
            self.preferred = address
            return reply

        first_addr = self.preferred
        try:
            return query(first_addr, MODE_REPLY_TIMEOUT)
        except m.ReplyTimeout as exc:
            if self.stopping():
                return None
            # 启动尚无非零给定，可只读重查。运行中完全没有有效反馈，仍按失联停止。
            if not (startup or other_feedback):
                raise
            errors = [str(exc)]

        if self.record:
            detail = "、".join(f"0x{code:02X}" for code in sorted(other_feedback))
            self.record("模式补查", f"{'仅收到 '+detail if detail else '启动查询无有效回包'}，"
                        "未确认模式，暂不发驱动指令；补查两种地址")
        other_addr = ID if first_addr == m.LEGACY_HEADER else m.LEGACY_HEADER
        # 共用原有 180 ms 补查预算；仍未确认实际模式就退出，不凭 0x64 继续发力。
        for address in (other_addr, first_addr):
            if self.stopping():
                return None
            try:
                reply = query(address, MODE_REPLY_TIMEOUT / 2)
            except m.ReplyTimeout as exc:
                errors.append(str(exc))
            else:
                if self.record:
                    self.record("模式补查结果", f"{address:02X} 74 确认是{m.MODES[reply[1]]}")
                return reply
        raise m.ReplyTimeout("补查仍未确认电机模式：" + "；".join(errors))


def drive(fd, value, modes=(m.DRIVE, CURRENT), record=None):
    if record:
        record("驱动给定", f"raw={value}")
    return m.exchange(fd, m.frame(ID, m.DRIVE, value.to_bytes(2, "big", signed=True)), ID, modes,
                      record=record)


def send_zero(fd, record=None):
    # 不判断卸力电流范围，只要求可区别于本地回显的电机应答。
    for _ in range(5):
        try:
            return drive(fd, 0, (m.DRIVE, CURRENT, m.SPEED_MODE), record)
        except (*m.SERIAL_ERRORS, m.MotorError) as exc:
            last = str(exc)
            if record:
                record("零指令失败", last)
        time.sleep(m.PERIOD)
    raise m.MotorError(f"零指令未获有效应答，请立即切断电机独立电源！{last}")


def run(fd, stopping, record=None, *, torque_nm=DEFAULT_NM, live_target=None, on_encoder=None, on_ready=None,
        on_given=None):
    target = raw_target(torque_nm)
    step = max(1, min(target, raw_target(DEFAULT_NM)) // 20)
    mode = ModeReader(fd, stopping, record)
    initial = mode.read(startup=True)
    if initial is None:
        return
    if initial[1] not in (m.SPEED_MODE, CURRENT):
        raise m.MotorError("未知或不支持的启动模式，不发送驱动指令")
    try:
        guard(initial, record)
        if stopping():
            return
        guard(send_zero(fd, record), record)
        if initial[1] != CURRENT:
            # 模式帧末字节是模式而非 CRC；不同固件可能不应答。
            switch = bytes([ID, 0xA0, 0, 0, 0, 0, 0, 0, 0, CURRENT])
            for _ in range(5):
                if stopping():
                    return
                try:
                    ack = m.exchange(fd, switch, ID, (0xA0,), 0.05, record=record)
                    m.check_fault(ack)
                except m.ReplyTimeout:
                    pass
        r = mode.read(startup=True)
        if r is None:
            return
        guard(r, record)
        if r[1] != CURRENT:
            raise m.MotorError("未确认电流环；不输出转矩")
        if on_ready is not None and not stopping():
            on_ready()  # 先收到零指令应答并确认电流环，再接受实时设定。
        value = 0
        next_check = time.monotonic() + MODE_CHECK_PERIOD  # 刚确认过，不在第一帧驱动前重复查询。
        while not stopping():
            if time.monotonic() >= next_check:
                r = mode.read()
                if r is None:
                    break
                guard(r, record)
                if r[1] != CURRENT:
                    raise m.MotorError("电机退出电流环")
                next_check = time.monotonic() + MODE_CHECK_PERIOD
            if stopping():
                break
            if live_target is not None:
                target = raw_target(live_target())
                step = max(1, raw_target(DEFAULT_NM) // 20)
            # 提升给定沿用缓升；降低给定（包括零）不排队。
            value = min(target, value + step)
            reply = drive(fd, value, record=record)
            guard(reply, record)
            if on_given is not None:
                on_given(value * NM_PER_AMP / RAW_PER_AMP)  # 已获应答的给定，不是实测力矩。
            if on_encoder is not None:
                # 规格书 V1.3.2 第 8–9 页：0x64 的 DATA[6:8] 为角度；
                # 模式反馈相同位置含温度，绝不能按 16 位角度解析。
                if reply[1] == m.DRIVE:
                    angle = int.from_bytes(reply[6:8], "big")
                    if angle > 32767:
                        raise m.MotorError("驱动反馈角度越界")
                    on_encoder(time.monotonic(), angle, m.signed(reply[4:6]))
            time.sleep(m.PERIOD)
    except (*m.SERIAL_ERRORS, m.MotorError) as exc:
        if record:
            record("中止原因", str(exc))
        raise
    finally:
        zero_reply = send_zero(fd, record)
        if zero_reply[8]:
            raise m.MotorError(f"零指令应答含故障码 0x{zero_reply[8]:02X}，请切断电机电源")
        message = "零指令已获应答；未验证实际卸力，不等于断电或刹车。"
        if record:
            record("结束置零", message)
        print(message, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", default="/dev/ttyUSB0")
    p.add_argument("--torque-nm", type=float, default=DEFAULT_NM, metavar="N·m",
                   help=f"正向目标力矩，0 至 {MAX_NM:g} N·m；默认 {DEFAULT_NM:.2f} N·m")
    p.add_argument("--log-dir", type=Path, default=Path(__file__).resolve().parent / "log",
                   help="日志目录，默认在脚本旁的 log/ 下")
    p.add_argument("--confirm", action="store_true", required=True,
                   help="确认型号、单电机防护台架、无绳无人接触、可立即硬断电")
    args = p.parse_args()
    try:
        target = raw_target(args.torque_nm)
    except ValueError as exc:
        p.error(str(exc))
    stopped = 0

    def stop(signum, _):
        nonlocal stopped
        stopped = signum

    for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        args.log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        path = args.log_dir / f"constant_torque-{stamp}-{os.getpid()}.log"
        with path.open("x", encoding="utf-8", buffering=1) as log:
            print(f"本次日志：{path}", flush=True)
            failed = False

            def record(event, data):
                nonlocal failed
                if failed:
                    return
                try:
                    log.write(f"{datetime.now().astimezone().isoformat(timespec='milliseconds')} "
                              f"{event} {data}\n")
                except OSError as exc:
                    # 日志故障也要结束运行，但不能妨碍 finally 尝试发零。
                    failed = True
                    print(f"日志写入失败：{exc}", file=sys.stderr, flush=True)

            message = (f"{args.port}，ID {ID}，正向目标 {args.torque_nm:g} N·m，"
                       f"电流给定约 {target / RAW_PER_AMP:.4f} A；Ctrl+C 请求卸力。")
            print(message, flush=True)
            record("启动", f"{message} 目标 raw={target}，电流上限 {MAX_AMPS} A")
            if failed:
                return 1
            try:
                with m.serial_port(Path(args.port)) as fd:
                    run(fd, lambda: stopped or failed, record, torque_nm=args.torque_nm)
            except (*m.SERIAL_ERRORS, m.MotorError) as exc:
                record("异常退出", str(exc))
                print(f"未启动或已中止：{exc}", file=sys.stderr, flush=True)
                return 1
            record("退出", signal.Signals(stopped).name if stopped else "正常结束")
            return int(failed)
    except OSError as exc:
        print(f"无法创建或保存运行日志：{exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
