"""单电机空载台架：在相同行程位置、相同方向比较角速度。"""
from bisect import bisect_right
from dataclasses import dataclass
from statistics import mean, median


TURN = 32768
MAX_RPM = 330
HYST = 512  # 反向移动约 5.6° 才确认换向
WARMUP = 5
MIN_CLEAN = 3
MIN_REFERENCE_RPM = 3.
EDGE = .10  # 两端不作新减阻决策
SLOW_LIMIT = .40
MAX_RELIEF = .50
NEAR_STOP_RATIO = .20  # 只对接近停转的帧等待确认，不延后普通减速响应
TURN_WAIT = .45  # 实测从零转速到确认换向最长约 0.40 秒
REVERSE_HINT = HYST // 4  # 已回退约 1.4°，不必等 5.6° 的正式换向才阻止加码


@dataclass(frozen=True)
class Point:
    at: float
    theta: int
    rpm: int


@dataclass(frozen=True)
class Stroke:
    direction: int
    start: Point
    end: Point
    progress: tuple
    speeds: tuple

    @property
    def span(self):
        return abs(self.end.theta - self.start.theta)

    @classmethod
    def from_points(cls, direction, points):
        start, end = points[0], points[-1]
        span = (end.theta - start.theta) * direction
        progress = [0.]
        speeds = [max(0, start.rpm * direction)]
        for p in points[1:-1]:
            u = (p.theta - start.theta) * direction / span
            # 只保留该方向上首次越过的位置；回抖不会给同一位置添额外权重。
            if progress[-1] < u < 1 and p.rpm * direction >= 0:
                progress.append(u)
                speeds.append(abs(p.rpm))
        progress.append(1.)
        speeds.append(max(0, end.rpm * direction))
        return cls(direction, start, end, tuple(progress), tuple(speeds))

    def speed_at(self, u):
        # u 在两条曲线上都按低→高定义，回程的采样顺序相反。
        x = u if self.direction > 0 else 1. - u
        if x <= 0:
            return self.speeds[0]
        if x >= 1:
            return self.speeds[-1]
        i = bisect_right(self.progress, x)
        weight = (x - self.progress[i-1]) / (self.progress[i] - self.progress[i-1])
        return self.speeds[i-1] + weight * (self.speeds[i] - self.speeds[i-1])


