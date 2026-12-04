import json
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
        self.assertIsNone(s.started)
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
        s.sample(2)
        s.click()
        self.assertTrue(s.stopped())
        self.assertEqual(s.target(), 0)

    def test_invalid_index_jump_stops(self):
        for index in (4, 8, 16):
            state = k.Knob()
            state.sample(0)
            state.sample(index)
            self.assertTrue(state.stopped())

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

    def test_screen_to_rs485_then_screen_loss(self):
        state, fake = k.Knob(), Motor()
        fake.mode = driver.CURRENT
        tiles = json.loads((k.HERE/"tile_map.json").read_text())
        class Screen:
            index = last_step = 0
            data = b""
            moved = falling = False
            toggle_sent = False
            modes = None
            dropped = False
            def write(self, data):
                if data != k.PROBE:
                    self.last_step = int.from_bytes(data[6:8], 'big')
                    self.modes.append(int.from_bytes(data[8:10], 'big'))
                    return
                if self.falling and fake.values[-1:] == [driver.raw_target(.016)]:
                    return  # 失联时保持端口打开，但没有有效应答
                if self.moved and not self.dropped:
                    self.dropped = True
                    return  # 已解锁时偶发漏一帧，不应退出
                if self.moved:
                    if fake.values[-1:] == [driver.raw_target(.040)]:
                        self.falling = True
                    self.index = 2 if self.falling else min(5, self.index+1)
                self.data += frame(k.PROBE[3:8]+struct.pack('>H', self.index))
                if fake.values and not self.moved:
                    self.moved = True  # 电机已自行接收零指令，未按键才开始旋转
                if self.index == 4 and not self.toggle_sent:
                    self.data += frame(struct.pack('>BHH', 0x41, TOGGLE, 1))
                    self.toggle_sent = True
            def read(self, _):
                time.sleep(.005)
                if time.monotonic() > deadline:
                    raise AssertionError("端到端模拟超时")
                data, self.data = self.data, b""
                return data
        screen = Screen()
        screen.modes = []
        deadline = time.monotonic()+6
        with emulator(fake) as (fd, _), patch.object(driver.m, "PERIOD", .002):
            result = k.serve(screen, state, tiles, motor_port="模拟电机",
                             run_motor=lambda s, _: driver.run(fd, s.stopped, live_target=s.motor_target,
                                                               on_encoder=s.encoder))
        self.assertEqual(result, 1)
        self.assertIn("超时", state.reason)
        self.assertEqual(max(fake.values), driver.raw_target(.040))
        self.assertEqual(fake.values[-1], 0)
        self.assertTrue(screen.falling)
        self.assertTrue(screen.dropped)
        self.assertIn(1, screen.modes)
        self.assertEqual(screen.last_step, 0)

    def test_noisy_start_then_lost_link_does_not_rearm(self):
        now = 0.
        state = k.Knob(lambda: now)
        observed = []
        class Screen:
            count = 0
            data = b""
            def write(self, data):
                if data != k.PROBE:
                    observed.append(state.step)
                    return
                self.count += 1
                # 启动噪声超过 250 ms 不误解锁；首个有效索引归零，断联后不恢复。
                index = {12: 10, 13: 11, 25: 5}.get(self.count)
                body = k.PROBE[3:8]+struct.pack('>H', index or 0)
                packet = frame(body)
                self.data = packet if index is not None else packet[:-1]+bytes([packet[-1]^1])
            def read(self, _):
                nonlocal now
                now += .01
                self.assert_deadline()
                data, self.data = self.data, b""
                return data
            def assert_deadline(self):
                if now > 7:
                    raise AssertionError("无有效数据时没有结束")
        self.assertEqual(k.serve(Screen(), state, ()), 1)
        self.assertEqual(observed[:2], [0, 1])
        self.assertGreater(state.started, k.LEASE)
        self.assertIn('超时', state.reason)
        self.assertEqual(state.target(), 0)
