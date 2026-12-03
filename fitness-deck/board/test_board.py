import io
import unittest
from contextlib import redirect_stdout
from fitness_board import describe, log


class Events(unittest.TestCase):
    def test_all_turns_and_wrap(self):
        for start in range(3):
            for direction, delta in ((1, 1), (2, -1)):
                end = (start + delta) % 3
                text = describe(bytes((1, direction, start, end, 0)))
                self.assertIn("左滑" if delta == 1 else "右滑", text)
                self.assertIn(f"→ {end + 1:02d}", text)

    def test_preset(self):
        for step in range(51):
            self.assertIn(f"{step / 10:.1f} kg", describe(bytes([3, 3, step, 0, 255])))
        for packet in ([3, 3, 51, 0, 0], [3, 3, 25, 1, 0], [3, 2, 25, 0, 0]):
            with self.assertRaises(ValueError):
                describe(bytes(packet))

    def test_invalid(self):
        for packet in (b"", bytes([1, 1, 0, 1]), bytes([3, 1, 0, 1, 0]), bytes([2, 1, 6, 7, 0]),
                       bytes([1, 0, 0, 1, 1]), bytes([1, 1, 2, 1, 8]),
                       bytes([1, 2, 8, 0, 1])):
            with self.assertRaises(ValueError):
                describe(packet)

    def test_terminal(self):
        output = io.StringIO()
        with redirect_stdout(output):
            log(describe(bytes([1, 1, 0, 1, 1])))
        self.assertIn("#001 左滑  01 杠铃硬拉 → 02 战绳训练\n", output.getvalue())

    def test_pinx(self):
        for i in range(7):
            for direction, step in [(1, 1), (2, -1)]:
                describe(bytes((2, direction, i, (i + step) % 7, 1)))
        self.assertIn("单臂侧平举 → 01 高位下拉", describe(bytes((2, 1, 6, 0, 1))))
