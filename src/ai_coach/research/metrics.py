"""Исследовательские метрики.

Precision, recall и F1 считаются только при наличии эталонных интервалов. Правило сопоставления:
пары «предсказание — эталон» перебираются по убыванию IoU, каждая сторона используется один раз, пара
засчитывается при IoU не ниже порога.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from ai_coach.domain.models import GroundTruthAnnotation, MeasurementAggregate, StatSummary
from ai_coach.domain.motion import MotionSample

Interval = tuple[float, float]


@dataclass(frozen=True, slots=True)
class MatchResult:
    pairs: tuple[tuple[int, int, float], ...]
    """(индекс предсказания, индекс эталона, IoU)."""
    false_positives: tuple[int, ...]
    false_negatives: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DetectionMetrics:
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float | None
    recall: float | None
    f1: float | None
    miss_rate: float | None
    false_rate: float | None
    start_error_s: float | None
    end_error_s: float | None
    iou_threshold: float


def iou(a: Interval, b: Interval) -> float:
    inter = min(a[1], b[1]) - max(a[0], b[0])
    union = max(a[1], b[1]) - min(a[0], b[0])
    return max(0.0, inter) / union if union > 0 else 0.0


def match_intervals(predicted: Sequence[Interval], truth: Sequence[Interval], threshold: float) -> MatchResult:
    scored = sorted(
        ((iou(p, t), i, j) for i, p in enumerate(predicted) for j, t in enumerate(truth)),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    used_p: set[int] = set()
    used_t: set[int] = set()
    pairs = []
    for score, i, j in scored:
        if score < threshold or score <= 0:
            break
        if i in used_p or j in used_t:
            continue
        used_p.add(i)
        used_t.add(j)
        pairs.append((i, j, score))
    return MatchResult(
        tuple(sorted(pairs)),
        tuple(i for i in range(len(predicted)) if i not in used_p),
        tuple(j for j in range(len(truth)) if j not in used_t),
    )


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def detection_metrics(predicted: Sequence[Interval], truth: Sequence[Interval], threshold: float) -> DetectionMetrics:
    m = match_intervals(predicted, truth, threshold)
    tp, fp, fn = len(m.pairs), len(m.false_positives), len(m.false_negatives)
    starts = [predicted[i][0] - truth[j][0] for i, j, _ in m.pairs]
    ends = [predicted[i][1] - truth[j][1] for i, j, _ in m.pairs]
    return DetectionMetrics(
        tp,
        fp,
        fn,
        _ratio(tp, tp + fp),
        _ratio(tp, tp + fn),
        _ratio(2 * tp, 2 * tp + fp + fn),
        _ratio(fn, tp + fn),
        _ratio(fp, tp + fp),
        mean_absolute_error(starts),
        mean_absolute_error(ends),
        threshold,
    )


def evaluate_counting(
    predicted_count: int, predicted: Sequence[Interval], truth: GroundTruthAnnotation | None, threshold: float
) -> dict[str, Any]:
    """Метрики подсчёта. Без эталона возвращается объяснение, а не нули."""
    if truth is None:
        return {"available": False, "reason": "Нет эталонной разметки: метрики качества не рассчитаны."}
    out: dict[str, Any] = {"available": True, "annotator": truth.annotator}
    intervals = [(i.start, i.end) for i in truth.intervals if i.kind == "repetition"]
    count = truth.repetition_count if truth.repetition_count is not None else (len(intervals) or None)
    if count is not None:
        out["reference_count"] = count
        out["absolute_count_error"] = abs(predicted_count - count)
    if intervals:
        out["intervals"] = asdict(detection_metrics(predicted, intervals, threshold))
    else:
        out["intervals_reason"] = "В разметке нет границ повторений: precision, recall и F1 не рассчитаны."
    return out


def evaluate_events(
    predicted: Sequence[tuple[str, float]], truth: GroundTruthAnnotation, tolerance_s: float = 0.0
) -> dict[str, Any]:
    """Сопоставление точечных событий с размеченными интервалами того же кода."""
    marked = [i for i in truth.intervals if i.kind == "event"]
    if not marked:
        return {"available": False, "reason": "В разметке нет событий."}
    used: set[int] = set()
    tp = 0
    for code, t in predicted:
        for j, item in enumerate(marked):
            if j not in used and item.label == code and item.start - tolerance_s <= t <= item.end + tolerance_s:
                used.add(j)
                tp += 1
                break
    fp, fn = len(predicted) - tp, len(marked) - tp
    return {
        "available": True,
        "precision": _ratio(tp, tp + fp),
        "recall": _ratio(tp, tp + fn),
        "f1": _ratio(2 * tp, 2 * tp + fp + fn),
        "miss_rate": _ratio(fn, tp + fn),
        "false_rate": _ratio(fp, tp + fp),
    }


def evaluate_measurements(
    aggregates: Sequence[MeasurementAggregate], truth: GroundTruthAnnotation
) -> dict[str, dict[str, Any]]:
    """Сравнение с эталонными измерениями. Ключ эталона: ``измерение.minimum|maximum|mean``."""
    found = {
        f"{a.name}.{part}": (getattr(a, part), a.unit) for a in aggregates for part in ("minimum", "maximum", "mean")
    }
    out: dict[str, dict[str, Any]] = {}
    for key, reference in truth.reference_measurements.items():
        value, unit = found.get(key, (None, ""))
        out[key] = {
            "reference": reference,
            "measured": value,
            "unit": unit,
            "absolute_error": None if value is None else abs(value - reference),
        }
    return out


def mean_absolute_error(errors: Sequence[float]) -> float | None:
    return statistics.fmean(abs(e) for e in errors) if errors else None


def summarize(values: Sequence[float], unit: str) -> StatSummary:
    """Медиана, среднее, p95, минимум и максимум. p95 — ближайший ранг."""
    if not values:
        raise ValueError("нет значений для статистики")
    ordered = sorted(values)
    return StatSummary(
        n=len(ordered),
        mean=statistics.fmean(ordered),
        median=statistics.median(ordered),
        p95=ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)],
        minimum=ordered[0],
        maximum=ordered[-1],
        unit=unit,
    )


def series(samples: Sequence[MotionSample], name: str) -> tuple[list[float], list[float | None]]:
    return [s.media_time for s in samples], [s.get(name) for s in samples]


def roughness(times: Sequence[float], values: Sequence[float | None]) -> float | None:
    """Дрожание: СКО второй разности ряда. Плавное движение даёт значение, близкое к нулю."""
    acc = [
        c - 2 * b + a
        for a, b, c in zip(values, values[1:], values[2:], strict=False)
        if a is not None and b is not None and c is not None
    ]
    return math.sqrt(statistics.fmean(x * x for x in acc)) if acc else None


def _at(times: Sequence[float], values: Sequence[float | None], grid: Sequence[float]) -> list[float | None]:
    out: list[float | None] = []
    j = 0
    for t in grid:
        while j < len(times) - 2 and times[j + 1] < t:
            j += 1
        a, b = values[j], values[j + 1]
        if a is None or b is None or not times[j] <= t <= times[j + 1]:
            out.append(None)
            continue
        dt = times[j + 1] - times[j]
        out.append(a + (b - a) * ((t - times[j]) / dt if dt > 0 else 0.0))
    return out


def estimate_lag(
    times: Sequence[float],
    filtered: Sequence[float | None],
    reference: Sequence[float | None],
    *,
    max_lag: float = 0.4,
    step: float = 0.005,
) -> float | None:
    """Запаздывание относительно опорного ряда: сдвиг с наименьшей средней квадратичной ошибкой."""
    if len(times) < 10:
        return None
    grid = [times[0] + i * 0.02 for i in range(int((times[-1] - times[0]) / 0.02))]
    target = _at(times, filtered, grid)
    if not any(v is not None for v in target):
        return None
    best: tuple[float, float] | None = None
    for k in range(int(max_lag / step) + 1):
        lag = k * step
        ref = _at(times, reference, [t - lag for t in grid])
        err = [(a - b) ** 2 for a, b in zip(target, ref, strict=True) if a is not None and b is not None]
        if len(err) < 10:
            continue
        mse = statistics.fmean(err)
        if best is None or mse < best[0] - 1e-12:
            best = (mse, lag)
    return best[1] if best else None
