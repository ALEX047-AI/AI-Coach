"""Сменные фильтры координат. Все учитывают реальное время между кадрами."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Protocol

from ai_coach.domain.enums import FilterKind
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.landmarks import LM
from ai_coach.domain.motion import Landmark, PoseFrame


class ScalarFilter(Protocol):
    def __call__(self, t: float, value: float) -> float: ...

    def reset(self) -> None: ...


class NoFilter:
    def __call__(self, t: float, value: float) -> float:
        return value

    def reset(self) -> None:
        return None


class MovingAverageFilter:
    """Среднее за последние ``window`` секунд (а не за N кадров: частота кадров непостоянна)."""

    def __init__(self, window: float = 0.15) -> None:
        self.window = window
        self._buf: deque[tuple[float, float]] = deque()

    def __call__(self, t: float, value: float) -> float:
        self._buf.append((t, value))
        while t - self._buf[0][0] > self.window:
            self._buf.popleft()
        return sum(v for _, v in self._buf) / len(self._buf)

    def reset(self) -> None:
        self._buf.clear()


class ExponentialFilter:
    """Экспоненциальное сглаживание с постоянной времени ``tau``: alpha = 1 − exp(−dt/tau)."""

    def __init__(self, tau: float = 0.08) -> None:
        self.tau = tau
        self._t: float | None = None
        self._y = 0.0

    def __call__(self, t: float, value: float) -> float:
        if self._t is None:
            self._t, self._y = t, value
            return value
        dt = t - self._t
        if dt > 0:
            self._y += (1.0 - math.exp(-dt / self.tau)) * (value - self._y)
            self._t = t
        return self._y

    def reset(self) -> None:
        self._t = None


class OneEuroFilter:
    """One Euro Filter (Casiez, Roussel, Vogel, CHI 2012).

    Частота среза растёт со скоростью: в покое сильнее гасится дрожание, в движении меньше задержка.
    """

    def __init__(self, min_cutoff: float = 1.5, beta: float = 6.0, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._t: float | None = None
        self._x = 0.0
        self._dx = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        r = 2.0 * math.pi * cutoff * dt
        return r / (r + 1.0)

    def __call__(self, t: float, value: float) -> float:
        if self._t is None:
            self._t, self._x, self._dx = t, value, 0.0
            return value
        dt = t - self._t
        if dt <= 0:
            return self._x
        a_d = self._alpha(self.d_cutoff, dt)
        self._dx += a_d * ((value - self._x) / dt - self._dx)
        a = self._alpha(self.min_cutoff + self.beta * abs(self._dx), dt)
        self._x += a * (value - self._x)
        self._t = t
        return self._x

    def reset(self) -> None:
        self._t = None


# Имя параметра → (значение по умолчанию, минимум, максимум).
FILTER_PARAMETERS: dict[FilterKind, dict[str, tuple[float, float, float]]] = {
    FilterKind.NONE: {},
    FilterKind.MOVING_AVERAGE: {"window": (0.15, 0.02, 1.0)},
    FilterKind.EXPONENTIAL: {"tau": (0.08, 0.005, 1.0)},
    FilterKind.ONE_EURO: {
        "min_cutoff": (1.5, 0.05, 20.0),
        "beta": (6.0, 0.0, 100.0),
        "d_cutoff": (1.0, 0.05, 20.0),
    },
}

_FACTORIES: dict[FilterKind, Callable[..., ScalarFilter]] = {
    FilterKind.NONE: NoFilter,
    FilterKind.MOVING_AVERAGE: MovingAverageFilter,
    FilterKind.EXPONENTIAL: ExponentialFilter,
    FilterKind.ONE_EURO: OneEuroFilter,
}


def resolve_filter_params(kind: FilterKind, params: Mapping[str, float] | None) -> dict[str, float]:
    """Проверяет параметры фильтра и дополняет их значениями по умолчанию."""
    spec = FILTER_PARAMETERS[kind]
    out = {name: default for name, (default, _, _) in spec.items()}
    for name, value in (params or {}).items():
        if name not in spec:
            raise ConfigurationError(f"неизвестный параметр фильтра {kind}: {name}")
        _, lo, hi = spec[name]
        if not (math.isfinite(value) and lo <= value <= hi):
            raise ConfigurationError(f"параметр фильтра {name}={value} вне диапазона {lo}..{hi}")
        out[name] = float(value)
    return out


def make_filter(kind: FilterKind, params: Mapping[str, float] | None = None) -> ScalarFilter:
    return _FACTORIES[kind](**resolve_filter_params(kind, params))


class PoseFilter:
    """Фильтрация всех точек позы.

    Точка с низкой видимостью не обновляет фильтр: иначе выброс координаты испортил бы
    последующие достоверные значения. После разрыва состояние сбрасывается.
    """

    def __init__(
        self,
        kind: FilterKind = FilterKind.ONE_EURO,
        params: Mapping[str, float] | None = None,
        *,
        min_confidence: float = 0.3,
        max_gap: float = 0.5,
    ) -> None:
        self.kind = kind
        self.params = resolve_filter_params(kind, params)
        self.min_confidence = min_confidence
        self.max_gap = max_gap
        self._filters: dict[LM, tuple[ScalarFilter, ScalarFilter]] = {}
        self._last_seen: dict[LM, float] = {}

    def reset(self) -> None:
        self._filters.clear()
        self._last_seen.clear()

    def apply(self, frame: PoseFrame) -> PoseFrame:
        if self.kind is FilterKind.NONE or not frame.has_person:
            return frame
        t = frame.media_time
        out: dict[LM, Landmark] = {}
        for point, lm in frame.landmarks.items():
            if not (math.isfinite(lm.x) and math.isfinite(lm.y)) or lm.confidence < self.min_confidence:
                out[point] = lm
                continue
            last = self._last_seen.get(point)
            if last is None or t < last or t - last > self.max_gap:
                self._filters[point] = (
                    make_filter(self.kind, self.params),
                    make_filter(self.kind, self.params),
                )
            fx, fy = self._filters[point]
            out[point] = replace(lm, x=fx(t, lm.x), y=fy(t, lm.y))
            self._last_seen[point] = t
        return replace(frame, landmarks=out)
