"""Auto Detect: эвристический классификатор упражнения.

Это не обученная нейросеть. Для каждого упражнения заданы объяснимые признаки: размах измерений и
положение корпуса за окно наблюдения. Каждый признак даёт степень соответствия 0..1, оценка
кандидата — их среднее геометрическое. Решение всегда подтверждает пользователь.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from dataclasses import dataclass

from ai_coach.biomechanics.timeseries import SlidingWindow
from ai_coach.domain.motion import MotionSample

WINDOW_S = 6.0
MIN_OBSERVATION_S = 3.0
MIN_CONFIDENCE = 0.55
MIN_MARGIN = 0.10

_FEATURES = (
    "knee_min",
    "hip",
    "elbow",
    "elbow_left",
    "elbow_right",
    "upper_arm_mean",
    "arm_mean",
    "torso_inclination",
    "stance",
    "knee_lift_left",
    "knee_lift_right",
    "foot_pitch",
    "body_line",
    "view_ratio",
    "knee_left",
    "knee_right",
    "knee_max",
)


@dataclass(frozen=True, slots=True)
class Candidate:
    exercise_id: str
    confidence: float


@dataclass(frozen=True, slots=True)
class DetectionResult:
    """``best is None`` — состояние UNKNOWN: нужно выбрать упражнение вручную."""

    best: str | None
    candidates: tuple[Candidate, ...]
    observed_s: float
    reason: str


@dataclass(frozen=True, slots=True)
class _Stats:
    amplitude: Mapping[str, float]
    median: Mapping[str, float]
    low: Mapping[str, float]
    high: Mapping[str, float]


def _above(x: float | None, lo: float, hi: float) -> float:
    """Плавное «больше»: 0 при x ≤ lo, 1 при x ≥ hi. Нет измерения — признак не подтверждён."""
    if x is None:
        return 0.0
    return min(1.0, max(0.0, (x - lo) / (hi - lo)))


def _below(x: float | None, lo: float, hi: float) -> float:
    return 0.0 if x is None else 1.0 - _above(x, lo, hi)


def _small(x: float | None, lo: float, hi: float) -> float:
    """Признак «почти не меняется». При отсутствии измерения остаётся нейтральным."""
    return 0.7 if x is None else 1.0 - _above(x, lo, hi)


def _scores(s: _Stats) -> dict[str, tuple[float, ...]]:
    a, m = s.amplitude.get, s.median.get
    tilt = m("torso_inclination")
    upright, lying = _below(tilt, 40, 62), _above(tilt, 42, 62)
    lifts = [x for x in (a("knee_lift_left"), a("knee_lift_right")) if x is not None]
    lift = max(lifts, default=None)
    both_lift = min(lifts) if len(lifts) == 2 else None
    elbow_amp = max((x for x in (a("elbow_left"), a("elbow_right"), a("elbow")) if x is not None), default=None)
    knees = [x for x in (s.low.get("knee_left"), s.low.get("knee_right")) if x is not None]
    knee_split = abs(knees[0] - knees[1]) if len(knees) == 2 else None
    stance_side = s.high.get("stance")
    line = s.low.get("body_line")
    return {
        "squat": (
            upright,
            _above(a("knee_min"), 30, 55),
            _above(a("hip"), 25, 50),
            _small(a("arm_mean"), 60, 110),
            _small(knee_split, 25, 60),
            _small(stance_side, 0.55, 0.9),
        ),
        "lunge": (
            upright,
            _above(a("knee_min"), 30, 55),
            _above(a("knee_max"), 22, 45),  # в выпаде сгибаются обе ноги
            _above(stance_side, 0.55, 0.9),
            _small(a("arm_mean"), 60, 110),
            _small(a("torso_inclination"), 25, 45),
        ),
        "push_up": (lying, _above(elbow_amp, 25, 50), _above(line, 130, 155), _small(a("hip"), 25, 50)),
        "plank": (lying, _small(elbow_amp, 10, 25), _above(line, 140, 160), _small(a("hip"), 10, 25)),
        "glute_bridge": (
            lying,
            _above(a("hip"), 15, 30),
            _small(elbow_amp, 20, 45),
            _below(m("knee_min"), 110, 140),
        ),
        "lateral_raise": (
            upright,
            _above(a("upper_arm_mean"), 30, 50),
            _below(s.high.get("arm_mean"), 110, 135),
            _small(a("stance"), 0.2, 0.45),
            _small(a("knee_min"), 15, 35),
            _small(elbow_amp, 30, 60),
        ),
        "overhead_raise": (
            upright,
            _above(s.high.get("arm_mean"), 115, 140),
            _above(a("arm_mean"), 60, 90),
            _small(a("stance"), 0.2, 0.45),
            _small(a("knee_min"), 15, 35),
        ),
        "jumping_jack": (
            upright,
            _above(a("arm_mean"), 60, 90),
            _above(a("stance"), 0.25, 0.5),
            _small(a("knee_min"), 35, 60),
        ),
        "biceps_curl": (
            upright,
            _above(elbow_amp, 40, 65),
            _small(a("upper_arm_mean"), 25, 45),
            _small(a("knee_min"), 15, 35),
            _small(a("torso_inclination"), 12, 28),
        ),
        "torso_bend": (
            _above(a("torso_inclination"), 25, 42),
            _small(a("knee_min"), 20, 45),
            _above(a("hip"), 20, 40),
            _below(s.low.get("torso_inclination"), 25, 45),
        ),
        "knee_raise": (
            upright,
            _above(lift, 0.25, 0.42),
            _above(both_lift, 0.15, 0.3),
            _small(a("knee_max"), 15, 40),  # опорная нога остаётся прямой
            _small(a("torso_inclination"), 12, 28),
            _small(a("arm_mean"), 60, 110),
        ),
        "calf_raise": (
            upright,
            _above(a("foot_pitch"), 8, 14),
            _small(a("knee_min"), 12, 28),
            _small(elbow_amp, 20, 40),
            _small(a("torso_inclination"), 8, 18),
            _small(lift, 0.12, 0.25),
        ),
    }


class ExerciseClassifier:
    """Накапливает измерения и предлагает кандидатов."""

    def __init__(self) -> None:
        self._windows = {name: SlidingWindow(WINDOW_S) for name in _FEATURES}
        self._start: float | None = None
        self._last = 0.0

    def reset(self) -> None:
        for w in self._windows.values():
            w.clear()
        self._start = None

    def push(self, sample: MotionSample) -> None:
        t = sample.media_time
        if self._start is None or t < self._last:
            self.reset()
            self._start = t
        self._last = t
        for name, window in self._windows.items():
            window.push(t, sample.get(name))

    @staticmethod
    def _robust(values: list[float]) -> tuple[float, float]:
        """5-й и 95-й процентили: одиночные выбросы не увеличивают размах."""
        ordered = sorted(values)
        n = len(ordered) - 1
        return ordered[round(0.05 * n)], ordered[round(0.95 * n)]

    def result(self) -> DetectionResult:
        observed = 0.0 if self._start is None else min(WINDOW_S, self._last - self._start)
        if observed < MIN_OBSERVATION_S:
            return DetectionResult(None, (), observed, "Нужно не менее трёх секунд движения.")
        amp: dict[str, float] = {}
        med: dict[str, float] = {}
        low: dict[str, float] = {}
        high: dict[str, float] = {}
        for name, window in self._windows.items():
            if len(window) < 15 or window.duration < MIN_OBSERVATION_S * 0.6:
                continue
            values = window.values
            low[name], high[name] = self._robust(values)
            amp[name] = high[name] - low[name]
            med[name] = statistics.median(values)
        if "torso_inclination" not in med:
            return DetectionResult(None, (), observed, "Корпус виден недостаточно хорошо.")
        ranked = sorted(
            (
                Candidate(ex, math.exp(sum(math.log(max(p, 1e-3)) for p in parts) / len(parts)))
                for ex, parts in _scores(_Stats(amp, med, low, high)).items()
            ),
            key=lambda c: -c.confidence,
        )
        top = tuple(c for c in ranked[:3] if c.confidence >= 0.2)
        if not top or top[0].confidence < MIN_CONFIDENCE:
            return DetectionResult(None, top, observed, "Уверенность недостаточна, выберите упражнение вручную.")
        if len(top) > 1 and top[0].confidence - top[1].confidence < MIN_MARGIN:
            return DetectionResult(None, top, observed, "Несколько упражнений подходят почти одинаково.")
        return DetectionResult(top[0].exercise_id, top, observed, "Подтвердите предложенное упражнение.")