class TurningPoints:
    def __init__(self):
        self.raw = self.valid_at = self.anchor = None
        self.direction = self.extreme = 0
        self.points = []

    @property
    def pos(self):
        return self.points[-1].theta

    def feed(self, now, raw, rpm):
        dt = now - self.points[-1].at if self.points else 0.
        delta = (raw - self.raw + TURN//2) % TURN - TURN//2 if self.points else 0
        # 只展开能排除跨半圈的间隔；不能跨一次失联拼成一个动作。
        if not 0 < dt < 30/MAX_RPM or abs(delta) == TURN//2 or abs(rpm) > MAX_RPM:
            self.__init__()
            if abs(rpm) <= MAX_RPM:
                self.raw = raw
                self.points = [Point(now, raw, rpm)]
            return None
        self.raw, self.valid_at = raw, now
        self.points.append(Point(now, self.pos + delta, rpm))
        if not self.direction:
            travel = self.pos - self.points[0].theta
            if abs(travel) >= HYST:
                self.direction = 1 if travel > 0 else -1
                self.extreme = len(self.points) - 1
            return None
        advance = self.direction * (self.pos - self.points[self.extreme].theta)
        if advance > 0:
            self.extreme = len(self.points) - 1
        elif advance <= -HYST:
            stroke = (Stroke.from_points(self.direction, self.points[:self.extreme+1])
                      if self.anchor is not None else None)
            self.points = self.points[self.extreme:]
            self.anchor = self.points[0]
            self.direction *= -1
            self.extreme = len(self.points) - 1
            return stroke
        return None


@dataclass(frozen=True)
class Cycle:
    first: Stroke
    second: Stroke
    offset: int = 0

    @property
    def period(self):
        return self.second.end.at - self.first.start.at

    @property
    def bounds(self):
        # 同一侧在周期首尾各测一次；用中点代表这一周期的那一端。
        same_side = (self.first.start.theta + self.second.end.theta) / 2.
        opposite = self.first.end.theta
        return min(same_side, opposite) + self.offset, max(same_side, opposite) + self.offset

    def stroke(self, direction):
        return self.first if direction == self.first.direction else self.second


@dataclass(frozen=True)
class Profile:
    period: float
    lower: float
    upper: float
    sources: tuple  # (前五次中的 1-based 序号, 原周期)

    def speed_at(self, direction, u):
        return mean(c.stroke(direction).speed_at(u) for _, c in self.sources)


def calibrate(cycles):
    if len(cycles) != WARMUP:
        raise ValueError("只能用前五个完整周期标定")
    usable = [(i, c) for i, c in enumerate(cycles, 1)
              if all(s.span >= 2*HYST and len(s.progress) >= 5 for s in (c.first, c.second))]
    if len(usable) < MIN_CLEAN:
        return None

    rejected = set()

    def reject(values, floor):
        center = median(values)
        mad = median(abs(x-center) for x in values)
        radius = 3 * max(1.4826 * mad, floor)
        rejected.update(i for (i, _), x in zip(usable, values) if abs(x-center) > radius)

    periods = [c.period for _, c in usable]
    reject(periods, max(.05, .05 * median(periods)))
    bounds = [c.bounds for _, c in usable]
    span = median(hi-lo for lo, hi in bounds)
    for endpoints in zip(*bounds):
        # 下、上界允许小幅漂移；偏差尺度相对行程而不是绝对角度。
        reject(endpoints, .10 * span)
    for direction in (-1, 1):
        strokes = [c.stroke(direction) for _, c in usable]
        reject([s.span for s in strokes], .05 * span)
        # 总用时、端点相同也可能包含卡顿；再比较两条曲线的中段形状。
        traces = [[s.speed_at(u) for u in (.2, .35, .5, .65, .8)] for s in strokes]
        typical = [median(vs) for vs in zip(*traces)]
        distances = [mean(abs(v-ref) / max(MIN_REFERENCE_RPM, ref)
                          for v, ref in zip(row, typical)) for row in traces]
        reject(distances, .08)

    clean = tuple((i, c) for i, c in usable if i not in rejected)
    if len(clean) < MIN_CLEAN:
        return None
    return Profile(mean(c.period for _, c in clean),
                   mean(c.bounds[0] for _, c in clean),
                   mean(c.bounds[1] for _, c in clean), clean)


def relief_for(slowdown):
    return MAX_RELIEF * min(1., max(0., (slowdown - SLOW_LIMIT) / (1. - SLOW_LIMIT)))


@dataclass(frozen=True)
class Comparison:
    direction: int
    theta: float
    measured_rpm: int
    reference_rpm: float
    slowdown: float


class ProfileAssist:
    def __init__(self):
        self.tracker = TurningPoints()
        self.first = None
        self.offset = None
        self.cycles = []
        self.profile = None
        self.fraction = 0.
        self.frame_relief = None
        self.near_stop_since = None
        self.latest = None
        self.event = "速度标定：等待第一个可确认换向；前 5 个完整收放不减阻"

    def hold(self, reason):
        # 反向、断段和不可比较的帧不能计入连续低速等待时间。
        self.near_stop_since = None
        return reason

    def feed(self, now, raw, rpm):
        """返回本帧未重算减阻的原因，仅供日志。"""
        t = self.tracker
        stroke = t.feed(now, raw, rpm)
        self.latest = self.frame_relief = None
        if t.valid_at != now:
            self.first = None
            self.offset = None
            if 0 < len(self.cycles) < WARMUP:
                self.event = (f"速度标定 {len(self.cycles)}/{WARMUP}："
                              "角度轨迹中断，保留完整样本，等待新换向")
            return self.hold("角度轨迹断段")
        if stroke is not None and len(self.cycles) < WARMUP:
            self.record(stroke)
        p = self.profile
        if p is None:
            return self.hold("尚未标定")
        if t.anchor is None:
            return self.hold("等待确认半程起点")
        if rpm * t.direction < 0 or (t.direction < 0 and t.pos-t.points[t.extreme].theta >= REVERSE_HINT):
            return self.hold("方向变化，等待确认换向")
        # 以本半程已经确认的起点对齐平移，用标定行程估算进度。
        # 到达另一端以前不知道当次实际行程，绝不向曲线外推。
        span = p.upper - p.lower
        theta = (p.lower if t.direction > 0 else p.upper) + t.pos - t.anchor.theta
        u = (theta - p.lower) / span
        if not EDGE < u < 1. - EDGE:
            return self.hold("端点区或超出标定行程")
        reference = p.speed_at(t.direction, u)
        if reference < MIN_REFERENCE_RPM:
            return self.hold("参考速度过低")
        slowdown = 1. - abs(rpm) / reference
        self.latest = Comparison(t.direction, theta, abs(rpm), reference, slowdown)
        # 台架给定为正向转矩：只有角度下降时电机才在阻碍运动。
        # 端点、反向和无可比数据期间保持已有减阻，不在换向处突然重新加力。
        if t.direction > 0:
            return self.hold("回程仅观察")
        if abs(rpm) <= max(1., NEAR_STOP_RATIO * reference):
            if self.near_stop_since is None:
                self.near_stop_since = now
            duration = now - self.near_stop_since
            if duration < TURN_WAIT:
                return f"疑似换向，低速观察 {duration:.2f}/{TURN_WAIT:.2f} s"
        else:
            self.near_stop_since = None
        self.frame_relief = relief_for(slowdown)
        # 整次助力只增加减阻；换向、下一周期和速度恢复都不清峰值。
        self.fraction = max(self.fraction, self.frame_relief)
        return None

    def record(self, stroke):
        if self.first is None:
            self.first = stroke
            return
        if self.offset is None:
            self.offset = 0
            if self.cycles:
                # 未观测到的累计圈数不可恢复。仅对齐同一动作的单圈相位，
                # 不把空档补进周期/速度，也不改变任一源动作的行程。
                center = mean(Cycle(self.first, stroke).bounds)
                previous = median(mean(c.bounds) for c in self.cycles)
                self.offset = round((previous-center)/TURN) * TURN
        cycle = Cycle(self.first, stroke, self.offset)
        self.first = None
        self.cycles.append(cycle)
        i = len(self.cycles)
        lo, hi = cycle.bounds
        self.event = (f"速度标定 {i}/{WARMUP}：T={cycle.period:.2f} s，"
                      f"下界 {lo*360/TURN:.1f}°，上界 {hi*360/TURN:.1f}°")
        if i != WARMUP:
            return
        self.profile = calibrate(self.cycles)
        if self.profile is None:
            self.event += "；干净样本不足 3 次，保持设定阻力，切换模式或调档后重标"
        else:
            p = self.profile
            indices = ",".join(str(i) for i, _ in p.sources)
            self.event += (f"；采用第 {indices} 次，参考 T={p.period:.2f} s，"
                           f"下界 {p.lower*360/TURN:.1f}°，上界 {p.upper*360/TURN:.1f}°")
