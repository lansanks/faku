import math
import unittest

from period_assist import (Cycle, Point, ProfileAssist, Stroke, TURN,
                           TurningPoints, calibrate, relief_for)


def trajectory(halves, centers=None, spans=None):
    """按半程时长和交替极值生成角度/有符号转速，跨单圈边界。"""
    centers = centers if centers is not None else [32000] * (len(halves)+1)
    spans = spans if spans is not None else [8000] * (len(halves)+1)
    ends = [c + (-1 if i % 2 == 0 else 1) * span / 2
            for i, (c, span) in enumerate(zip(centers, spans))]
    tick = 0
    for i, seconds in enumerate(halves):
        count = round(seconds / .05)
        for j in range(count):
            phase = math.pi*j/count
            travel = ends[i+1] - ends[i]
            theta = ends[i] + travel*(1-math.cos(phase))/2
            rpm = travel*math.pi*math.sin(phase)/(2*seconds) * 60/TURN
            yield tick*.05, round(theta) % TURN, round(rpm)
            tick += 1


def example(lo, hi, period, down=20, up=25):
    def half(first, last, at, rpm):
        sign = 1 if last > first else -1
        points = [Point(at + i*period/20, first+(last-first)*i/10,
                        sign*rpm*(1+.1*i)) for i in range(11)]
        return Stroke.from_points(sign, points)
    return Cycle(half(hi, lo, 0, down), half(lo, hi, period/2, up))


def shortened_turn():
    """保留两个零速帧，随后提前回头；用来回归日志里约 77% 行程的情况。"""
    stop_angle = None
    for now, raw, rpm in trajectory([1.]*17, spans=[8000]*14+[4400]+[8000]*3):
        if 13.95 <= now <= 14.05:
            if stop_angle is None:
                stop_angle = raw
            yield now, stop_angle, 0
        else:
            yield now, raw, rpm


def changing_pull():
    """第一轮有快有慢，第二轮算得更少，第三轮再创新高，第四轮恢复正常速度。"""
    scales = {13.35: 1/3, 13.40: .5, 13.45: .25, 15.25: 0., 15.30: .5, 17.45: .22}
    for now, raw, rpm in trajectory([1.]*20):
        yield now, raw, round(rpm * scales.get(round(now, 2), 1.))


def at_resisting_middle():
    assist = ProfileAssist()
    for now, raw, rpm in trajectory([1.]*14):
        assist.feed(now, raw, rpm)
        if now >= 13.5:
            return assist, now, raw
    raise AssertionError("模拟轨迹未进入标定后的阻力段中部")


