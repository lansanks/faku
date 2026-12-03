#!/usr/bin/env python3
"""旋钮屏直连单电机空载台架；默认预演，不打开电机串口。"""
import argparse
from collections import deque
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
from period_assist import MAX_RELIEF, SLOW_LIMIT, TURN_WAIT, ProfileAssist, TURN

HERE = Path(__file__).resolve().parent
PROBE = selector_probe()
POLL = .04
WAIT_SCREEN = 5.
LEASE = .25
ENCODER_TIMEOUT = .50
REPORT_INTERVAL = .25


def torque(step):
    if type(step) is not int or not 0 <= step <= 50:
        raise ValueError("目标档位必须为 0–50")
    return step * 8 / 1000


def log_line(elapsed, label, message):
    return f"[+{elapsed:.3f}s][{label}] {message}"


def phase(direction):
    return "阻力段" if direction < 0 else "回程" if direction > 0 else "方向待确认"


class AssistTrace:
    """在反馈帧上捕获事件；由 SSH 前台输出，电机线程不做日志 I/O。"""
    def __init__(self):
        self.pending = deque(maxlen=128)
        self.dropped = 0
        self.next_sample = 0.

    def add(self, elapsed, label, message):
        if len(self.pending) == self.pending.maxlen:
            self.dropped += 1
        self.pending.append(log_line(elapsed, label, message))

    def drain(self):
        lines = list(self.pending)
        self.pending.clear()
        if self.dropped:
            lines.insert(0, f"[日志] 前台来不及输出，已丢弃最早的 {self.dropped} 行")
            self.dropped = 0
        return lines

    def capture(self, now, started, rpm, base, assist, before, held, calibration_changed):
        elapsed = now - started
        t, profile = assist.tracker, assist.profile
        old_anchor, valid_at, old_relief = before
        relief = assist.fraction
        applied = f"给定目标 {base*(1-relief):.3f} / 设定 {base:.3f} N·m"
        if calibration_changed:
            self.add(elapsed, "标定", assist.event)
        if t.valid_at != now:
            if valid_at is not None:
                self.add(elapsed, "轨迹断段", f"与上一有效帧间隔 {(now-valid_at)*1000:.1f} ms，"
                         f"实测 {rpm:+d} rpm，保持减阻 {relief:.1%}，{applied}")
            return
        if profile is None:
            return

        span = profile.upper - profile.lower
        if t.anchor is not None and t.anchor is not old_anchor:
            turn = t.anchor
            travel = (f"，上段行程是标定的 {abs(turn.theta-old_anchor.theta)/span:.1%}"
                      if old_anchor is not None else "")
            self.add(elapsed, "确认换向",
                     f"{phase(-t.direction)} → {phase(t.direction)}，"
                     f"极值 {turn.theta*360/TURN:.1f}°，出现在 +{turn.at-started:.3f}s"
                     f"（{turn.rpm:+d} rpm）{travel}，换向前减阻 {old_relief:.1%}")

        label = None
        if old_relief < MAX_RELIEF <= relief:
            label = "减阻达上限" if old_relief else "开始减阻并达上限"
        elif not old_relief and relief:
            label = "开始减阻"
        elif old_relief and not relief:
            label = "请求恢复设定阻力"
        elif relief < MAX_RELIEF <= old_relief:
            label = "减阻离开上限"
        elif assist.near_stop_since == now:
            label = "换向观察"
        if label is None and (elapsed < self.next_sample or assist.latest is None and not relief):
            return

        position = f"{phase(t.direction)}，展开角 {t.pos*360/TURN:.1f}°"
        if t.anchor is not None:
            position += f"，本段进度 {t.direction*(t.pos-t.anchor.theta)/span:.1%}"
        comparison = f"实测 {rpm:+d} rpm"
        if assist.latest is not None:
            report = assist.latest
            position += f"，参考角 {report.theta*360/TURN:.1f}°"
            comparison += f" / 参考 {report.reference_rpm:.1f} rpm"
            if abs(report.slowdown) < .0005:
                comparison += "，与参考持平"
            else:
                comparison += f"，{'慢' if report.slowdown > 0 else '快'} {abs(report.slowdown):.1%}"
        if held is not None:
            decision = f"沿用减阻 {relief:.1%}（{held}，本帧不判定）"
        elif label:
            decision = f"减阻 {old_relief:.1%} → {relief:.1%}（本帧计算）"
        else:
            decision = f"本帧计算减阻 {relief:.1%}"
        self.add(elapsed, label or "采样", f"{position} | {comparison} | {decision} | {applied}")
        self.next_sample = elapsed + REPORT_INTERVAL


class Knob:
    """只接受物理编码器查询应答和双击，不接受手机或模拟目标。"""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.step = self.mode = 0
        self.index = self.last = self.started = self.last_toggle = None
        self.reason = None
        self.assist = ProfileAssist()
        self.trace = AssistTrace()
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
                elif self.encoder_seen is not None and now - self.encoder_seen >= ENCODER_TIMEOUT:
                    self.stop("电机编码器连续 0.5 秒无可用角度采样")
            return bool(self.reason)

    def target(self):
        with self.lock:
            return 0. if self.stopped() or self.started is None else torque(self.step)*(1-self.assist.fraction)

    def encoder(self, now, angle, rpm):
        with self.lock:
            if self.encoder_seen is not None and not self.stopped():
                t = self.assist.tracker
                before = (t.anchor, t.valid_at, self.assist.fraction)
                old_event = self.assist.event
                held = self.assist.feed(now, angle, rpm)
                if t.valid_at == now:
                    self.encoder_seen = now
                self.trace.capture(now, self.started, rpm, torque(self.step), self.assist, before,
                                   held, self.assist.event != old_event)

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
                relief = state.assist.fraction
                trace = state.trace.drain()
            if trace:
                print("\n".join(trace), flush=True)
            current = (state.step, state.mode, round(state.step*(1-relief)))
            if state.last is not None and current != previous:
                display.update(state.mode, state.step, current[2])
                screen.write(display.display(tiles))
                if previous is None or current[:2] != previous[:2]:
                    mode = "速度曲线助力" if state.mode else "恒定阻力"
                    print(log_line(state.clock()-state.started, "设定",
                                   f"{mode}：档位 {state.step/10:.1f}，"
                                   f"设定 {torque(state.step):.3f} N·m"), flush=True)
                    if state.mode and state.step and motor_port is not None:
                        print(log_line(state.clock()-state.started, "标定", state.assist.event), flush=True)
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
        trace = state.trace.drain()  # 电机线程已退出，打印尚未输出的事件
        if trace:
            print("\n".join(trace), flush=True)
        print("已结束："+state.reason, flush=True)
    if failures:
        raise RuntimeError(f"电机异常：{failures[0]}；请切断独立电源并检查") from failures[0]
    return 0 if state.reason == "终端请求停止" else 1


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
    if args.confirm_bench:
        print(f"助力日志：相对归零时刻；慢超过 {SLOW_LIMIT:.0%} 才减阻，最高 {MAX_RELIEF:.0%}；"
              f"接近停转先观察 {TURN_WAIT:.2f} s；目标是给定值，不是实测力矩。", flush=True)
    with serial.Serial(args.screen_port, 57600, timeout=.01, write_timeout=.1, exclusive=True) as port:
        fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
        port.reset_input_buffer()
        return serve(Screen(), state, tiles, args.motor_port if args.confirm_bench else None)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"未启动或已中止：{exc}")
