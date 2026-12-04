#!/usr/bin/env python3
"""旋钮屏与 PINX 手机共用单电机空载台架；默认预演，不打开电机串口。"""
import argparse
from collections import deque
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import select
import signal
import stat
import struct
import sys
import termios
import threading
import time

from bridge_state import Decoder, State, TOGGLE, selector_probe
from period_assist import MAX_RELIEF, MAX_RPM, SLOW_LIMIT, TURN_WAIT, ProfileAssist, TURN

HERE = Path(__file__).resolve().parent
PROBE = selector_probe()
POLL = .04
SCREEN_REBASE = .25
SCREEN_REOPEN = 1.
SCREEN_REFRESH = .5
SCREEN_ERRORS = (OSError, termios.error)
KNOB_LEASE = 1.
KNOB_RAMP = 1.
PHONE_LEASE = 1.
ENCODER_TIMEOUT = .50
REPORT_INTERVAL = .25
PHONE_PACKET = struct.Struct(">BBBI")  # 标识、操作、档位、设定版本
PHONE_STATE = struct.Struct(">BBBBHI")  # 版本、标志、模式、设定档、给定 mN·m、设定版本
PHONE_MOTION = struct.Struct(">BBHIih")  # 版本、状态、连续段编号、单调毫秒、展开位置计数、带符号 rpm
MOTION_WAIT, MOTION_PREVIEW, MOTION_LIVE, MOTION_LOST = range(4)
MOTION_FRESH = .5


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
        else:
            decision = f"本帧计算减阻 {assist.frame_relief:.1%}，本次助力保持 {relief:.1%}"
            if relief != old_relief:
                decision += f"（生效 {old_relief:.1%} → {relief:.1%}）"
        self.add(elapsed, label or "采样", f"{position} | {comparison} | {decision} | {applied}")
        self.next_sample = elapsed + REPORT_INTERVAL


