import json
import struct
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import knob_torque as k
from bridge_state import frame

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rdk-x5-m0701a"))
import constant_torque as driver
from test_constant_torque import Motor
from test_m0701a import emulator


def command(state, step=0, op=1, revision=None):
    state.phone_command(k.PHONE_PACKET.pack(0x53, op, step, state.revision if revision is None else revision))


def snapshot(state):
    return k.PHONE_STATE.unpack(state.phone_snapshot())[1:]


def motion(state):
    return k.PHONE_MOTION.unpack(state.phone_motion())


class MotionFeedback(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.state = k.Knob(lambda: self.now, real=True, phone=True)
        self.state.sample(0)

    def feed(self, at, angle, rpm):
        self.now = at
        self.state.sample(self.state.index)
        self.state.encoder(at, angle, rpm)
        return motion(self.state)

    def test_wait_and_preview_do_not_fabricate_feedback(self):
        self.assertEqual(self.feed(.05, 100, -1), (1, k.MOTION_WAIT, 0, 0, 0, 0))
        preview = k.Knob(lambda: self.now, phone=True)
        preview.sample(0)
        preview.encoder(.05, 100, -1)
        self.assertEqual(motion(preview), (1, k.MOTION_PREVIEW, 0, 0, 0, 0))

    def test_zero_step_constant_and_assist_share_continuous_signed_positions(self):
        s = self.state
        s.mark_motor_ready()
        self.assertEqual(self.feed(.05, 32760, 12), (1, k.MOTION_LIVE, 1, 50, 0, 12))
        self.assertEqual(self.feed(.10, 8, 12), (1, k.MOTION_LIVE, 1, 100, 16, 12))
        s.click()
        self.assertEqual(self.feed(.15, 32750, -13), (1, k.MOTION_LIVE, 1, 150, -10, -13))
        self.assertEqual(s.step, 0)
        self.assertIsNone(s.encoder_seen)  # 实测曲线不启用助力看门狗。
        self.assertEqual(len(s.phone_snapshot()), 10)
        self.assertEqual(len(s.phone_motion()), 14)
        self.assertEqual(self.feed(.15, 900, 0), (1, k.MOTION_LIVE, 1, 150, -10, -13))
        command(s, 12)
        control = s.phone_snapshot()
        snapshot_before = (s.phone_until, s.revision)
        motion(s)
        self.assertEqual(s.phone_snapshot(), control)
        self.assertEqual((s.phone_until, s.revision), snapshot_before)

    def test_invalid_ambiguous_and_expired_feedback_break_segments(self):
        s = self.state
        s.mark_motor_ready()
        self.feed(.05, 0, 0)
        self.assertEqual(self.feed(.10, k.TURN//2, -1), (1, k.MOTION_LIVE, 2, 100, 0, -1))
        self.assertEqual(self.feed(.15, k.TURN, 0), (1, k.MOTION_LOST, 0, 0, 0, 0))
        self.assertEqual(self.feed(.20, 50, 0), (1, k.MOTION_LIVE, 3, 200, 0, 0))
        self.assertEqual(self.feed(.25, 50, 331), (1, k.MOTION_LOST, 0, 0, 0, 0))
        self.assertEqual(self.feed(.30, 75, 0), (1, k.MOTION_LIVE, 4, 300, 0, 0))
        self.assertEqual(self.feed(.45, 80, 0), (1, k.MOTION_LIVE, 5, 450, 0, 0))
        for i in range(5, 11):
            self.now = i/10
            s.sample(s.index)
        self.assertEqual(motion(s), (1, k.MOTION_LOST, 0, 0, 0, 0))
        self.assertEqual(self.feed(1.05, 90, -2), (1, k.MOTION_LIVE, 6, 1050, 0, -2))
        s.stop("台架停止")
        self.assertEqual(motion(s), (1, k.MOTION_LOST, 0, 0, 0, 0))

    def test_confirmed_drive_replies_only_even_at_zero(self):
        s, motor = k.Knob(real=True, phone=True), Motor()
        s.sample(0)
        motor.mode = driver.CURRENT
        samples = []
        feedback = iter([(32760, 9), (8, 9), (32750, -12)])

        def answer(packet):
            reply = motor(packet)
            if len(motor.values) == 3 and packet[1] == driver.m.DRIVE:
                return driver.m.frame(1, driver.CURRENT, bytes.fromhex("0000 7FFF FF00 00"))
            if packet[1] == driver.m.DRIVE and 1 < len(motor.values) < 6:
                angle, rpm = next(feedback)
                return driver.m.frame(1, driver.m.DRIVE, struct.pack(">hhHB", 0, rpm, angle, 0))
            return reply

        def record(at, angle, rpm):
            s.encoder(at, angle, rpm)
            samples.append(motion(s)[1:])

        with emulator(answer) as (fd, _), patch.object(driver.m, "PERIOD", .002):
            driver.run(fd, lambda: len(motor.values) >= 5, live_target=s.motor_target,
                       on_encoder=record, on_ready=s.mark_motor_ready)
        self.assertEqual([(status, segment, position, rpm) for status, segment, _, position, rpm in samples],
                         [(k.MOTION_LIVE, 1, 0, 9), (k.MOTION_LIVE, 1, 16, 9),
                          (k.MOTION_LIVE, 1, -10, -12)])
        self.assertFalse(any(motor.values))


class SharedSetting(unittest.TestCase):
    def setUp(self):
        self.now = 0.
        self.state = k.Knob(lambda: self.now, real=True, phone=True)

    def ready(self):
        self.state.sample(15)
        self.state.mark_motor_ready()

    def test_boot_ignores_inputs_until_zero_and_current_mode_confirmed(self):
        s = self.state
        for index in (None, 7, 8):
            if index is not None:
                s.sample(index)
            with self.assertRaisesRegex(ValueError, "未就绪"):
                command(s, 50)
            self.assertEqual(snapshot(s)[:4], (2, 0, 0, 0))
            self.assertEqual(s.motor_target(), 0.)
        s.mark_motor_ready()
        self.assertEqual(snapshot(s)[:4], (3, 0, 0, 0))
        s.sample(9)
        self.assertEqual(snapshot(s)[:4], (3, 0, 1, 8))

    def test_latest_valid_setting_and_no_echo_from_encoder_index(self):
        self.ready()
        s = self.state
        s.sample(0)
        self.assertEqual(snapshot(s)[:4], (3, 0, 1, 8))
        command(s, 25)
        s.sample(0)
        self.assertEqual(snapshot(s)[:4], (7, 0, 25, 200))
        seen = s.revision
        s.sample(15)
        self.assertEqual(snapshot(s)[:4], (3, 0, 24, 192))
        with self.assertRaisesRegex(ValueError, "已变化"):
            command(s, 50, revision=seen)
        s.drop_phone()
        command(s, op=4)
        self.assertEqual(s.motor_target(), .192)
        command(s, op=3, revision=seen)
        self.assertEqual(s.motor_target(), 0.)
        self.assertFalse(s.stopped())

    def test_lease_can_only_hold_latest_phone_value_never_replay_after_expiry(self):
        self.ready()
        s = self.state
        command(s, 50)
        seen = s.revision
        for i in range(1, 9):
            self.now = i / 10
            s.sample(15)
        command(s, op=2, revision=seen)
        for i in range(9, 17):
            self.now = i / 10
            s.sample(15)
            self.assertEqual(s.motor_target(), .400)
        command(s, op=2, revision=(seen-1) & 0xffffffff)
        for i in range(17, 20):
            self.now = i / 10
            s.sample(15)
        self.assertEqual(s.motor_target(), 0.)
        self.assertFalse(s.stopped())
        command(s, op=2, revision=seen)
        with self.assertRaisesRegex(ValueError, "已变化"):
            command(s, 50, revision=seen)
        s.sample(0)
        self.assertEqual(s.motor_target(), .008)

    def test_disconnect_screen_loss_and_invalid_payloads(self):
        self.ready()
        s = self.state
        for packet in (b"", bytes(7), k.PHONE_PACKET.pack(0x53, 1, 51, s.revision),
                       k.PHONE_PACKET.pack(0x53, 2, 1, s.revision)):
            with self.assertRaises(ValueError):
                s.phone_command(packet)
        command(s, 8)
        s.drop_phone()
        self.assertEqual(snapshot(s)[:4], (3, 0, 0, 0))
        command(s, 10)
        self.now = k.LEASE
        self.assertTrue(s.stopped())
        self.assertEqual(snapshot(s)[:4], (2, 0, 0, 0))
        with self.assertRaisesRegex(ValueError, "未就绪"):
            command(s, 30)

    def test_knob_at_limit_also_takes_over_and_both_sources_reset_assist(self):
        self.ready()
        s = self.state
        s.click()
        s.assist.fraction = .25
        command(s, 50)
        self.assertEqual(snapshot(s)[:4], (7, 1, 50, 400))
        s.assist.fraction = .25
        self.assertEqual(snapshot(s)[:4], (7, 1, 50, 300))
        seen = s.revision
        s.sample(0)
        self.assertEqual(snapshot(s)[:4], (3, 1, 50, 300))
        self.assertNotEqual(s.revision, seen)
        s.drop_phone()
        s.sample(15)
        self.assertEqual(snapshot(s)[:4], (3, 1, 49, 392))


class BenchEmulation(unittest.TestCase):
    def test_one_motor_worker_phone_to_screen_then_knob_to_phone(self):
        s, motor = k.Knob(real=True, phone=True), Motor()
        motor.mode = driver.CURRENT
        tiles = json.loads((k.HERE/"tile_map.json").read_text())
        outputs = []
        seen = []
        deadline = time.monotonic()+4

        class Screen:
            index, progress, buffer = 15, 0, b""

            def write(self, data):
                if data != k.PROBE:
                    outputs.append(struct.unpack_from(">HHH", data, 6))
                    return
                if self.progress == 0 and s.motor_ready:
                    seen.append(snapshot(s)[:4])
                    self.assert_boot_zero()
                    command(s, 5)
                    self.progress = 1
                elif self.progress == 1 and motor.values[-1:] == [driver.raw_target(.040)]:
                    seen.append(snapshot(s)[:4])
                    self.index, self.progress = 0, 2
                elif self.progress == 2 and motor.values[-1:] == [driver.raw_target(.048)]:
                    seen.append(snapshot(s)[:4])
                    s.drop_phone()
                    self.progress = 3
                elif self.progress == 3:
                    seen.append(snapshot(s)[:4])
                    s.stop("终端请求停止")
                    return
                self.buffer += frame(k.PROBE[3:8]+struct.pack('>H', self.index))

            def assert_boot_zero(self):
                if not motor.values or any(motor.values):
                    raise AssertionError("接受手机调档前必须只有零指令")

            def read(self, _):
                time.sleep(.005)
                if time.monotonic() >= deadline:
                    raise AssertionError("台架联调模拟超时")
                data, self.buffer = self.buffer, b""
                return data

        def run(state, port):
            driver.run(fd, state.stopped, live_target=state.motor_target, on_encoder=state.encoder,
                       on_ready=state.mark_motor_ready)

        with emulator(motor) as (fd, _), patch.object(driver.m, "PERIOD", .002):
            self.assertEqual(k.serve(Screen(), s, tiles, motor_port="模拟", run_motor=run), 0)
        self.assertEqual(seen, [(3, 0, 0, 0), (7, 0, 5, 40), (3, 0, 6, 48), (3, 0, 6, 48)])
        self.assertIn((5, 0, 5), outputs)
        self.assertIn((6, 0, 6), outputs)
        self.assertEqual(outputs[-1], (0, 0, 0))
        self.assertEqual(motor.values[-1], 0)


class Launcher(unittest.TestCase):
    def test_does_not_start_control_if_ble_registration_failed(self):
        state = k.Knob(real=True, phone=True)
        def serve(*_, **__):
            raise RuntimeError("广播注册失败")
        with patch.dict(sys.modules, {"fitness_board": type("Board", (), {"serve": serve})}):
            with self.assertRaisesRegex(RuntimeError, "广播注册失败"):
                with k.phone_server(state, None, threading.Event()):
                    self.fail("BLE 失败后不应进入执行器控制")
        self.assertTrue(state.stopped())

    def test_terminal_cleanup_closes_ble_without_another_motor_session(self):
        state = k.Knob(phone=True)
        lane = []

        def serve(adapter, *, shared, on_ready, stop_event):
            lane.append((adapter, shared))
            on_ready()
            if not stop_event.wait(2):
                raise AssertionError("BLE 服务未收到退出通知")
            lane.append("关闭")

        with patch.dict(sys.modules, {"fitness_board": type("Board", (), {"serve": serve})}):
            with k.phone_server(state, "hci1", threading.Event()):
                self.assertEqual(lane, [("hci1", state)])
        self.assertEqual(lane[-1], "关闭")
