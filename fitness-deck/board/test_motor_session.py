import contextlib
import pathlib
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "rdk-x5-m0701a"))
from test_constant_torque import Motor
from test_m0701a import emulator
import motor_session as ms


class Bench(unittest.TestCase):
    def test_realtime_then_stop_or_loss(self):
        for stop in (True, False):
            with self.subTest(stop=stop):
                fake = Motor()
                session = ms.MotorSession("/unused", lambda _: None)
                def cmd(op, value):
                    session.command(bytes([0x44, op, value]) + b"12345678")
                def wait_value(raw):
                    deadline = time.monotonic() + 2
                    while fake.values[-1:] != [raw] and time.monotonic() < deadline:
                        cmd(2, current)
                        time.sleep(.015)
                    self.assertEqual(fake.values[-1:], [raw])
                with emulator(fake) as (fd, _), patch.object(ms.motor.m, "serial_port", return_value=contextlib.nullcontext(fd)):
                    current = 4
                    cmd(1, current)
                    try:
                        wait_value(ms.motor.raw_target(.04))
                        current = 1
                        cmd(2, current)
                        wait_value(ms.motor.raw_target(.01))
                        if stop:
                            cmd(3, 0)
                        else:
                            session.thread.join(2.5)
                        self.assertFalse(session.thread.is_alive())
                        self.assertIsNone(session.fault)
                        self.assertEqual(fake.values[-1], 0)
                        with self.assertRaises(ValueError):
                            cmd(2, 1)
                    finally:
                        session.halt()

    def test_reject_unarmed_or_out_of_range(self):
        session = ms.MotorSession("/unused", print)
        for op, value in ((2,1),(1,66),(0,0),(3,10)):
            with self.assertRaises(ValueError):
                session.command(bytes([0x44,op,value])+b"12345678")
        self.assertIsNone(session.thread)
