#!/usr/bin/env python3
"""旋钮屏直连单电机空载台架；默认预演，不打开电机串口。"""
import argparse
import fcntl
import json
from pathlib import Path
import signal
import struct
import sys
import termios
import threading
import time

from bridge_state import Decoder, State, TOGGLE, selector_probe

HERE = Path(__file__).resolve().parent
PROBE = selector_probe()
LEASE = .25
SESSION = 60.


def torque(step):
    if type(step) is not int or not 0 <= step <= 50:
        raise ValueError("目标档位必须为 0–50")
    return step * 8 / 1000


class Knob:
    """只接受物理编码器查询应答和双击，不接受手机或模拟目标。"""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.step = 0
        self.index = self.last = self.still = self.started = None
        self.reason = None

    def stop(self, reason):
        with self.lock:
            if not self.reason:
                self.reason = reason

    def stopped(self):
        with self.lock:
            now = self.clock()
            if self.started is not None:
                if now - self.last >= LEASE:
                    self.stop("旋钮通信超时")
                elif now - self.started >= SESSION:
                    self.stop("本次调试已满 60 秒")
            return bool(self.reason)

    def target(self):
        with self.lock:
            return 0. if self.stopped() or self.started is None else torque(self.step)

    def sample(self, index):
        with self.lock:
            now = self.clock()
            if self.stopped():
                return
            if not 0 <= index < 16:
                self.stop("无效的编码器索引")
                return
            if self.last is None or now - self.last >= LEASE:
                self.step, self.index, self.still = 0, index, now
            distance = (index - self.index + 8) % 16 - 8
            # 过快或方向不可靠时宁可结束，不猜测指令。
            if abs(distance) > 3:
                self.stop("旋转跨档过多，无法可靠判向")
                return
            if distance:
                self.still = now
            self.step = max(0, min(50, self.step + distance))
            self.index, self.last = index, now

    def click(self):
        with self.lock:
            now = self.clock()
            if self.stopped():
                return
            if self.started is not None:
                self.stop("收到停止双击")
            elif (self.last is not None and now-self.last < LEASE
                  and self.step == 0 and now-self.still >= .5):
                self.started = now


def motor_worker(state, port):
    # 部署包中驱动与入口同目录；源码树中复用原台架驱动。
    if not (HERE / "constant_torque.py").exists():
        sys.path.insert(0, str(HERE.parents[1] / "rdk-x5-m0701a"))
    import constant_torque as driver
    with driver.m.serial_port(port) as fd:
        driver.run(fd, state.stopped, live_target=state.target)


def serve(screen, state, tiles, motor_port=None, run_motor=motor_worker):
    decoder, display = Decoder(), State()
    worker = None
    failures = []
    def drive():
        try:
            run_motor(state, motor_port)
        except Exception as exc:
            failures.append(exc)
        finally:
            state.stop("电机控制线程已退出")
    pending = previous = None
    probe_at = 0.
    opened = time.monotonic()
    try:
        while not state.stopped():
            now = time.monotonic()
            if now - (state.last if state.last is not None else opened) >= (LEASE if state.last is not None else 5.):
                state.stop("旋钮无有效应答")
                break
            # 同时只保留一次未应答查询，避免积压的屏幕消息持续续租。
            if pending is None and now >= probe_at:
                screen.write(PROBE)
                pending, probe_at = now, now + .04
            elif pending is not None and now-pending >= LEASE:
                state.stop("编码器查询超时")
                break
            for body in decoder.feed(screen.read(256)):
                if (len(body) == 7 and body[:5] == PROBE[3:8] and pending is not None
                        and time.monotonic()-pending < LEASE):
                    pending = None
                    state.sample(int.from_bytes(body[5:], "big"))
                elif len(body) in (5, 33) and body[0] == 0x41:
                    if (TOGGLE, 1) in struct.iter_unpack(">HH", body[1:]):
                        state.click()
            if state.stopped():
                break
            current = (state.step, state.started is not None)
            if state.last is not None and current != previous:
                display.update(0, state.step, state.step)
                screen.write(display.display(tiles))
                print(f"{'调节中' if current[1] else '待确认'}：屏显 {state.step/10:.1f}，"
                      f"目标 {torque(state.step):.3f} N·m", flush=True)
                previous = current
            if current[1] and motor_port is not None and worker is None:
                worker = threading.Thread(target=drive)
                worker.start()
    finally:
        state.stop("退出")
        if worker:
            worker.join()
        # 置零显示是尽力而为；屏显不是实际反馈。
        display.update(0, 0, 0)
        try:
            screen.write(display.display(tiles))
        except OSError:
            pass
        print("已结束："+state.reason, flush=True)
    if failures:
        raise RuntimeError(f"电机异常：{failures[0]}；请切断独立电源并检查") from failures[0]
    return 0 if state.reason in ("收到停止双击", "终端请求停止", "本次调试已满 60 秒") else 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-bench", action="store_true", help="允许真实出力：确认无绳、空载、防护、可独立断电")
    p.add_argument("--screen-port", default="/dev/ttyS1")
    p.add_argument("--motor-port", default="/dev/ttyUSB0", type=Path)
    args = p.parse_args()
    import serial
    if args.confirm_bench and Path(args.screen_port).resolve() == args.motor_port.resolve():
        p.error("屏幕 UART 和电机 RS485 不能为同一端口")
    tiles = json.loads((HERE/"tile_map.json").read_text())
    state = Knob()
    # 信号处理只设置标志，避免在锁内异步改变一次正在执行的状态转移。
    interrupted = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: interrupted.set())
    class Screen:
        def read(self, count):
            data = port.read(count)
            if interrupted.is_set():
                state.stop("终端请求停止")
            return data
        def write(self, data):
            return port.write(data)
    print(("真实空载台架" if args.confirm_bench else "预演（不打开电机）")
          +"：零档静置半秒后双击开始；再次双击或 Ctrl+C 结束。", flush=True)
    with serial.Serial(args.screen_port, 57600, timeout=.01, write_timeout=.1, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        port.reset_input_buffer()
        return serve(Screen(), state, tiles, args.motor_port if args.confirm_bench else None)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"未启动或已中止：{exc}")
