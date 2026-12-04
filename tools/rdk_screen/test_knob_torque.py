import json
import os
import pty
import struct
import sys
import time
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import knob_torque as k
from bridge_state import TOGGLE, frame

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rdk-x5-m0701a"))
import constant_torque as driver
from test_constant_torque import Motor
from test_m0701a import emulator
from test_period_assist import changing_pull, shortened_turn, trajectory


def index_frame(index):
    return frame(k.PROBE[3:8]+struct.pack(">H", index))


class ScreenStub:
    def __init__(self):
        self.data = b""
        self.sent = []
        self.closed = False

    def write(self, packet):
        self.sent.append(packet)
        return len(packet)

    def read(self, _):
        data, self.data = self.data, b""
        return data

    def close(self):
        self.closed = True


class Mapping(unittest.TestCase):
    def test_all_steps(self):
        self.assertEqual([round(k.torque(i)*1000) for i in range(51)], list(range(0, 401, 8)))
        for bad in (-1, 51, 2.5, True):
            with self.assertRaises(ValueError):
                k.torque(bad)

    def test_interlocks(self):
        now = 0.
        s = k.Knob(lambda: now)
        s.click()
        self.assertIsNone(s.index)
        s.sample(15)
        self.assertEqual((s.started, s.mode, s.target()), (0., 0, 0.))
        now = .1
        s.sample(0)
        self.assertEqual(s.target(), .008)
        s.click()
        s.click()
        self.assertEqual((s.mode, s.target()), (1, .008))
        for i in range(4):
            now += .1
            s.sample(0)
        s.click()
        self.assertEqual((s.mode, s.target(), s.started), (0, .008, 0.))
        s.sample(1)
        self.assertEqual(s.target(), .016)
        now += .26
        s.click()
        self.assertEqual(s.mode, 0)
        s.sample(2)
        self.assertFalse(s.stopped())
        self.assertEqual(s.target(), .016)
        s.sample(3)
        self.assertEqual(s.target(), .024)

    def test_invalid_index_jump_is_not_a_command_or_a_stop(self):
        for index in (4, 8, 16):
            with self.subTest(index=index):
                state = k.Knob(lambda: 0.)
                state.sample(15)
                state.sample(0)
                seen = state.revision
                state.sample(index)
                self.assertFalse(state.stopped())
                self.assertEqual((state.target(), state.revision), (.008, seen))
                if index == 16:
                    state.sample(9)
                    self.assertEqual(state.target(), .008)
                    index = 9
                state.sample(index+1)
                self.assertEqual(state.target(), .016)

    def test_local_loss_ramps_from_accepted_drive_and_never_replays(self):
        now = 0.
        s = k.Knob(lambda: now, real=True)
        s.mark_motor_ready()
        s.sample(0)
        s.sample(3)
        s.motor_given(.016)  # 驱动正在缓升，已应答给定小于目标 0.024。
        now = k.SCREEN_REBASE+.05
        self.assertEqual(s.target(), .024)
        now = k.KNOB_LEASE
        self.assertEqual(s.target(), .016)
        self.assertFalse(s.stopped())
        now += k.KNOB_RAMP/2
        self.assertAlmostEqual(s.target(), .008)
        s.sample(15)
        s.sample(0)
        s.click()
        self.assertEqual(s.mode, 0)
        self.assertAlmostEqual(s.target(), .008)
        now = k.KNOB_LEASE+k.KNOB_RAMP
        self.assertEqual(s.target(), 0.)
        s.sample(8)
        self.assertEqual(s.target(), 0.)
        s.sample(9)
        self.assertEqual(s.target(), .008)
        self.assertFalse(s.stopped())

    def test_valid_feedback_continues_until_manual_stop(self):
        now = 0.
        state = k.Knob(lambda: now)
        state.sample(0)
        state.sample(1)
        state.click()
        for i in range(2401):
            now = i*.05
            state.sample(1)
            self.assertEqual(state.motor_target(), .008)
            state.encoder(now, 123, 0)
        self.assertFalse(state.stopped())
        state.stop("终端请求停止")
        self.assertTrue(state.stopped())
        self.assertEqual(state.motor_target(), 0.)

    def test_motor_angle_feedback_controls_next_drive_command(self):
        now = 0.
        s = k.Knob(lambda: now)
        s.sample(0)
        s.sample(3)
        s.click()
        motion = iter(trajectory([1.]*12+[1., 5., 1., 1., 1.]))
        raw_values = []
        mode = driver.m.frame(1, driver.CURRENT, bytes(7))

        def drive(fd, raw, record=None):
            nonlocal now
            raw_values.append((s.assist.fraction, raw))
            try:
                now, angle, rpm = next(motion)
            except StopIteration:
                s.stop("模拟轨迹结束")
                return mode
            s.sample(3)
            return driver.m.frame(1, driver.m.DRIVE, bytes(2)+struct.pack(">hH", rpm, angle)+bytes(1))

        with patch.object(driver, "time", SimpleNamespace(monotonic=lambda: now, sleep=lambda _: None)), \
             patch.object(driver, "drive", side_effect=drive), \
             patch.object(driver.ModeReader, "read", return_value=mode), \
             patch.object(driver, "send_zero", return_value=mode) as zero:
            driver.run(None, s.stopped, live_target=s.motor_target, on_encoder=s.encoder)
        reduced = [raw for relief, raw in raw_values if relief > .25]
        self.assertTrue(reduced)
        self.assertGreaterEqual(min(reduced), driver.raw_target(.012))
        self.assertLess(min(reduced), driver.raw_target(.018))
        assisted_commands = [raw for relief, raw in raw_values if relief]
        self.assertEqual(assisted_commands, sorted(assisted_commands, reverse=True))
        self.assertGreater(raw_values[-1][0], .25)
        self.assertEqual(raw_values[-1][1], min(reduced))
        self.assertEqual(zero.call_count, 2)

    def test_missing_encoder_stops_only_real_assist_and_zero_resets(self):
        now = 0.
        state = k.Knob(lambda: now)
        state.sample(0)
        state.sample(1)
        state.click()
        for i in range(15):
            now += .1
            state.sample(1)
            self.assertGreater(state.target(), 0)  # 预演无电机
        state.motor_target()
        state.encoder(now, 123, 0)
        now += .05
        state.encoder(now, 123, 0)
        state.sample(0)
        self.assertIsNone(state.encoder_seen)
        state.sample(1)
        state.motor_target()
        for i in range(6):
            now += .1
            state.sample(1)
        self.assertIn("电机编码器", state.reason)
        self.assertEqual(state.target(), 0.)

    def test_changed_nonzero_setting_restarts_calibration(self):
        state = k.Knob(lambda: 0.)
        state.sample(0)
        state.sample(3)
        state.click()
        state.motor_target()
        old = state.assist
        for now, angle, rpm in trajectory([1.]*12+[1., 4.]):
            old.feed(now, angle, rpm)
            if old.fraction:
                break
        self.assertIsNotNone(old.profile)
        self.assertGreater(old.fraction, 0.)
        state.sample(4)
        self.assertIsNot(state.assist, old)
        self.assertIsNone(state.assist.profile)
        self.assertEqual(state.assist.cycles, [])
        self.assertEqual(state.target(), .032)

    def test_trace_keeps_timing_and_separates_held_relief_from_speed_comparison(self):
        now = 0.
        state = k.Knob(lambda: now)
        state.sample(0)
        state.sample(3)
        state.click()
        state.motor_target()
        logs = []
        for at, angle, rpm in shortened_turn():
            now = at
            state.sample(3)
            state.encoder(at, angle, rpm)
            logs.extend(state.trace.drain())
        observing = next(i for i, line in enumerate(logs) if "][换向观察]" in line)
        self.assertIn("[+13.950s]", logs[observing])
        self.assertIn("实测 +0 rpm", logs[observing])
        self.assertIn("慢 100.0%", logs[observing])
        self.assertIn("沿用减阻", logs[observing])
        self.assertNotIn("[减阻达上限]", "\n".join(logs))
        self.assertIn("[开始减阻]", "\n".join(logs[:observing]))
        turn = next(line for line in logs[observing+1:] if "阻力段 → 回程" in line)
        self.assertIn("上段行程是标定的 77.", turn)
        self.assertIn("出现在 +13.950s", turn)
        held = next(line for line in logs[observing+1:] if "回程仅观察" in line)
        self.assertIn("沿用减阻 25.2%", held)
        self.assertIn("给定目标 0.018 / 设定 0.024 N·m", held)
        self.assertTrue(any("回程 → 阻力段" in line for line in logs[observing+1:]))
        self.assertAlmostEqual(state.assist.fraction, .252, places=3)

    def test_weaker_cycles_leave_motor_target_and_log_session_peak(self):
        now = 0.
        state = k.Knob(lambda: now)
        state.sample(0)
        state.sample(3)
        state.click()
        state.motor_target()
        with patch.object(k, "REPORT_INTERVAL", 0):
            rows = {}
            for now, angle, rpm in changing_pull():
                state.sample(3)
                state.encoder(now, angle, rpm)
                rows[round(now, 2)] = (state.motor_target(), "\n".join(state.trace.drain()))
        self.assertLess(rows[13.35][0], .024)
        self.assertEqual(rows[13.40][0], rows[13.35][0])
        target = rows[13.45][0]
        self.assertLess(target, rows[13.35][0])
        self.assertEqual(rows[13.5][0], target)
        self.assertIn("本帧计算减阻 0.0%，本次助力保持", rows[13.5][1])
        self.assertIn(f"给定目标 {target:.3f} / 设定 0.024 N·m", rows[13.5][1])
        self.assertIn("回程仅观察", rows[14.50][1])
        self.assertEqual(rows[14.50][0], target)
        self.assertEqual(rows[15.30][0], target)
        self.assertIn("本次助力保持", rows[15.30][1])
        self.assertLess(rows[17.45][0], target)
        self.assertEqual(rows[19.50][0], rows[17.45][0])

    def test_trace_labels_encoder_gap_without_clearing_relief(self):
        now = 0.
        state = k.Knob(lambda: now)
        state.sample(0)
        state.sample(1)
        state.click()
        state.motor_target()
        state.encoder(now, 123, 0)
        now = .05
        state.sample(1)
        state.encoder(now, 123, 0)
        state.assist.fraction = .25
        now = .25
        state.sample(1)
        state.encoder(now, 123, 0)
        lines = state.trace.drain()
        self.assertEqual(len(lines), 1)
        self.assertIn("[轨迹断段]", lines[0])
        self.assertIn("间隔 200.0 ms", lines[0])
        self.assertIn("保持减阻 25.0%", lines[0])
        self.assertEqual(state.assist.fraction, .25)

    def test_screen_to_rs485_then_screen_loss_and_recovery_in_one_session(self):
        state, fake = k.Knob(real=True), Motor()
        fake.mode = driver.CURRENT
        tiles = json.loads((k.HERE/"tile_map.json").read_text())
        deadline = time.monotonic()+5

        class Screen(ScreenStub):
            index = stage = 0
            loss_start = None
            recovered_at = None

            def write(self, packet):
                if packet != k.PROBE:
                    return super().write(packet)
                if self.stage == 0:
                    if fake.values[-1:] == [driver.raw_target(.040)]:
                        self.stage = 1
                        self.loss_start = len(fake.values)
                    elif state.motor_ready and state.index is not None:
                        self.index = min(5, self.index+1)
                elif self.stage == 1 and state.step == 0 and fake.values[-1:] == [0]:
                    self.stage, self.index = 2, 13  # 掉线期间的旋钮位置不转成力矩
                elif self.stage == 2:
                    if state.index == 13:
                        self.stage, self.index = 3, 14
                        self.recovered_at = len(fake.values)
                elif self.stage == 3 and fake.values[-1:] == [driver.raw_target(.008)]:
                    state.stop("终端请求停止")
                if self.stage != 1:
                    self.data = index_frame(self.index)
                return len(packet)

            def read(self, _):
                if time.monotonic() > deadline:
                    raise AssertionError("端到端模拟超时")
                return super().read(256)

        screen = Screen()
        with emulator(fake) as (fd, _), patch.object(driver.m, "PERIOD", .002), \
                patch.object(k, "KNOB_LEASE", .5), patch.object(k, "KNOB_RAMP", .3):
            result = k.serve(lambda: screen, state, tiles, motor_port="模拟电机",
                             run_motor=lambda s, _: driver.run(fd, s.stopped, live_target=s.motor_target,
                                                               on_encoder=s.encoder, on_ready=s.mark_motor_ready,
                                                               on_given=s.motor_given))
        self.assertEqual(result, 0)
        self.assertEqual(state.reason, "终端请求停止")
        self.assertEqual(max(fake.values), driver.raw_target(.040))
        loss = fake.values[screen.loss_start:screen.recovered_at]
        self.assertEqual(loss, sorted(loss, reverse=True))
        self.assertTrue(any(0 < v < loss[0] for v in loss))
        self.assertEqual((loss[0], loss[-1]), (driver.raw_target(.040), 0))
        self.assertEqual(fake.values[-2], driver.raw_target(.008))
        self.assertEqual(fake.values[-1], 0)
        self.assertEqual(int.from_bytes(screen.sent[-1][6:8], "big"), 0)
        self.assertTrue(screen.closed)


