"""Правила наблюдаемых отклонений.

Каждое правило возвращает OK, DEVIATION или UNKNOWN. UNKNOWN означает нехватку достоверных
измерений и никогда не показывается пользователю как ошибка техники.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Protocol

from ai_coach.domain.enums import RepStatus, RuleOutcome, Side, Unit
from ai_coach.domain.motion import MotionSample, Repetition
from ai_coach.exercises.definition import Params

MIN_COVERAGE = 0.6
"""Минимальная доля кадров повторения с пригодным измерением, при которой правило выносит решение."""


@dataclass(frozen=True, slots=True)
class RuleResult:
    outcome: RuleOutcome
    observed: float | None = None
    expected_min: float | None = None
    expected_max: float | None = None
    unit: Unit = Unit.DEGREE
    confidence: float = 1.0
    at: float | None = None
    side: Side = Side.NONE


UNKNOWN = RuleResult(RuleOutcome.UNKNOWN)


@dataclass(frozen=True, slots=True)
class RepContext:
    rep: Repetition
    samples: Sequence[MotionSample]
    params: Params
    previous: Repetition | None
    view_ok: bool


class Rule(Protocol):
    """Правило, проверяемое по окончании повторения."""

    @property
    def code(self) -> str: ...

    @property
    def summary(self) -> str: ...

    def evaluate(self, ctx: RepContext) -> RuleResult: ...


def _series(ctx: RepContext, name: str) -> tuple[list[tuple[float, float]], float, float]:
    """Пригодные значения измерения за повторение, доля покрытия и худшая достоверность."""
    out: list[tuple[float, float]] = []
    conf = 1.0
    for s in ctx.samples:
        m = s.values.get(name)
        if m is not None and m.usable and m.value is not None:
            out.append((s.media_time, m.value))
            conf = min(conf, m.confidence)
    coverage = len(out) / len(ctx.samples) if ctx.samples else 0.0
    return out, coverage, conf


@dataclass(frozen=True, slots=True)
class AmplitudeRule:
    """Экстремум повторения не дошёл до рекомендуемого значения ``param`` (движение засчитано)."""

    code: str
    param: str
    summary: str
    unit: Unit = Unit.DEGREE

    def evaluate(self, ctx: RepContext) -> RuleResult:
        rep = ctx.rep
        if rep.status is not RepStatus.COMPLETE or rep.peak_value is None or not ctx.view_ok:
            return UNKNOWN
        target = ctx.params[self.param]
        increasing = rep.rest_value is None or rep.peak_value > rep.rest_value
        ok = rep.peak_value >= target if increasing else rep.peak_value <= target
        return RuleResult(
            RuleOutcome.OK if ok else RuleOutcome.DEVIATION,
            rep.peak_value,
            target if increasing else None,
            None if increasing else target,
            self.unit,
            rep.confidence,
            rep.peak_time,
            rep.side,
        )


@dataclass(frozen=True, slots=True)
class SymmetryRule:
    """Наибольшие значения левой и правой стороны различаются больше допуска."""

    code: str
    measure: str
    param: str
    summary: str
    unit: Unit = Unit.DEGREE

    def evaluate(self, ctx: RepContext) -> RuleResult:
        if ctx.rep.status is RepStatus.INTERRUPTED or not ctx.view_ok:
            return UNKNOWN
        left, cov_l, conf_l = _series(ctx, f"{self.measure}_left")
        right, cov_r, conf_r = _series(ctx, f"{self.measure}_right")
        if min(cov_l, cov_r) < MIN_COVERAGE:
            return UNKNOWN
        peak_l, peak_r = max(v for _, v in left), max(v for _, v in right)
        diff = abs(peak_l - peak_r)
        limit = ctx.params[self.param]
        return RuleResult(
            RuleOutcome.DEVIATION if diff > limit else RuleOutcome.OK,
            diff,
            None,
            limit,
            self.unit,
            min(conf_l, conf_r),
            ctx.rep.peak_time,
            Side.LEFT if peak_l < peak_r else Side.RIGHT,
        )


@dataclass(frozen=True, slots=True)
class TempoRule:
    """Возврат быстрее заданного времени (приведённого к полной амплитуде)."""

    code: str
    param: str
    summary: str
    unit: Unit = Unit.SECOND

    def evaluate(self, ctx: RepContext) -> RuleResult:
        rep = ctx.rep
        if rep.status is not RepStatus.COMPLETE:
            return UNKNOWN
        value = rep.return_s
        if value is None:
            return UNKNOWN
        limit = ctx.params[self.param]
        return RuleResult(
            RuleOutcome.DEVIATION if value < limit else RuleOutcome.OK,
            value,
            limit,
            None,
            self.unit,
            rep.confidence,
            rep.started_at,
            rep.side,
        )


@dataclass(frozen=True, slots=True)
class SustainedRangeRule:
    """Измерение непрерывно выходит за границу не меньше ``sustain_s`` секунд."""

    code: str
    measure: str
    summary: str
    min_param: str | None = None
    max_param: str | None = None
    sustain_s: float = 0.25
    unit: Unit = Unit.DEGREE

    def evaluate(self, ctx: RepContext) -> RuleResult:
        if not ctx.view_ok:
            return UNKNOWN
        series, coverage, conf = _series(ctx, self.measure)
        if coverage < MIN_COVERAGE:
            return UNKNOWN
        lo = ctx.params[self.min_param] if self.min_param else None
        hi = ctx.params[self.max_param] if self.max_param else None

        def excess(v: float) -> float:
            if lo is not None and v < lo:
                return lo - v
            if hi is not None and v > hi:
                return v - hi
            return 0.0

        worst = max(series, key=lambda tv: excess(tv[1]))
        run_start: float | None = None
        sustained = False
        for t, v in series:
            if excess(v) > 0:
                run_start = t if run_start is None else run_start
                sustained = sustained or t - run_start >= self.sustain_s
            else:
                run_start = None
        return RuleResult(
            RuleOutcome.DEVIATION if sustained else RuleOutcome.OK,
            worst[1],
            lo,
            hi,
            self.unit,
            conf,
            worst[0],
        )


@dataclass(frozen=True, slots=True)
class AlternationRule:
    """Два завершённых повторения подряд выполнены одной стороной."""

    code: str
    summary: str
    unit: Unit = Unit.RATIO

    def evaluate(self, ctx: RepContext) -> RuleResult:
        prev, rep = ctx.previous, ctx.rep
        if rep.status is not RepStatus.COMPLETE or prev is None:
            return UNKNOWN
        if Side.NONE in (rep.side, prev.side):
            return UNKNOWN
        same = rep.side is prev.side
        return RuleResult(
            RuleOutcome.DEVIATION if same else RuleOutcome.OK,
            unit=self.unit,
            at=rep.started_at,
            side=rep.side,
        )


@dataclass(frozen=True, slots=True)
class CoordinationRule:
    """Две части движения проходят середину своего диапазона в разное время.

    Середина берётся по фактическому размаху внутри повторения, поэтому правило не зависит от
    абсолютных порогов.
    """

    code: str
    first: str
    second: str
    param: str
    summary: str
    unit: Unit = Unit.SECOND

    @staticmethod
    def _crossing(series: list[tuple[float, float]]) -> float | None:
        values = [v for _, v in series]
        lo, hi = min(values), max(values)
        if hi - lo < 1e-6:
            return None
        mid = (lo + hi) / 2
        for (t0, v0), (t1, v1) in pairwise(series):
            if v0 < mid <= v1:
                return t0 + (t1 - t0) * (mid - v0) / (v1 - v0)
        return None

    def evaluate(self, ctx: RepContext) -> RuleResult:
        if ctx.rep.status is not RepStatus.COMPLETE:
            return UNKNOWN
        a, cov_a, conf_a = _series(ctx, self.first)
        b, cov_b, conf_b = _series(ctx, self.second)
        if min(cov_a, cov_b) < MIN_COVERAGE:
            return UNKNOWN
        ta, tb = self._crossing(a), self._crossing(b)
        if ta is None or tb is None:
            return UNKNOWN
        lag = abs(ta - tb)
        limit = ctx.params[self.param]
        return RuleResult(
            RuleOutcome.DEVIATION if lag > limit else RuleOutcome.OK,
            lag,
            None,
            limit,
            self.unit,
            min(conf_a, conf_b),
            min(ta, tb),
        )
