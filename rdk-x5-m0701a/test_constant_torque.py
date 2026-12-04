from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import constant_torque as c
import m0701a as m
from test_m0701a import emulator


class Motor:
    def __init__(self, switch=True, overspeed=False):
        self.mode = m.SPEED_MODE
        self.switch = switch
        self.overspeed = overspeed
        self.frames = []
        self.values = []
        self.raw = 0

    def __call__(self, frame):
        self.frames.append(frame)
        if frame[1] == 0xA0:
            if self.switch and self.frames.count(frame) == 5:
                self.mode = c.CURRENT
            return None
        if frame[1] == m.DRIVE:
            self.raw = m.signed(frame[2:4])
            self.values.append(self.raw)
            if self.raw:
                assert self.mode == c.CURRENT
        rpm = 31 if self.raw and self.overspeed else 0
        return m.frame(1, self.mode if frame[1] == m.STATUS else m.DRIVE,
                       self.raw.to_bytes(2, "big", signed=True) + bytes((0, rpm, 25, 0, 0)))


class TorqueTest(unittest.TestCase):
    def test_fault_exits_and_each_run_has_a_log(self):
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory) / "log"
            for _ in range(2):
                proc = subprocess.run(
                    [sys.executable, "-B", c.__file__, "--confirm", "--port",
                     str(Path(directory) / "missing"), "--log-dir", str(logs)],
                    capture_output=True, text=True, timeout=3,
                )
                self.assertEqual(proc.returncode, 1)
                self.assertIn("未启动或已中止", proc.stderr)
            paths = list(logs.glob("*.log"))
            self.assertEqual(len(paths), 2)
            for path in paths:
                self.assertIn("异常退出", path.read_text())

    def test_non_mode_feedback_is_logged_but_not_accepted_as_mode(self):
        motor = Motor()
        motor.mode = c.CURRENT
        wrong = bytes.fromhex("01 64 03 6C FF B2 53 6C 00 7E")
        events = []

        def answer(frame):
            reply = motor(frame)
            if frame[1] == m.STATUS and len(motor.values) > 1:
                return wrong
            return reply

        with emulator(answer) as (fd, _), patch.object(c, "MODE_CHECK_PERIOD", .03), \
                patch.object(m, "PERIOD", .001), self.assertRaises(m.ReplyTimeout):
            c.run(fd, lambda: len(motor.frames) > 50, lambda event, data: events.append((event, data)))
        self.assertEqual(motor.values[0], 0)
        self.assertTrue(all(v > 0 for v in motor.values[1:-1]))
        self.assertEqual(motor.values[-1], 0)
        received = b"".join(bytes.fromhex(data) for event, data in events if event == "RX")
        self.assertIn(wrong, received)
        self.assertIn(("TX", "C8 74 00 00 00 00 00 00 00 8A"), events)
        self.assertNotIn(("匹配回包", m.hexstr(wrong)), events)
        self.assertIn("模式补查", [event for event, _ in events])
        self.assertIn("中止原因", [event for event, _ in events])
        self.assertEqual(events[-1][0], "结束置零")

    def test_startup_recovers_with_addressed_query_and_no_redundant_first_check(self):
        for first in (None, bytes.fromhex("01 64 FF FE 00 00 2F C6 00 E2")):
            with self.subTest(c8_reply=first):
                motor = Motor()
                motor.mode = c.CURRENT
                events, ready = [], []

                def answer(frame):
                    reply = motor(frame)
                    if frame[:2] == bytes((m.LEGACY_HEADER, m.STATUS)):
                        return first
                    return reply

                with emulator(answer) as (fd, seen), patch.object(m, "PERIOD", .001):
                    c.run(fd, lambda: len(motor.values) >= 2,
                          lambda event, message: events.append(event),
                          on_ready=lambda: ready.append(tuple(motor.values)))
                self.assertEqual([(f[0], f[1]) for f in seen], [
                    (m.LEGACY_HEADER, m.STATUS), (c.ID, m.STATUS),
                    (c.ID, m.DRIVE), (c.ID, m.STATUS), (c.ID, m.DRIVE), (c.ID, m.DRIVE),
                ])
                self.assertEqual(motor.values, [0, 31, 0])
                self.assertEqual(ready, [(0,)])
                self.assertIn("模式补查", events)
                self.assertIn("模式补查结果", events)

    def test_startup_does_not_accept_drive_or_status_as_mode(self):
        for reply in (None, m.frame(1, m.DRIVE, bytes.fromhex("FFFF 0000 2FC1 00")),
                      m.frame(1, m.STATUS, bytes.fromhex("FFFF 0000 1A00 00"))):
            with self.subTest(reply=reply):
                with emulator(lambda _: reply) as (fd, seen), self.assertRaises(m.ReplyTimeout):
                    c.run(fd, lambda: False)
                self.assertEqual([f[1] for f in seen], [m.STATUS]*3)

    def test_hold_then_interrupt(self):
        motor = Motor()
        with emulator(motor) as (fd, _), patch.object(m, "PERIOD", 0.001):
            c.run(fd, lambda: motor.values.count(630) >= 4)
        self.assertEqual(motor.values[-1], 0)
        self.assertEqual(max(motor.values), 630)
        self.assertGreater(min(x for x in motor.values if x), 0)
        self.assertIn(bytes.fromhex("01 A0 00 00 00 00 00 00 00 01"), motor.frames)

    def test_runtime_recovers_in_zero_and_nonzero_without_driving_during_retry(self):
        sample = bytes.fromhex("01 64 FF FF 00 00 2F C1 00 BB")
        for target in (0., .10):
            for address in (c.ID, m.LEGACY_HEADER):
                with self.subTest(target=target, address=address):
                    motor = Motor()
                    motor.mode = c.CURRENT
                    queries = []

                    def answer(frame):
                        reply = motor(frame)
                        if frame[1] != m.STATUS or len(motor.values) < 2:
                            return reply
                        queries.append((len(motor.frames)-1, frame[0]))
                        if len(queries) == 1:
                            return sample
                        if frame[0] != address:
                            return m.frame(1, m.STATUS, bytes.fromhex("0000 0000 1C00 00"))
                        return reply

                    first = [m.LEGACY_HEADER, c.ID] + ([m.LEGACY_HEADER] if address == m.LEGACY_HEADER else [])
                    checks = len(first)+1
                    with emulator(answer) as (fd, _), patch.object(c, "MODE_CHECK_PERIOD", .03), \
                            patch.object(m, "PERIOD", .001):
                        c.run(fd, lambda: len(queries) >= checks and motor.frames[-1][1] == m.DRIVE,
                              torque_nm=target)
                    self.assertEqual([addr for _, addr in queries], first+[address])
                    self.assertEqual([i for i, _ in queries[:len(first)]],
                                     list(range(queries[0][0], queries[0][0]+len(first))))
                    resumed = motor.frames[queries[len(first)-1][0]+1]
                    self.assertEqual(resumed[1], m.DRIVE)
                    self.assertEqual(m.signed(resumed[2:4]) > 0, target > 0)
                    self.assertEqual(motor.values[-1], 0)

    def test_runtime_stops_when_mode_or_feedback_remain_unsafe(self):
        sample = bytes.fromhex("01 64 FF FE 00 00 2F C5 00 B7")
        for case in ("重复", "换模式", "过流", "故障", "状态帧故障", "静默", "坏校验", "错误地址"):
            with self.subTest(case=case):
                motor = Motor()
                motor.mode = c.CURRENT
                queries = []

                def answer(frame):
                    reply = motor(frame)
                    if frame[1] != m.STATUS or len(motor.values) < 2:
                        return reply
                    queries.append(len(motor.frames) - 1)
                    if case == "过流":
                        return m.frame(1, m.DRIVE, bytes.fromhex("20 00 00 00 00 00 00"))
                    if case == "故障":
                        return m.frame(1, m.DRIVE, bytes.fromhex("00 01 00 00 00 00 01"))
                    if case == "状态帧故障":
                        return m.frame(1, m.STATUS, bytes.fromhex("00 01 00 00 12 00 01"))
                    if case == "静默":
                        return None
                    if case == "坏校验":
                        return sample[:-1] + b"\x00"
                    if case == "错误地址":
                        return m.frame(2, m.DRIVE, sample[2:9])
                    if len(queries) == 1 or case == "重复":
                        return sample
                    if case == "换模式":
                        return m.frame(1, m.SPEED_MODE)
                    return reply

                with emulator(answer) as (fd, _), patch.object(c, "MODE_CHECK_PERIOD", .03), \
                        patch.object(m, "PERIOD", .001), self.assertRaises(m.MotorError):
                    c.run(fd, lambda: len(motor.frames) > 50)
                self.assertEqual(len(motor.frames), queries[-1]+2)
                self.assertEqual(motor.values[-1], 0)
                count = {"重复": 3, "换模式": 2}.get(case, 1)
                self.assertEqual(queries, list(range(queries[0], queries[0]+count)))

    def test_terminal_stop_during_mode_query_skips_retry(self):
        motor = Motor()
        motor.mode = c.CURRENT
        requested = []

        def answer(frame):
            reply = motor(frame)
            if frame[1] == m.STATUS and len(motor.values) > 1:
                requested.append(len(motor.frames))
                return bytes.fromhex("01 64 FF FE 00 00 2F C5 00 B7")
            return reply

        deadline = time.monotonic()+2
        with emulator(answer) as (fd, _), patch.object(c, "MODE_CHECK_PERIOD", .03), \
                patch.object(m, "PERIOD", .001):
            c.run(fd, lambda: bool(requested) or time.monotonic() >= deadline)
        self.assertEqual(requested, [len(motor.frames)-1])
        self.assertEqual(motor.values[-1], 0)

    def test_mode_not_confirmed(self):
        motor = Motor(switch=False)
        with emulator(motor) as (fd, _), self.assertRaisesRegex(m.MotorError, "未确认"):
            c.run(fd, lambda: False)
        self.assertFalse(any(motor.values))

    def test_no_rpm_temperature_or_tracking_limit(self):
        motor = Motor(overspeed=True)

        def feedback(frame):
            reply = motor(frame)
            if reply is None:
                return None
            return m.frame(1, reply[1], bytes.fromhex("06 00") + reply[4:6] + bytes((60, 0, 0)))

        with emulator(feedback) as (fd, _), patch.object(m, "PERIOD", 0.001):
            c.run(fd, lambda: motor.values.count(630) >= 7)
        self.assertEqual(motor.values[-1], 0)

    def test_one_amp_boundary(self):
        for raw in (4095, -4095, 4096, -4096):
            with self.subTest(raw=raw):
                reply = m.frame(1, c.CURRENT, raw.to_bytes(2, "big", signed=True))
                if abs(raw) == 4095:
                    c.guard(reply)
                else:
                    with self.assertRaisesRegex(m.MotorError, "超过 1 A"):
                        c.guard(reply)

    def test_custom_torque(self):
        self.assertEqual(c.raw_target(0), 0)
        self.assertEqual(c.raw_target(0.65), 4095)
        motor = Motor()
        motor.mode = c.CURRENT
        with emulator(motor) as (fd, _), patch.object(m, "PERIOD", 0.001):
            c.run(fd, lambda: len(motor.values) >= 28, torque_nm=0.05)
        self.assertEqual(max(motor.values), 315)
        self.assertEqual(motor.values[-1], 0)

    def test_invalid_torque_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            for value in ("-0.1", "0.651", "nan", "inf", "abc"):
                result = subprocess.run([sys.executable, "-B", c.__file__, "--confirm",
                                         "--port", "/nonexistent", "--log-dir", directory,
                                         "--torque-nm", value], capture_output=True)
                self.assertEqual(result.returncode, 2, value)
            self.assertFalse(list(Path(directory).iterdir()))

    def test_overcurrent_sends_zero(self):
        motor = Motor()

        def feedback(frame):
            reply = motor(frame)
            if motor.raw:
                return m.frame(1, m.DRIVE, bytes.fromhex("F0 00") + reply[4:9])
            return reply

        with emulator(feedback) as (fd, _), self.assertRaisesRegex(m.MotorError, "超过 1 A"):
            c.run(fd, lambda: False)
        self.assertEqual(motor.values, [0, 31, 0])

    def test_lost_link(self):
        motor = Motor()

        def disconnect(frame):
            return None if motor.raw else motor(frame)

        with emulator(disconnect) as (fd, seen), self.assertRaisesRegex(m.MotorError, "切断"):
            c.run(fd, lambda: False)
        self.assertEqual([f[2:4] for f in seen if f[1] == m.DRIVE][-5:], [bytes(2)] * 5)
