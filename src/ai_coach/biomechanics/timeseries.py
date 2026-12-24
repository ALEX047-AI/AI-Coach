"""Анализ временных рядов с неравномерным шагом."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise


@dataclass(frozen=True, slots=True)
class Extremum:
    time: float
    value: float
    kind: str  # "min" | "max"


class SlidingWindow:
    """Окно последних ``span`` секунд. Хранит только доступные значения."""

    def __init__(self, span: float) -> None:
        if span <= 0:
            raise ValueError("длина окна должна быть положительной")
        self.span = span
        self._items: deque[tuple[float, float]] = deque()

    def __len__(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        self._items.clear()

    def push(self, t: float, value: float | None) -> None:
        if self._items and t < self._items[-1][0]:
            self._items.clear()  # перемотка назад: прошлые значения больше не относятся к окну
        if value is not None and math.isfinite(value):
            self._items.append((t, value))
        while self._items and t - self._items[0][0] > self.span:
            self._items.popleft()

    @property
    def values(self) -> list[float]:
        return [v for _, v in self._items]

    @property
    def duration(self) -> float:
        return self._items[-1][0] - self._items[0][0] if len(self._items) > 1 else 0.0

    def minimum(self) -> float | None:
        return min(self.values, default=None)

    def maximum(self) -> float | None:
        return max(self.values, default=None)

    def amplitude(self) -> float | None:
        vals = self.values
        return max(vals) - min(vals) if vals else None


def derivative(times: Sequence[float], values: Sequence[float | None], *, max_gap: float = 0.5) -> list[float | None]:
    """Скорость изменения по центральным разностям с реальными интервалами времени.

    Через разрыв длиннее ``max_gap`` и через отсутствующие значения производная не вычисляется.
    """
    if len(times) != len(values):
        raise ValueError("длины рядов различаются")
    n = len(times)
    out: list[float | None] = [None] * n

    def linked(i: int, j: int) -> bool:
        return (
            0 <= i < n
            and 0 <= j < n
            and values[i] is not None
            and values[j] is not None
            and 0 < times[j] - times[i] <= max_gap
        )

    for i in range(n):
        if values[i] is None:
            continue
        lo = i - 1 if linked(i - 1, i) else i
        hi = i + 1 if linked(i, i + 1) else i
        if lo == hi:
            continue
        a, b = values[lo], values[hi]
        if a is not None and b is not None:
            out[i] = (b - a) / (times[hi] - times[lo])
    return out


def find_gaps(times: Sequence[float], max_gap: float) -> list[tuple[float, float]]:
    """Интервалы, в которых между соседними кадрами прошло больше ``max_gap`` секунд."""
    return [(a, b) for a, b in pairwise(times) if b - a > max_gap]


def find_extrema(times: Sequence[float], values: Sequence[float | None], *, prominence: float) -> list[Extremum]:
    """Чередующиеся минимумы и максимумы с размахом не меньше ``prominence`` (алгоритм zigzag).

    Колебания меньше порога (дрожание координат) экстремумов не создают.
    """
    if prominence <= 0:
        raise ValueError("prominence должна быть положительной")
    out: list[Extremum] = []
    lo: tuple[float, float] | None = None
    hi: tuple[float, float] | None = None
    direction = 0
    for t, v in zip(times, values, strict=True):
        if v is None or not math.isfinite(v):
            continue
        if lo is None or hi is None:
            lo = hi = (t, v)
            continue
        if v > hi[1]:
            hi = (t, v)
        if v < lo[1]:
            lo = (t, v)
        if direction >= 0 and hi[1] - v >= prominence:
            out.append(Extremum(hi[0], hi[1], "max"))
            direction, lo = -1, (t, v)
            hi = (t, v)
        elif direction <= 0 and v - lo[1] >= prominence:
            out.append(Extremum(lo[0], lo[1], "min"))
            direction, hi = 1, (t, v)
            lo = (t, v)
    return out


def resample(
    times: Sequence[float], values: Sequence[float | None], n: int
) -> tuple[list[float], list[float | None]]:
    """Нормализация времени: ряд приводится к ``n`` точкам на отрезке 0..1 линейной интерполяцией.

    Если ближайшие соседи узла отсутствуют, узел остаётся None.
    """
    if n < 2:
        raise ValueError("нужно не менее двух узлов")
    grid = [i / (n - 1) for i in range(n)]
    if len(times) < 2 or times[-1] <= times[0]:
        return grid, [None] * n
    t0, span = times[0], times[-1] - times[0]
    out: list[float | None] = []
    j = 0
    for g in grid:
        t = t0 + g * span
        while j < len(times) - 2 and times[j + 1] < t:
            j += 1
        a, b = values[j], values[j + 1]
        if a is None or b is None:
            out.append(None)
            continue
        dt = times[j + 1] - times[j]
        w = 0.0 if dt <= 0 else min(1.0, max(0.0, (t - times[j]) / dt))
        out.append(a + (b - a) * w)
    return grid, out