class MotionTrace:
    """只保留最新实测帧；先在板端展开单圈角度，再由手机低频读取。"""
    def __init__(self):
        self.at = self.raw = None
        self.segment = self.position = self.rpm = 0

    def feed(self, now, angle, rpm):
        if self.at is not None and now <= self.at:
            return
        if not 0 <= angle < TURN or abs(rpm) > MAX_RPM:
            self.raw = None
            return
        delta = 0 if self.raw is None else (angle-self.raw+TURN//2) % TURN - TURN//2
        position = self.position + delta
        # 与助力轨迹相同：不能排除跨过半圈的间隔不接到上一段。
        if (self.raw is None or now-self.at >= 30/MAX_RPM or abs(delta) == TURN//2
                or not -(1 << 31) <= position < (1 << 31)):
            self.segment = (self.segment+1) & 0xffff
            position = 0
        self.at, self.raw, self.position, self.rpm = now, angle, position, rpm

    def packet(self, now, stopped):
        if stopped or self.at is not None and (self.raw is None or now-self.at >= MOTION_FRESH):
            status = MOTION_LOST
        elif self.at is None:
            status = MOTION_WAIT
        else:
            return PHONE_MOTION.pack(1, MOTION_LIVE, self.segment, int(self.at*1000) & 0xffffffff,
                                     self.position, self.rpm)
        return PHONE_MOTION.pack(1, status, 0, 0, 0, 0)


class Knob:
    """板端唯一目标；旋钮相对调档，已授权手机按看到的版本绝对设档。"""
    def __init__(self, clock=time.monotonic, *, real=False, phone=False):
        self.clock = clock
        self.lock = threading.RLock()
        self.real, self.phone = real, phone
        self.motor_ready = not real
        self.revision = secrets.randbits(32)
        self.phone_until = None
        self.step = self.mode = 0
        self.started = self.clock()  # 板端先启动于零，不等屏幕回包。
        self.index = self.last = self.last_toggle = None
        self.reason = None
        self.knob_release = None
        self.last_drive_nm = 0.
        self.assist = ProfileAssist()
        self.trace = AssistTrace()
        self.encoder_seen = None
        self.motion = MotionTrace() if real and phone else None
        self.interrupted = None

    def stop(self, reason):
        with self.lock:
            if not self.reason:
                self.reason = reason

    def stopped(self):
        with self.lock:
            return self._stopped()

    def _stopped(self):
        if self.interrupted is not None and self.interrupted.is_set():
            self.stop("终端请求停止")
        if self.reason:
            return True
        now = self.clock()
        if self.encoder_seen is not None and now-self.encoder_seen >= ENCODER_TIMEOUT:
            self.stop("电机编码器连续 0.5 秒无可用角度采样")
            return True
        if self.phone_until is not None and now >= self.phone_until:
            self.drop_phone()
        if self.knob_release is not None:
            if now-self.knob_release[0] >= KNOB_RAMP:
                self._set_step(0)
        elif self.step and self.phone_until is None and self.last is not None and now-self.last >= KNOB_LEASE:
            given = self._given(now)
            if self.real:
                given = min(given, self.last_drive_nm)  # 缓升时不从尚未发出的高给定开始卸载。
            self.trace.add(now-self.started, "旋钮离线", "本地给定缓降到零；控制程序继续运行")
            if given:
                self.knob_release = (now, given)
                self._bump()
            else:
                self._set_step(0)
        return False

    def _given(self, now):
        given = torque(self.step)*(1-self.assist.fraction)
        if self.knob_release is not None:
            at, limit = self.knob_release
            given = min(given, limit * max(0., 1-(now-at)/KNOB_RAMP))
        return given

    def _display_values(self, now):
        given = self._given(now)
        # 缓降时两端用同一档位；给定值不能超过该档上界。
        step = self.step if self.knob_release is None else (round(1000*given)+7)//8
        return step, self.mode, given

    def mark_motor_ready(self):
        with self.lock:
            if not self.stopped():
                self.motor_ready = True

    def _bump(self):
        self.revision = (self.revision + 1) & 0xffffffff

    def _set_step(self, step, phone=False):
        if step == self.step and self.knob_release is None:
            return
        if self.mode:
            # 主动调档开启新一轮标定和减阻，不拿旧负荷下的速度比较。
            self.assist = ProfileAssist()
            if not step:
                self.encoder_seen = None
        self.step = step
        self.knob_release = None
        self.phone_until = self.clock() + PHONE_LEASE if phone and step else None
        self._bump()

    def drop_phone(self):
        with self.lock:
            if self.phone_until is not None:
                self._set_step(0)

    def phone_command(self, packet):
        if len(packet) != PHONE_PACKET.size:
            raise ValueError("同步控制包长度错误")
        tag, op, step, revision = PHONE_PACKET.unpack(packet)
        if tag != 0x53 or op not in (1, 2, 3, 4) or step > 50 or (op != 1 and step):
            raise ValueError("同步命令或档位无效")
        with self.lock:
            if not self.phone or self.stopped() or not self.motor_ready:
                raise ValueError("台架未就绪")
            if op == 3:
                self._set_step(0)  # 显式置零优先，不因同时转旋钮而拒绝。
            elif op == 4:
                self.drop_phone()  # 离开页面只撤回手机的给定。
            elif op == 2:
                if self.phone_until is not None and revision == self.revision:
                    self.phone_until = self.clock() + PHONE_LEASE
            elif revision != self.revision:
                raise ValueError("板端设定已变化，请按新档位重新调节")
            else:
                self._set_step(step, phone=True)  # 手机可主动接手，重新给定仍沿用驱动缓升。

    def phone_snapshot(self):
        with self.lock:
            ready = not self.stopped() and self.motor_ready
            flags = int(ready) | (2 * self.real) | (4 * (ready and self.phone_until is not None))
            step, mode, given = self._display_values(self.clock()) if ready else (0, 0, 0)
            return PHONE_STATE.pack(1, flags, mode, step, round(1000*given), self.revision)

    def phone_motion(self):
        with self.lock:
            if self.motion is not None:
                return self.motion.packet(self.clock(), bool(self.reason))
            status = MOTION_WAIT if self.real else MOTION_PREVIEW
            return PHONE_MOTION.pack(1, status, 0, 0, 0, 0)

    def target(self):
        with self.lock:
            return 0. if self.stopped() or not self.motor_ready else self._given(self.clock())

    def motor_given(self, nm):
        with self.lock:
            self.last_drive_nm = nm

    def encoder(self, now, angle, rpm):
        with self.lock:
            if self.motion is not None and self.motor_ready and not self.reason:
                self.motion.feed(now, angle, rpm)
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

    def forget_knob_index(self):
        with self.lock:
            self.index = None

    def sample(self, index):
        with self.lock:
            if self._stopped():
                return
            now = self.clock()
            if not 0 <= index < 16:
                self.index = None
                return
            previous = self.index
            rebase = previous is None or self.last is None or now-self.last >= SCREEN_REBASE
            distance = 0 if rebase else (index-previous+8) % 16-8
            if abs(distance) > 3:
                # 方向不可靠：丢弃这次变化，只更新索引基准。
                self.index = index
                return
            # 首帧、断续后的首帧只建立索引基准，不补算漏掉的旋转。
            self.index, self.last = index, now
            if self.motor_ready and self.knob_release is None and distance:
                step = max(0, min(50, self.step + distance))
                if step == self.step:
                    self.phone_until = None  # 即使已经到边界，转动也表示本地接手。
                    self._bump()
                else:
                    self._set_step(step)

    def click(self):
        with self.lock:
            now = self.clock()
            if (self.stopped() or not self.motor_ready or self.knob_release is not None or self.index is None
                    or self.last is None or now-self.last >= SCREEN_REBASE):
                return
            if self.last_toggle is None or now-self.last_toggle >= .35:
                self.mode = 1-self.mode
                self.assist = ProfileAssist()
                self.encoder_seen = None
                self.last_toggle = now
                self._bump()


def motor_worker(state, port):
    # 部署包中驱动与入口同目录；源码树中复用原台架驱动。
    if not (HERE / "constant_torque.py").exists():
        sys.path.insert(0, str(HERE.parents[1] / "rdk-x5-m0701a"))
    import constant_torque as driver

    def record(event, message):
        if event in ("模式补查", "模式补查结果"):
            # 走已有队列，由前台打印，避免在电机线程等 SSH 输出。
            with state.lock:
                state.trace.add(state.clock() - state.started, event, message)

    with driver.m.serial_port(port) as fd:
        driver.run(fd, state.stopped, record, live_target=state.motor_target, on_encoder=state.encoder,
                   on_ready=state.mark_motor_ready, on_given=state.motor_given)


class ScreenLink:
    """尽力收发：不等 ACK，不排队，不把串口异常传给主循环。"""
    def __init__(self, open_port, state):
        self.open_port, self.state = open_port, state
        self.port = None
        self.decoder = Decoder()
        self.probe_at = self.retry_at = self.frame_at = 0.
        self.await_until = None
        self.warned = False

    def close(self):
        port, self.port = self.port, None
        if port is not None:
            try:
                port.close()
            except SCREEN_ERRORS:
                pass

    def _failed(self, exc):
        self.close()
        self.decoder = Decoder()
        self.await_until = None
        self.retry_at = self.state.clock() + SCREEN_REOPEN
        self.state.forget_knob_index()
        if not self.warned:
            self.warned = True
            self.note("串口暂不可用，将重开，进程继续", exc)

    def note(self, message, exc=None):
        with self.state.lock:
            self.state.trace.add(self.state.clock()-self.state.started, "旋钮链路",
                                 f"{message}：{exc}" if exc is not None else message)

    def _write(self, packet):
        try:
            return self.port.write(packet) == len(packet)
        except (BlockingIOError, TimeoutError):
            return False
        except SCREEN_ERRORS as exc:
            self._failed(exc)
            return False

    def poll(self, now):
        if self.port is None:
            if now < self.retry_at:
                return
            try:
                self.port = self.open_port()
            except SCREEN_ERRORS as exc:
                self._failed(exc)
                return
            self.probe_at = now
            if self.warned:
                self.note("串口已打开，等待新索引")
                self.warned = False
        try:
            data = self.port.read(256)
        except (BlockingIOError, TimeoutError):
            data = b""
        except SCREEN_ERRORS as exc:
            self._failed(exc)
            return
        now = self.state.clock()
        if self.await_until is not None and now > self.await_until:
            self.await_until = None
        if self.decoder.buf and now-self.frame_at >= SCREEN_REBASE:
            self.decoder.buf.clear()  # 不能把长时间前的半帧拼到恢复时的新帧。
        if data:
            self.frame_at = now
        index, toggle = None, False
        for body in self.decoder.feed(data):
            if len(body) == 7 and body.startswith(PROBE[3:8]) and self.await_until is not None:
                index = int.from_bytes(body[5:], "big")
            elif len(body) in (5, 33) and body[0] == 0x41:
                toggle |= (TOGGLE, 1) in struct.iter_unpack(">HH", body[1:])
        if toggle:
            self.state.click()  # 必须已有新鲜索引，不消费恢复批次里的旧双击。
        if index is not None:
            self.await_until = None
            self.state.sample(index)
        if now >= self.probe_at:
            sent = self._write(PROBE)
            self.probe_at = self.state.clock()+POLL
            self.await_until = self.probe_at if sent else None

    def display(self, packet):
        return self.port is not None and self._write(packet)


class ScreenPort:
    def __init__(self, path, reserved=None):
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        self.exclusive = False
        try:
            self._configure(path, reserved)
            self.poller = select.poll()
            self.poller.register(self.fd, select.POLLIN)
        except SCREEN_ERRORS:
            try:
                self.close()
            except OSError:
                pass
            raise

    def _configure(self, path, reserved):
        screen_device = os.fstat(self.fd)
        if not stat.S_ISCHR(screen_device.st_mode):
            raise OSError(f"{path} 不是串口字符设备")
        if reserved is not None:
            # 检查实际打开的设备再配置，避免重连时把屏幕命令写进 RS485。
            try:
                motor_device = os.stat(reserved)
            except FileNotFoundError:
                pass
            else:
                if stat.S_ISCHR(motor_device.st_mode) and screen_device.st_rdev == motor_device.st_rdev:
                    raise OSError("屏幕 UART 与电机 RS485 指向同一设备")
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.ioctl(self.fd, termios.TIOCEXCL)
        self.exclusive = True
        config = termios.tcgetattr(self.fd)
        config[:6] = [
            0, 0, termios.CS8 | termios.CLOCAL | termios.CREAD, 0,
            termios.B57600, termios.B57600,
        ]
        config[6][termios.VMIN] = config[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, config)
        termios.tcflush(self.fd, termios.TCIFLUSH)

    def read(self, count):
        for _, flags in self.poller.poll(0):
            if flags & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
                raise OSError("屏幕串口断开或出错")
            if flags & select.POLLIN:
                return os.read(self.fd, count)
        return b""

    def write(self, packet):
        # 只做一次非阻塞写，不等待串口缓冲有空位，也不补写半帧。
        return os.write(self.fd, packet)

    def close(self):
        if self.exclusive:
            try:
                fcntl.ioctl(self.fd, termios.TIOCNXCL)
            except OSError:
                pass
        os.close(self.fd)


def serve(open_port, state, tiles, motor_port=None, run_motor=motor_worker, *, interrupted=None):
    screen, display = ScreenLink(open_port, state), State()
    worker = None
    failures = []

    def drive():
        try:
            run_motor(state, motor_port)
        except Exception as exc:
            failures.append(exc)
        finally:
            state.stop("电机控制线程已退出")

    previous = announced = None
    display_at = 0.
    reported_ready = online = False
    state.interrupted = interrupted
    try:
        if motor_port is not None and not state.stopped():
            worker = threading.Thread(target=drive, name="pinx-motor")
            worker.start()
        while not state.stopped():
            now = state.clock()
            screen.poll(now)
            if state.stopped():
                break
            now = state.clock()
            with state.lock:
                trace = state.trace.drain()
                target = state.step
                step, mode, given = state._display_values(now)
                source = "手机" if state.phone_until is not None else "旋钮/本地"
                assist_event = state.assist.event
                motor_ready = state.real and state.motor_ready
                fresh = state.index is not None and now-state.last < SCREEN_REBASE
            if fresh != online:
                online = fresh
                screen.note("已收到有效索引" if online else "索引暂不可用，不补算转动")
            if motor_ready and not reported_ready:
                print("台架就绪：零指令和电流环已确认，可调档。", flush=True)
                reported_ready = True
            if trace:
                print("\n".join(trace), flush=True)
            current = (step, mode, round(given/.008))
            if current != previous or now >= display_at:
                display.update(mode, step, current[2])
                screen.display(display.display(tiles))
                display_at = now+SCREEN_REFRESH  # 只发当下快照，定期刷新可覆盖未送达的显示。
            if announced != (target, mode):
                name = "速度曲线助力" if mode else "恒定阻力"
                print(log_line(now-state.started, "设定",
                               f"{name}：档位 {target/10:.1f}，"
                               f"设定 {torque(target):.3f} N·m（{source}）"), flush=True)
                if mode and target and motor_port is not None:
                    print(log_line(now-state.started, "标定", assist_event), flush=True)
                announced = (target, mode)
            previous = current
            if interrupted is None:
                time.sleep(.005)
            else:
                interrupted.wait(.005)
    finally:
        state.stop("退出")
        if worker:
            worker.join()
        # 置零显示是尽力而为；屏显不是实际反馈。
        display.update(0, 0, 0)
        screen.display(display.display(tiles))
        screen.close()
        trace = state.trace.drain()  # 电机线程已退出，打印尚未输出的事件
        if trace:
            print("\n".join(trace), flush=True)
        print("已结束："+state.reason, flush=True)
    if failures:
        raise RuntimeError(f"电机异常：{failures[0]}；请切断独立电源并检查") from failures[0]
    return 0 if state.reason == "终端请求停止" else 1


@contextmanager
def phone_server(state, adapter, interrupted):
    if not state.phone:
        yield
        return
    if not (HERE / "fitness_board.py").exists():
        sys.path.insert(0, str(HERE.parents[1] / "fitness-deck" / "board"))
    try:
        from fitness_board import serve as serve_phone
    except ImportError as exc:
        raise RuntimeError("同步模式需要同包的 fitness_board.py 和 phone_owner.py") from exc
    try:
        from dbus.mainloop.glib import threads_init
        threads_init()
    except ImportError as exc:
        raise RuntimeError("同步模式需要板端安装 bluez、python3-dbus 和 python3-gi") from exc
    ready, closing, done = threading.Event(), threading.Event(), threading.Event()
    errors = []

    def run_phone():
        try:
            serve_phone(adapter, shared=state, on_ready=ready.set, stop_event=closing)
        except Exception as exc:
            errors.append(exc)
        finally:
            if not closing.is_set():
                state.stop("手机 BLE 服务已退出")
            done.set()

    thread = threading.Thread(target=run_phone, name="pinx-ble", daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not ready.wait(.05) and not (done.is_set() or interrupted.is_set()):
            if time.monotonic() >= deadline:
                raise RuntimeError("蓝牙服务启动超时，未打开电机")
        if errors:
            raise RuntimeError(f"蓝牙服务失败：{errors[0]}") from errors[0]
        if interrupted.is_set():
            state.stop("终端请求停止")
        elif done.is_set():
            raise RuntimeError("蓝牙服务未能启动，未打开电机")
        yield
        if errors:
            raise RuntimeError(f"蓝牙服务失败：{errors[0]}") from errors[0]
    finally:
        closing.set()
        thread.join(2)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--confirm-bench", action="store_true", help="允许真实出力：确认无绳、空载、防护、可独立断电")
    p.add_argument("--with-phone", action="store_true", help="同时启动 PINX 双向同步 BLE 服务")
    p.add_argument("--adapter", help="同步模式的蓝牙适配器，例如 hci0")
    p.add_argument("--screen-port", default="/dev/ttyS1")
    p.add_argument("--motor-port", default="/dev/ttyUSB0", type=Path)
    args = p.parse_args()
    if args.confirm_bench and os.path.realpath(args.screen_port) == os.path.realpath(args.motor_port):
        p.error("屏幕 UART 和电机 RS485 不能为同一端口")
    tiles = json.loads((HERE/"tile_map.json").read_text())
    state = Knob(real=args.confirm_bench, phone=args.with_phone)
    # 信号处理只设置标志，避免在锁内异步改变一次正在执行的状态转移。
    interrupted = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: interrupted.set())
    print(("真实空载台架" if args.confirm_bench else "预演（不打开电机）")
          +"：从零启动，旋钮串口尽力收发；双击切模式，不是停止键。Ctrl+C 结束。", flush=True)
    if args.confirm_bench:
        print(f"助力日志：相对板端启动时刻；慢超过 {SLOW_LIMIT:.0%} 才减阻，最高 {MAX_RELIEF:.0%}；"
              f"接近停转先观察 {TURN_WAIT:.2f} s；档位和模式不变时，整次助力只减不升；"
              "目标是给定值，不是实测力矩。", flush=True)
    with phone_server(state, args.adapter, interrupted):
        motor_port = args.motor_port if args.confirm_bench else None
        return serve(lambda: ScreenPort(args.screen_port, motor_port), state, tiles, motor_port,
                     interrupted=interrupted)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"未启动或已中止：{exc}")
