"""单电机空载台架：由往复周期评估单侧慢节奏；不依赖科学计算库。"""
from math import isfinite
from statistics import mean, median


class TurningPoints:
    # 单圈 32768 计数。局部极值反向移动约 5.6° 才确认换向，不依赖固定行程端点。
    HYST = 512

    def __init__(self):
        self.raw = self.last = self.peak = None
        self.valid_at = None
        self.pos = self.extreme = self.direction = 0
        self.extreme_at = None

    def feed(self, now, raw, rpm):
        dt = 0 if self.last is None else now - self.last
        delta = 0 if self.raw is None else (raw - self.raw + 16384) % 32768 - 16384
        # 过大的采样间隔可能掩盖整圈（手册上限 330 rpm），不能拼接出周期。
        if (self.last is None or not 0 < dt < 30/330 or abs(delta) == 16384
                or abs(rpm) > 330):
            self.__init__()
            if abs(rpm) <= 330:
                self.raw, self.last, self.extreme_at = raw, now, now
            return None
        self.valid_at = now
        self.raw, self.last, self.pos = raw, now, self.pos + delta
        if not self.direction:
            if abs(self.pos) >= self.HYST:
                self.direction = 1 if self.pos > 0 else -1
                self.extreme, self.extreme_at = self.pos, now
            return None
        advance = self.direction * (self.pos - self.extreme)
        if advance > 0:
            self.extreme, self.extreme_at = self.pos, now
        elif advance <= -self.HYST:
            period = None
            if self.direction > 0:
                if self.peak is not None:
                    period = self.extreme_at - self.peak
                self.peak = self.extreme_at
            self.direction *= -1
            self.extreme, self.extreme_at = self.pos, now
            return period
        return None


class PeriodAssist:
    WARMUP = 5

    def __init__(self):
        self.tracker = TurningPoints()
        self.history = []  # 当次助力模式的全部合格历史节奏，不是滑动窗口
        self.fraction = 0.
        self.filtered = None
        self.latest = None

    def observe(self, period):
        if not isfinite(period) or period <= 0:
            raise ValueError("周期必须是有限正数")
        pace = 1. / period
        self.filtered = period if self.filtered is None else .2*self.filtered + .8*period
        score = 0.
        if len(self.history) >= self.WARMUP:
            center = median(self.history)
            deviation = median(abs(x-center) for x in self.history)
            # 5% 噪声底，防止完全稳定的基线将毫秒级计时误差放大。
            score = (center-pace) / max(1.4826*deviation, .05*center)
            if pace < mean(self.history):
                self.fraction = min(.5, max(0., (score-3.)/6.))
            else:
                self.fraction = 0.
        # 只冻结慢侧离群；快动作不触发助力，也是单侧规则下的有效历史。
        if not self.fraction:
            self.history.append(pace)
        self.latest = (period, self.filtered, score, self.fraction, len(self.history))

    def feed(self, now, raw, rpm):
        period = self.tracker.feed(now, raw, rpm)
        if period is not None:
            self.observe(period)
