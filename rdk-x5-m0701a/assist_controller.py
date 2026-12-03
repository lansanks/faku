"""Assist (spotter) controller for the M0701A rope trainer.

Pure logic: no serial port, no motor. Feed it one summary per repetition and it
returns the torque to command. Kept separate from the bench program so the
policy can be replayed offline against logged sets.
"""
from dataclasses import dataclass, field


def clamp(value, low, high):
    return max(low, min(high, value))


@dataclass(frozen=True)
class RepStats:
    """One repetition, concentric phase only. Velocity in rpm (rope pay-out)."""
    duration: float
    mean_velocity: float
    stall_fraction: float = 0.0
    longest_stall: float = 0.0


@dataclass(frozen=True)
class Config:
    baseline_reps: int = 3          # constant-torque calibration reps
    onset: float = 0.35             # fatigue score where assistance starts (~10% velocity loss)
    max_assist: float = 0.30        # never remove more than 30% of the set torque
    rise_per_rep: float = 0.05      # assist ramp limit per repetition
    fall_per_rep: float = 0.03      # recovery ramp limit per repetition
    recovery_score: float = 0.20    # below this score for recovery_reps, assistance decays
    recovery_reps: int = 2
    velocity_loss_scale: float = 0.30
    duration_scale: float = 0.50
    stall_scale: float = 0.25
    stop_score: float = 0.85        # suggest ending the set
    critical_stall: float = 1.2     # seconds of near-zero velocity inside a rep
    critical_velocity: float = 0.15  # fraction of baseline velocity


@dataclass
class Decision:
    torque_nm: float
    fatigue: float
    assist: float
    stop_recommended: bool
    reason: str


class AssistController:
    def __init__(self, base_nm, config=Config()):
        if not 0 < base_nm:
            raise ValueError('base torque must be positive')
        self.base_nm = float(base_nm)
        self.cfg = config
        self.baseline = None
        self.calibration = []
        self.fatigue = 0.0
        self.assist = 0.0
        self.reps = 0
        self._low_score_streak = 0
        self.stop_recommended = False
        self.reason = '标定中'

    def observe_rep(self, rep):
        """Update the policy with one completed concentric phase."""
        if rep.duration <= 0 or rep.mean_velocity <= 0:
            raise ValueError('rep must have positive duration and velocity')
        self.reps += 1
        if self.baseline is None:
            self.calibration.append(rep)
            if len(self.calibration) < self.cfg.baseline_reps:
                self.reason = f'标定 {len(self.calibration)}/{self.cfg.baseline_reps}'
                return self._decision()
            self.baseline = self._median_baseline(self.calibration)
            self.reason = '恒定阻力'
            return self._decision()
        self.fatigue = self._score(rep)
        self._update_assist()
        self._check_stop(rep)
        return self._decision()

    def torque_nm(self, phase='concentric'):
        """Torque to command now. Assistance only acts while pulling."""
        if phase != 'concentric':
            return self.base_nm
        return self.base_nm * (1.0 - self.assist)

    def safety_zero(self, reason):
        self.assist = 1.0
        self.stop_recommended = True
        self.reason = f'安全停止：{reason}'
        return 0.0

    def _median_baseline(self, reps):
        velocities = sorted(r.mean_velocity for r in reps)
        durations = sorted(r.duration for r in reps)
        mid = len(reps) // 2
        return RepStats(duration=durations[mid], mean_velocity=velocities[mid])

    def _score(self, rep):
        cfg = self.cfg
        velocity_loss = max(0.0, 1.0 - rep.mean_velocity / self.baseline.mean_velocity)
        duration_gain = max(0.0, rep.duration / self.baseline.duration - 1.0)
        return clamp(0.55 * min(velocity_loss / cfg.velocity_loss_scale, 1.0)
                     + 0.25 * min(duration_gain / cfg.duration_scale, 1.0)
                     + 0.20 * min(rep.stall_fraction / cfg.stall_scale, 1.0), 0.0, 1.0)

    def _update_assist(self):
        cfg = self.cfg
        if self.fatigue <= cfg.onset:
            target = 0.0
        else:
            target = cfg.max_assist * (self.fatigue - cfg.onset) / (1.0 - cfg.onset)
        if self.fatigue < cfg.recovery_score:
            self._low_score_streak += 1
            if self._low_score_streak >= cfg.recovery_reps:
                target = 0.0
        else:
            self._low_score_streak = 0
        limit = cfg.rise_per_rep if target > self.assist else cfg.fall_per_rep
        self.assist = clamp(clamp(target, self.assist - limit, self.assist + limit), 0.0, cfg.max_assist)
        self.reason = '助力介入' if self.assist > 0 else '恒定阻力'

    def _check_stop(self, rep):
        cfg = self.cfg
        self.stop_recommended = (self.fatigue >= cfg.stop_score
                                 or rep.longest_stall >= cfg.critical_stall
                                 or rep.mean_velocity <= cfg.critical_velocity * self.baseline.mean_velocity)
        if self.stop_recommended:
            self.reason = '建议结束本组'

    def _decision(self):
        return Decision(torque_nm=self.torque_nm(), fatigue=round(self.fatigue, 3),
                        assist=round(self.assist, 3), stop_recommended=self.stop_recommended,
                        reason=self.reason)