class ProfileTests(unittest.TestCase):
    def test_five_cycles_reject_timing_and_span_outliers(self):
        cycles = [example(1000, 9000, 2, 20, 12), example(1190, 9490, 2.1, 22, 13),
                  example(840, 8800, 1.9, 18, 11), example(1000, 9000, 4, 10, 6),
                  example(1000, 15000, 2, 35, 20)]
        profile = calibrate(cycles)
        self.assertEqual([i for i, _ in profile.sources], [1, 2, 3])
        self.assertAlmostEqual(profile.period, 2.)
        self.assertAlmostEqual(profile.lower, 1010.)
        self.assertAlmostEqual(profile.upper, 9096.6666666667)
        # 相同虚拟 theta 使用各源的相同行程比例；两个方向互不串线。
        self.assertAlmostEqual(profile.speed_at(-1, .55), 20.*1.45)
        self.assertAlmostEqual(profile.speed_at(1, .55), 12.*1.55)

    def test_insufficient_samples_do_not_create_reference(self):
        clean = example(0, 8000, 2)
        too_small = example(0, 700, 2)
        self.assertIsNone(calibrate([clean, too_small, clean, too_small, too_small]))

    def test_slowdown_mapping(self):
        for slow, relief in ((-.2, 0), (0, 0), (.39, 0), (.40, 0),
                             (.5, 1/12), (.7, .25), (1., .5), (1.1, .5)):
            self.assertAlmostEqual(relief_for(slow), relief)

    def test_identifies_slow_direction_during_motion_and_freezes_profile(self):
        assist = ProfileAssist()
        rows = []
        halves = [1.]*12 + [1., 4., 1., 4., 4., 1., 1.]
        for now, raw, rpm in trajectory(halves, [32000+30*i for i in range(len(halves)+1)],
                                         [8000+10*i for i in range(len(halves)+1)]):
            assist.feed(now, raw, rpm)
            rows.append((now, assist.latest, assist.fraction, assist.profile))
        self.assertTrue(all(r[2] == 0 for r in rows if r[0] < 13))
        self.assertTrue(any(r[1] and r[1].direction == -1 and r[2] > .24
                            for r in rows if 14 <= r[0] < 16))
        self.assertTrue(any(r[1] and r[1].direction == 1 and r[1].slowdown > .40
                            for r in rows if 23 <= r[0] < 26))
        self.assertTrue(all(r[2] >= 0 and r[2] <= .5 for r in rows))
        self.assertTrue(all(r[3] is assist.profile for r in rows if r[3] is not None))

    def test_same_real_speed_different_return(self):
        assist = ProfileAssist()
        for now, raw, rpm in trajectory([1.]*12+[4., 1., 1., 1.]):
            assist.feed(now, raw, rpm)
            self.assertEqual(assist.fraction, 0.)

    def test_middle_stop_relieves_only_after_continuous_confirmation(self):
        assist, now, raw = at_resisting_middle()
        self.assertGreaterEqual(assist.latest.reference_rpm, 20)
        for j in range(1, 10):
            held = assist.feed(now+j*.05, raw, 0)
            self.assertIn("疑似换向", held)
            self.assertEqual(assist.fraction, 0.)
        assist.feed(now+.51, raw, 0)
        self.assertEqual(assist.fraction, .5)
        assist.feed(now+.56, (raw-600) % TURN, -23)
        self.assertLess(assist.frame_relief, .5)
        self.assertEqual(assist.fraction, .5)

    def test_no_new_relief_at_ends_and_preserves_during_return(self):
        assist = ProfileAssist()
        for now, raw, rpm in trajectory([1.]*12+[1., 1., 1.]):
            assist.feed(now, raw, rpm)
            if now >= 13. and rpm == 0:
                self.assertIsNone(assist.latest)
                self.assertEqual(assist.fraction, 0.)
            if now > 13. and assist.latest and assist.latest.direction < 0:
                # 中段卡住后沿正向回去，不应突然恢复设定力矩。
                for j in range(1, 12):
                    assist.feed(now+j*.05, raw, 0)
                self.assertEqual(assist.fraction, .5)
                for j in range(1, 8):
                    assist.feed(now+(j+11)*.05, (raw+j*140) % TURN, 5)
                    self.assertEqual(assist.fraction, .5)
                self.assertEqual(assist.tracker.direction, 1)
                break
        else:
            self.fail("没有进入阻力段中段")

    def test_early_reversal_keeps_prior_relief_instead_of_jump_to_max(self):
        assist = ProfileAssist()
        previous = 0.
        for now, raw, rpm in shortened_turn():
            assist.feed(now, raw, rpm)
            if 13.9 <= now <= 14.4:
                if now < 13.95:
                    previous = assist.fraction
                    self.assertGreater(previous, 0.)
                self.assertEqual(assist.fraction, previous)
        self.assertEqual(assist.fraction, previous)

    def test_relief_keeps_peak_across_multiple_cycles(self):
        assist = ProfileAssist()
        rows = {}
        for now, raw, rpm in changing_pull():
            held = assist.feed(now, raw, rpm)
            rows[round(now, 2)] = (assist.fraction, assist.latest, held)

        first = rows[13.35][0]
        weaker = relief_for(rows[13.40][1].slowdown)
        peak = rows[13.45][0]
        self.assertGreater(weaker, 0.)
        self.assertLess(weaker, first)
        self.assertEqual(rows[13.40][0], first)
        self.assertGreater(peak, first)
        self.assertAlmostEqual(peak, relief_for(rows[13.45][1].slowdown))
        self.assertEqual(relief_for(rows[13.50][1].slowdown), 0.)
        self.assertEqual(rows[14.50][1].direction, 1)
        self.assertIn("端点区", rows[15.20][2])
        self.assertIn("疑似换向", rows[15.25][2])
        self.assertIsNone(rows[15.30][2])
        weaker_next = relief_for(rows[15.30][1].slowdown)
        self.assertGreater(weaker_next, 0.)
        self.assertLess(weaker_next, peak)
        later_peak = rows[17.45][0]
        self.assertGreater(later_peak, peak)
        self.assertAlmostEqual(later_peak, relief_for(rows[17.45][1].slowdown))
        self.assertEqual(relief_for(rows[19.50][1].slowdown), 0.)
        for at, (applied, _, _) in rows.items():
            if at >= 13.45:
                with self.subTest(at=at):
                    self.assertEqual(applied, peak if at < 17.45 else later_peak)

    def test_gap_holds_peak_through_subsequent_confirmed_turns(self):
        assist = ProfileAssist()
        peak = None
        for now, raw, rpm in changing_pull():
            at = round(now, 2)
            if 15.25 <= at <= 15.40:
                continue
            held = assist.feed(now, raw, rpm)
            if at == 13.45:
                peak = assist.fraction
                self.assertGreater(peak, 0.)
            if at == 15.20:
                self.assertEqual(assist.tracker.direction, -1)
                self.assertIsNotNone(assist.tracker.anchor)
            if at == 15.45:
                self.assertEqual(held, "角度轨迹断段")
            if 15.20 <= at <= 17.25:
                self.assertEqual(assist.fraction, peak)
            if at == 17.25:
                self.assertIsNone(held)
                self.assertEqual(assist.frame_relief, 0.)
                break
        else:
            self.fail("断段后没有得到新的完整换向")

    def test_angle_reversal_cancels_wait_even_if_rpm_reports_zero(self):
        assist, now, raw = at_resisting_middle()
        for j in range(1, 10):
            assist.feed(now+j*.05, raw, 0)
        held = assist.feed(now+.51, (raw+180) % TURN, 0)
        self.assertIn("等待确认换向", held)
        self.assertIsNone(assist.near_stop_since)
        self.assertEqual(assist.fraction, 0.)

    def test_gap_cancels_pending_stop_without_consuming_wait(self):
        assist, now, raw = at_resisting_middle()
        assist.feed(now+.05, raw, 0)
        self.assertIsNotNone(assist.near_stop_since)
        assist.feed(now+.60, raw, 0)
        self.assertIsNone(assist.near_stop_since)
        self.assertEqual(assist.fraction, 0.)

    def test_drops_discontinuous_repetition_and_ignores_jitter(self):
        tracker = TurningPoints()
        for j in range(100):
            self.assertIsNone(tracker.feed(j*.05, 1000+200*(j%2), 0))
        for j in range(150):
            self.assertIsNone(tracker.feed(10+j*.05, (j*2300) % TURN, 84))
        durations = []
        for now, raw, rpm in trajectory([1.]*6):
            if 2 <= now < 3.5:
                continue
            stroke = tracker.feed(20+now, raw, rpm)
            if stroke:
                durations.append(round(stroke.end.at-stroke.start.at, 3))
        self.assertTrue(durations)
        self.assertEqual(set(durations), {1.})

    def test_gap_keeps_complete_cycles_and_realigns_encoder_wrap(self):
        assist = ProfileAssist()
        for now, raw, rpm in trajectory([1.]*6):
            assist.feed(now, raw, rpm)
        before = tuple(assist.cycles)
        self.assertEqual(len(before), 2)
        # 中断后从高端重开；新展开位置比原样本少一圈。
        for now, raw, rpm in trajectory([1.]*10):
            if now >= 1.:
                assist.feed(8.+now, raw, rpm)
        self.assertEqual(tuple(assist.cycles[:2]), before)
        self.assertIsNotNone(assist.profile)
        self.assertEqual(len(assist.profile.sources), 5)
        self.assertEqual(assist.profile.period, 2.)
        self.assertEqual((assist.profile.lower, assist.profile.upper), (28000., 36000.))
