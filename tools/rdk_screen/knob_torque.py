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
from period_assist import ProfileAssist, TURN

HERE = Path(__file__).resolve().parent
PROBE = selector_probe()
POLL = .04
WAIT_SCREEN = 5.
LEASE = .25
SESSION = 60.
ENCODER_TIMEOUT = .50
REPORT_INTERVAL = .25


def torque(step):
    if type(step) is not int or not 0 <= step <= 50:
        raise ValueError("目标档位必须为 0–50")
    return step * 8 / 1000


class Knob:
    """只接受物理编码器查询应答和双击，不接受手机或模拟目标。"""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.step = self.mode = 0
        self.index = self.last = self.started = self.last_toggle = None
        self.reason = None
        self.assist = ProfileAssist()
        self.encoder_seen = None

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
                elif self.encoder_seen is not None and now - self.encoder_seen >= ENCODER_TIMEOUT:
                    self.stop("电机编码器连续 0.5 秒无可用角度采样")
            return bool(self.reason)

    def target(self):
        with self.lock:
            return 0. if self.stopped() or self.started is None else torque(self.step)*(1-self.assist.fraction)

    def encoder(self, now, angle, rpm):
        with self.lock:
            if self.encoder_seen is not None and not self.stopped():
                self.assist.feed(now, angle, rpm)
                if self.assist.tracker.valid_at == now:
                    self.encoder_seen = now

    def motor_target(self):
        with self.lock:
            if self.mode and self.step and self.encoder_seen is None:
                # 首次真正请求驱动给定才启用角度看门狗，预演不等待电机。
                self.encoder_seen = self.clock()
            return self.target()

    def sample(self, index):
        with self.lock:
            now = self.clock()
            if self.stopped():
                return
            if not 0 <= index < 16:
                self.stop("无效的编码器索引")
                return
            if self.last is None:
                # 第一个绝对索引只用来对零，不把上次停留位置当成力矩。
                self.step, self.index, self.last, self.started = 0, index, now, now
                return
            distance = (index - self.index + 8) % 16 - 8
            # 过快或方向不可靠时宁可结束，不猜测指令。
            if abs(distance) > 3:
                self.stop("旋转跨档过多，无法可靠判向")
                return
            step = max(0, min(50, self.step + distance))
            if self.mode and step != self.step:
                # 不拿旧负荷下的速度比较；调档时也清空未完成的校准周期。
                self.assist = ProfileAssist()
                if not step:
                    self.encoder_seen = None
            self.step = step
            self.index, self.last = index, now

    def click(self):
        with self.lock:
            now = self.clock()
            if self.stopped() or self.started is None:
                return
            if self.last_toggle is None or now-self.last_toggle >= .35:
                self.mode = 1-self.mode
                self.assist = ProfileAssist()
                self.encoder_seen = None
                self.last_toggle = now


def motor_worker(state, port):
    # 部署包中驱动与入口同目录；源码树中复用原台架驱动。
    if not (HERE / "constant_torque.py").exists():
        sys.path.insert(0, str(HERE.parents[1] / "rdk-x5-m0701a"))
    import constant_torque as driver
    with driver.m.serial_port(port) as fd:
        driver.run(fd, state.stopped, live_target=state.motor_target, on_encoder=state.encoder)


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
    previous = None
    last_event = None
    report_at = 0.
    opened = probe_at = state.clock()
    awaiting = False
    try:
        while not state.stopped():
            now = state.clock()
            # 出力后的 250 ms 看门狗由 stopped() 和电机线程独立检查。
            if state.started is None and now - (state.last if state.last is not None else opened) >= WAIT_SCREEN:
                state.stop("启动等待：连续 5 秒无有效编码器应答，请检查屏幕通信")
                break
            # 丢帧不阻塞下一轮，也不追发过期的查询。每轮最多采纳一条合法应答。
            if now >= probe_at:
                screen.write(PROBE)
                awaiting, probe_at = True, now + POLL
            for body in decoder.feed(screen.read(256)):
                if len(body) == 7 and body[:5] == PROBE[3:8] and awaiting:
                    awaiting = False
                    state.sample(int.from_bytes(body[5:], "big"))
                elif len(body) in (5, 33) and body[0] == 0x41:
                    if (TOGGLE, 1) in struct.iter_unpack(">HH", body[1:]):
                        state.click()
            if state.stopped():
                break
            with state.lock:
                relief, report = state.assist.fraction, state.assist.latest
                event = state.assist.event if state.mode and state.step and motor_port is not None else None
            if event != last_event:
                last_event = event
                if event:
                    print(event, flush=True)
            if report and now >= report_at:
                report_at = now + REPORT_INTERVAL
                direction = "阻力段" if report.direction < 0 else "回程"
                print(f"{direction}：参考角 {report.theta*360/TURN:.1f}°，"
                      f"速度 {report.measured_rpm}/{report.reference_rpm:.1f} rpm，"
                      f"慢 {max(0., report.slowdown):.1%}，减阻 {relief:.1%}，"
                      f"目标 {torque(state.step)*(1-relief):.3f} N·m", flush=True)
            current = (state.step, state.mode, round(state.step*(1-relief)))
            if state.last is not None and current != previous:
                display.update(state.mode, state.step, current[2])
                screen.write(display.display(tiles))
                if previous is None or current[:2] != previous[:2]:
                    print(f"{'速度曲线助力' if state.mode else '恒定阻力'}：设定 {state.step/10:.1f}，"
                          f"目标 {torque(state.step)*(1-relief):.3f} N·m", flush=True)
                previous = current
            if state.started is not None and motor_port is not None and worker is None:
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
    return 0 if state.reason in ("终端请求停止", "本次调试已满 60 秒") else 1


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
          +"：自动归零，旋转调力；双击切模式，不是停止键。Ctrl+C 结束。", flush=True)
    with serial.Serial(args.screen_port, 57600, timeout=.01, write_timeout=.1, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        port.reset_input_buffer()
        return serve(Screen(), state, tiles, args.motor_port if args.confirm_bench else None)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"未启动或已中止：{exc}")