class BestEffort(unittest.TestCase):
    def test_uart_no_echo_polling_and_reopen_without_replaying_input(self):
        now = 0.
        state = k.Knob(lambda: now)
        first, second = ScreenStub(), ScreenStub()
        open_attempts = []

        def open_port():
            open_attempts.append(now)
            if len(open_attempts) == 1:
                raise FileNotFoundError("旋钮没插")
            return first if len(open_attempts) == 2 else second

        link = k.ScreenLink(open_port, state)
        link.poll(now)
        now = .99
        link.poll(now)
        self.assertEqual(open_attempts, [0.])
        now = 1.
        with patch.object(first, "write", return_value=2):
            link.poll(now)  # 短写：不排队，也不接受此轮伪应答
        now = 1.01
        first.data = index_frame(12)
        link.poll(now)
        self.assertIsNone(state.index)
        now = 1.05
        link.poll(now)
        self.assertEqual(first.sent, [k.PROBE])
        now = 1.06
        valid = index_frame(0)
        bad = valid[:-1]+bytes((valid[-1]^1,))
        first.data = k.PROBE+bad+valid[:4]
        link.poll(now)
        self.assertIsNone(state.index)
        now = 1.07
        first.data = valid[4:]
        link.poll(now)
        self.assertEqual(state.index, 0)
        now = 1.08
        first.data = index_frame(2)
        link.poll(now)
        self.assertEqual(state.target(), 0.)  # 没有未完成的有效查询
        now = 1.10
        link.poll(now)
        now = 1.11
        first.data = index_frame(1)+index_frame(2)
        link.poll(now)
        self.assertEqual(state.target(), .016)
        with patch.object(first, "read", side_effect=OSError("串口断开")):
            now = 1.12
            link.poll(now)
        self.assertTrue(first.closed)
        self.assertEqual(state.target(), .016)
        self.assertFalse(state.stopped())
        now = 2.13
        link.poll(now)
        now = 2.14
        second.data = index_frame(15)+frame(struct.pack(">BHH", 0x41, TOGGLE, 1))
        link.poll(now)
        self.assertEqual((state.index, state.mode), (15, 0))
        self.assertFalse(state.stopped())

    def test_screen_write_failure_and_lost_display_packets_do_not_queue_old_values(self):
        now = 0.
        state = k.Knob(lambda: now, phone=True)
        tiles = json.loads((k.HERE/"tile_map.json").read_text())

        class Screen(ScreenStub):
            dropped = False

            def write(self, packet):
                if packet == k.PROBE:
                    raise BlockingIOError("发送忙")
                if not self.dropped:
                    self.dropped = True
                    return 0
                return super().write(packet)

            def read(self, count):
                nonlocal now
                now += .05
                if now < .2:
                    state.phone_command(k.PHONE_PACKET.pack(0x53, 1, 5 if now == .05 else 8, state.revision))
                if now > .8:
                    state.stop("终端请求停止")
                return super().read(count)

        screen = Screen()
        self.assertEqual(k.serve(lambda: screen, state, tiles), 0)
        steps = [int.from_bytes(packet[10:12], "big") for packet in screen.sent]
        self.assertEqual(steps, [8, 8, 0])

    def test_nonblocking_pty_io_and_port_collision(self):
        master, slave = pty.openpty()
        path = Path(os.ttyname(slave))
        try:
            with self.assertRaisesRegex(OSError, "同一设备"):
                k.ScreenPort(path, path)
            port = k.ScreenPort(path)
            try:
                self.assertEqual(port.read(256), b"")
                data = index_frame(7)
                os.write(master, data)
                ready = k.select.poll()
                ready.register(slave, k.select.POLLIN)
                self.assertTrue(ready.poll(200))
                self.assertEqual(port.read(256), data)
                self.assertEqual(port.write(k.PROBE), len(k.PROBE))
                self.assertEqual(os.read(master, 256), k.PROBE)
                os.close(master)
                master = None
                with self.assertRaises(OSError):
                    port.read(256)
            finally:
                port.close()
        finally:
            os.close(slave)
            if master is not None:
                os.close(master)
