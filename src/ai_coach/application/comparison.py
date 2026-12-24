"""Сравнение двух повторений с синхронизацией по фазам и нормализацией времени.

Это сравнение двух движений между собой, а не с эталоном техники.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ai_coach.biomechanics.timeseries import resample
from ai_coach.domain.errors import AnalysisError
from ai_coach.domain.models import RepRecord
from ai_coach.domain.motion import MotionSample

POINTS_PER_HALF = 51


@dataclass(frozen=True, slots=True)
class RepComparison:
    measure: str
    grid: tuple[float, ...]
    """0 — начало, 0.5 — крайняя точка, 1 — конец."""
    first: tuple[float | None, ...]
    second: tuple[float | None, ...]
    amplitude: tuple[float | None, float | None]
    duration: tuple[float, float]
    mean_difference: float | None
    max_difference: float | None


def _segment(
    samples: Sequence[MotionSample], measure: str, start: float, end: float
) -> tuple[list[float], list[float | None]]:
    rows = [s for s in samples if start - 1e-9 <= s.media_time <= end + 1e-9]
    return [s.media_time for s in rows], [s.get(measure) for s in rows]


def normalized_curve(samples: Sequence[MotionSample], rep: RepRecord, measure: str) -> list[float | None]:
    """Кривая повторения: обе половины (до и после крайней точки) растянуты до равной длины."""
    if rep.peak_time is None or not rep.started_at < rep.peak_time < rep.ended_at:
        raise AnalysisError("нет крайней точки", user_message="У повторения не определена крайняя точка.")
    _, a = resample(*_segment(samples, measure, rep.started_at, rep.peak_time), POINTS_PER_HALF)
    _, b = resample(*_segment(samples, measure, rep.peak_time, rep.ended_at), POINTS_PER_HALF)
    return [*a, *b[1:]]


def compare_reps(samples: Sequence[MotionSample], first: RepRecord, second: RepRecord, measure: str) -> RepComparison:
    a = normalized_curve(samples, first, measure)
    b = normalized_curve(samples, second, measure)
    diffs = [abs(x - y) for x, y in zip(a, b, strict=True) if x is not None and y is not None]
    n = len(a)
    return RepComparison(
        measure,
        tuple(i / (n - 1) for i in range(n)),
        tuple(a),
        tuple(b),
        (first.amplitude, second.amplitude),
        (first.duration, second.duration),
        math.fsum(diffs) / len(diffs) if diffs else None,
        max(diffs, default=None),
    )
