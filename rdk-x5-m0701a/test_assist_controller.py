import unittest

from assist_controller import AssistController, Config, RepStats

BASE = 0.10


def rep(velocity, duration=1.0, stall=0.0, longest=0.0):
    return RepStats(duration=duration, mean_velocity=velocity, stall_fraction=stall, longest_stall=longest)


class AssistTest(unittest.TestCase):
    def setUp(self):
        self.c = AssistController(BASE)

    def test_calibration_keeps_constant_torque(self):
        for _ in range(3):
            d = self.c.observe_rep(rep(1.00))
            self.assertEqual(d.assist, 0.0)
            self.assertEqual(d.torque_nm, BASE)
        self.assertEqual(self.c.reason, '恒定阻力')

    def test_no_assist_while_fresh(self):
        for _ in range(3):
            self.c.observe_rep(rep(1.00))
        d = self.c.observe_rep(rep(0.95))
        self.assertEqual(d.assist, 0.0)
        self.assertLess(d.fatigue, 0.35)

    def test_assist_ramps_with_fatigue_and_is_capped(self):
        for _ in range(3):
            self.c.observe_rep(rep(1.00))
        last = None
        for velocity in (0.85, 0.75, 0.65, 0.55):
            last = self.c.observe_rep(rep(velocity, duration=1.0 + (1 - velocity)))
            self.assertLessEqual(last.assist, Config().max_assist + 1e-9)
        self.assertGreater(last.assist, 0.0)
        self.assertLess(last.torque_nm, BASE)
        self.assertEqual(self.c.torque_nm('eccentric'), BASE)

    def test_ramp_is_rate_limited(self):
        for _ in range(3):
            self.c.observe_rep(rep(1.00))
        d = self.c.observe_rep(rep(0.20, duration=2.0, stall=0.5))
        self.assertLessEqual(d.assist, Config().rise_per_rep + 1e-9)

    def test_recovery_releases_assist(self):
        for _ in range(3):
            self.c.observe_rep(rep(1.00))
        for _ in range(3):
            self.c.observe_rep(rep(0.60, duration=1.6))
        peak = self.c.assist
        self.assertGreater(peak, 0.0)
        for _ in range(4):
            self.c.observe_rep(rep(1.00))
        self.assertLess(self.c.assist, peak)

    def test_stop_recommended_on_critical_stall(self):
        for _ in range(3):
            self.c.observe_rep(rep(1.00))
        d = self.c.observe_rep(rep(0.40, duration=3.0, stall=0.6, longest=1.5))
        self.assertTrue(d.stop_recommended)
        self.assertIn('结束', d.reason)

    def test_safety_zero(self):
        self.assertEqual(self.c.safety_zero('过流'), 0.0)
        self.assertEqual(self.c.torque_nm('concentric'), 0.0)
        self.assertTrue(self.c.stop_recommended)

    def test_rejects_bad_reps(self):
        with self.assertRaises(ValueError):
            self.c.observe_rep(rep(0))
        with self.assertRaises(ValueError):
            AssistController(0)


if __name__ == '__main__':
    unittest.main()
