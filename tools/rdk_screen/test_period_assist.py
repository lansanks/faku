import math
import unittest

from period_assist import PeriodAssist, TurningPoints


def trajectory(periods):
    """生成端点、幅度都移动且跨单圈边界的合成轨迹；从峰顶开始。"""
    tick = 0
    for i, period in enumerate(periods):
        count = round(period / .05)
        for j in range(count):
            phase = j / count
            pos = 31900 + 9*tick + (4000+10*(i+phase))*math.cos(2*math.pi*phase)
            yield tick*.05, round(pos) % 32768
            tick += 1


class PeriodTests(unittest.TestCase):
    def test_wrap_and_moving_bounds(self):
        p = PeriodAssist()
        periods = []
        for now, raw in trajectory([1.]*8 + [2.]*3):
            before = p.latest
            p.feed(now, raw, 0)
            if before is not p.latest:
                periods.append(p.latest)
        self.assertEqual([round(r[0], 2) for r in periods], [1.]*7+[2.]*2)
        self.assertEqual([r[-2:] for r in periods[-2:]], [(.5, 7)]*2)

    def test_drops_discontinuous_repetition_and_ignores_jitter(self):
        t = TurningPoints()
        for j in range(100):
            self.assertIsNone(t.feed(j*.05, (1000+200*(j%2)) % 32768, 0))
        for j in range(150):
            self.assertIsNone(t.feed(10+j*.05, (j*2300) % 32768, 84))
        durations = []
        for now, raw in trajectory([1.]*6):
            if 2 <= now < 3.5:
                continue
            period = t.feed(20+now, raw, 0)
            if period is not None:
                durations.append(round(period, 3))
        self.assertTrue(durations)
        self.assertEqual(set(durations), {1.})

    def test_one_sided_frozen_reference_and_recovery(self):
        p = PeriodAssist()
        for _ in range(5):
            p.observe(2.)
        baseline = p.history.copy()
        for period, relief in ((2.5, 1/6), (2.5, 1/6), (4., .5), (20., .5)):
            old = p.filtered
            p.observe(period)
            self.assertAlmostEqual(p.fraction, relief)
            self.assertAlmostEqual(p.filtered, .2*old+.8*period)
            self.assertEqual(p.history, baseline)
        for period in (2., 1.):
            p.observe(period)
            self.assertEqual(p.fraction, 0.)
        self.assertEqual(p.history, baseline+[.5, 1.])

    def test_mean_gate_and_historical_spread(self):
        p = PeriodAssist()
        for pace in (.01, .01, 1., 1., 1.):
            p.observe(1/pace)
        p.observe(1/.7)  # 低于中位数但高于均值：不减阻
        self.assertEqual(p.fraction, 0.)
        p = PeriodAssist()
        for pace in (.8, .9, 1., 1.1, 1.2):
            p.observe(1/pace)
        p.observe(1/.7)
        self.assertAlmostEqual(p.latest[2], .3/(1.4826*.1))
        self.assertEqual(p.fraction, 0.)
        for invalid in (0., -1., math.nan, math.inf):
            with self.assertRaises(ValueError):
                p.observe(invalid)
