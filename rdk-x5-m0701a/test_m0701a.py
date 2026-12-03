"""离线测试：使用 Linux 伪终端模拟转换器和电机，不访问 USB 串口。"""

from contextlib import contextmanager, redirect_stdout, redirect_stderr
import io
import os
from pathlib import Path
import pty
import select
import threading
import time
import unittest

import m0701a as m


def status_reply(mode, rpm=0, fault=0):
    return m.frame(1, mode, b"\0\0" + rpm.to_bytes(2, "big", signed=True) + bytes((27, 0, fault)))


@contextmanager
def emulator(reply_to):
    master, slave = pty.openpty()
    seen = []
    errors = []
    halt = threading.Event()

    def serve():
        try:
            buffered = bytearray()
            while not halt.is_set():
                if not select.select([master], [], [], 0.05)[0]:
                    continue
                buffered.extend(os.read(master, 256))
                while len(buffered) >= m.FRAME_SIZE:
                    command = bytes(buffered[:m.FRAME_SIZE])
                    del buffered[:m.FRAME_SIZE]
                    seen.append(command)
                    reply = reply_to(command)
                    if reply:
                        # 带前导噪声和本地回显，且把有效回复拆成两段。
                        os.write(master, b"\xAA\x55\xFF" + command + reply[:3])
                        time.sleep(0.005)
                        os.write(master, reply[3:])
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=serve)
    worker.start()
    try:
        with m.serial_port(Path(os.ttyname(slave))) as fd:
            yield fd, seen
    finally:
        halt.set()
        worker.join()
        os.close(slave)
        os.close(master)
        if errors:
            raise errors[0]


class TestMotor(unittest.TestCase):
    def test_manual_vectors(self):
        self.assertEqual(m.crc8(b"123456789"), 0xA1)
        self.assertEqual(m.speed_frame(1, 0), bytes.fromhex("01 64 00 00 00 00 00 00 00 50"))
        self.assertEqual(m.speed_frame(1, 30), bytes.fromhex("01 64 00 1E 00 00 00 00 00 18"))
        self.assertEqual(m.speed_frame(1, -30), bytes.fromhex("01 64 FF E2 00 00 00 00 00 11"))
        self.assertEqual(m.speed_frame(1, 30, 10), bytes.fromhex("01 64 00 1E 00 00 0A 00 00 72"))
        self.assertEqual(m.frame(1, m.STATUS), bytes.fromhex("01 74 00 00 00 00 00 00 00 04"))
        self.assertEqual(m.frame(2, m.STATUS), bytes.fromhex("02 74 00 00 00 00 00 00 00 F1"))

    def test_reject_echo_wrong_id_bad_crc(self):
        request = m.frame(1, m.STATUS)
        valid = status_reply(m.SPEED_MODE)
        invalid = valid[:-1] + bytes((valid[-1] ^ 1,))
        wrong_id = m.frame(2, m.SPEED_MODE)
        buffered = bytearray(b"\xAA\x55\xFF" + request + wrong_id + invalid + valid)
        self.assertEqual(m.matching_reply(buffered, request, 1, (m.SPEED_MODE, m.STATUS)), valid)
        self.assertIsNone(m.matching_reply(bytearray(request), request, 1, (m.STATUS,)))

    def test_status_mode_fallback_and_no_drive(self):
        def answer(command):
            return status_reply(m.STATUS if command[0] == 1 else m.SPEED_MODE)

        with emulator(answer) as (fd, seen):
            self.assertEqual(m.status(fd, 1)[1], m.SPEED_MODE)
        self.assertEqual([(frame[0], frame[1]) for frame in seen], [(1, m.STATUS), (0xC8, m.STATUS)])

    def test_never_moves_without_verified_speed_mode(self):
        with emulator(lambda _: status_reply(0x01)) as (fd, seen), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(m.MotorError, "速度环"):
                m.jog(fd, 1, 10, 0.12, lambda: False)
        self.assertTrue(seen)
        self.assertTrue(all(frame[1] == m.STATUS for frame in seen))

    def test_never_moves_when_either_status_request_times_out(self):
        with emulator(lambda _: None) as (fd, seen):
            with self.assertRaises(m.ReplyTimeout):
                m.jog(fd, 1, 10, 0.12, lambda: False)
        self.assertEqual([frame[1] for frame in seen], [m.STATUS, m.STATUS])

    def test_jog_stops_after_normal_completion_or_interruption(self):
        for interrupt_after_movement in (False, True):
            with self.subTest(interrupt_after_movement=interrupt_after_movement):
                speeds = []

                def answer(command):
                    if command[1] == m.STATUS:
                        return status_reply(m.SPEED_MODE)
                    rpm = m.signed(command[2:4])
                    speeds.append(rpm)
                    return status_reply(m.DRIVE, rpm)

                with emulator(answer) as (fd, seen), redirect_stdout(io.StringIO()) as output:
                    m.jog(fd, 1, 10, 0.12, lambda: interrupt_after_movement and bool(speeds))
                self.assertEqual(speeds[0], 10)
                self.assertEqual(speeds[-2:], [0, 0])
                self.assertIn("回报接近 0 rpm", output.getvalue())
                self.assertTrue(all(frame[0] == 1 for frame in seen))

    def test_rejects_fault_during_jog_and_still_sends_zero(self):
        speeds = []

        def answer(command):
            if command[1] == m.STATUS:
                return status_reply(m.SPEED_MODE)
            rpm = m.signed(command[2:4])
            speeds.append(rpm)
            return status_reply(m.DRIVE, rpm, fault=0x02 if rpm else 0)

        with emulator(answer) as (fd, _), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(m.MotorError, "故障码 0x02"):
                m.jog(fd, 1, 10, 0.12, lambda: False)
        self.assertEqual(speeds, [10, 0, 0])

    def test_failure_to_confirm_stop_is_reported(self):
        def answer(command):
            return status_reply(m.SPEED_MODE) if command[1] == m.STATUS else None

        with emulator(answer) as (fd, seen), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(m.MotorError, "切断电机"):
                m.jog(fd, 1, 10, 0.12, lambda: False)
        self.assertEqual([m.signed(cmd[2:4]) for cmd in seen if cmd[1] == m.DRIVE], [10] + [0] * 5)

    def test_trial_limit_and_explicit_confirmation(self):
        for argv in (["jog"], ["jog", "--confirm", "--rpm", "31"], ["jog", "--confirm", "--seconds", "nan"]):
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                m.parse(argv)


if __name__ == "__main__":
    unittest.main()
