"""Exercise Engine: измерения → фазы, повторения и события."""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Mapping
from dataclasses import dataclass, field

from ai_coach.domain.enums import ExerciseKind, FeedbackCategory, PhaseName, RepStatus, RuleOutcome, Side
from ai_coach.domain.motion import ExercisePhase, MotionSample, Repetition, TechniqueEvent
from ai_coach.exercises.definition import ExerciseDefinition, ResolvedConfig
from ai_coach.exercises.fsm import FsmOutput, Signal
from ai_coach.exercises.rules import RepContext

BUFFER_SECONDS = 60.0
"""Сколько последних измерений хранится для правил повторений. Удержания проверяются по частям."""


@dataclass(slots=True)
class EngineUpdate:
    phases: dict[str, PhaseName]
    progress: float | None
    transitions: list[ExercisePhase] = field(default_factory=list)
    new_reps: list[Repetition] = field(default_factory=list)
    updated_reps: list[Repetition] = field(default_factory=list)
    events: list[TechniqueEvent] = field(default_factory=list)


class ExerciseEngine:
    """Анализ одного упражнения. Не зависит от детектора, интерфейса и хранилища."""

    HOLD_CHECK_S = 2.0

    def __init__(self, definition: ExerciseDefinition, config: ResolvedConfig | None = None) -> None:
        self.definition = definition
        self.config = config or definition.resolve()
        self._machines = {c.name: definition.machine(self.config.values, c.name) for c in definition.channels}
        self.reps: list[Repetition] = []
        self.events: list[TechniqueEvent] = []
        self.transitions: list[ExercisePhase] = []
        self.rule_outcomes: Counter[tuple[str, str]] = Counter()
        self._buffer: deque[tuple[MotionSample, bool]] = deque()
        self._last_t = 0.0
        self._hold_check: float | None = None

    @property
    def completed(self) -> int:
        return sum(r.status is RepStatus.COMPLETE for r in self.reps)

    @property
    def incomplete(self) -> int:
        return sum(r.status is RepStatus.INCOMPLETE for r in self.reps)

    @property
    def phases(self) -> dict[str, PhaseName]:
        return {name: m.phase for name, m in self._machines.items()}

    @property
    def hold_seconds(self) -> float:
        """Суммарное удержание, включая текущее."""
        total = sum(r.duration for r in self.reps)
        for m in self._machines.values():
            started = m.rep_started_at
            if m.phase is PhaseName.HOLD and started is not None:
                total += max(0.0, self._last_t - started)
        return total

    def update(self, sample: MotionSample, *, view_ok: bool = True) -> EngineUpdate:
        t = sample.media_time
        if self._buffer and t < self._buffer[-1][0].media_time:
            self._buffer.clear()
        self._buffer.append((sample, view_ok))
        while t - self._buffer[0][0].media_time > BUFFER_SECONDS:
            self._buffer.popleft()
        self._last_t = t

        progress: float | None = None
        update = EngineUpdate({}, None)
        for channel in self.definition.channels:
            signal: Signal | None = channel.signal(sample, self.config.values)
            machine = self._machines[channel.name]
            self._collect(machine.update(t, signal), channel.side, update)
            p = machine.progress(signal)
            if p is not None:
                progress = p if progress is None else max(progress, p)
        self._check_hold(t, update)
        update.phases = self.phases
        update.progress = progress
        return update

    def finish(self) -> EngineUpdate:
        update = EngineUpdate({}, None)
        for channel in self.definition.channels:
            self._collect(self._machines[channel.name].finish(self._last_t), channel.side, update)
        update.phases = self.phases
        return update

    def _collect(self, out: FsmOutput, side: Side, update: EngineUpdate) -> None:
        self.transitions.extend(out.transitions)
        update.transitions.extend(out.transitions)
        for rep in out.reps:
            if side is not Side.NONE:
                rep.side = side
            merged = self._merge(rep)
            if merged is not None:
                update.updated_reps.append(merged)
                continue
            samples, view_ok = self._samples(rep.started_at, rep.ended_at)
            if self.definition.side_filter is not None:
                rep.side = self._vote_side(samples)
            previous = next((r for r in reversed(self.reps) if r.status is not RepStatus.INCOMPLETE), None)
            if previous is not None and previous.status is RepStatus.INTERRUPTED:
                previous = None  # после потери наблюдения порядок сторон неизвестен
            rep.index = len(self.reps) + 1
            self.reps.append(rep)
            update.new_reps.append(rep)
            events = self._evaluate(RepContext(rep, samples, self.config.values, previous, view_ok))
            self.events.extend(events)
            update.events.extend(events)

    def _merge(self, rep: Repetition) -> Repetition | None:
        """Одновременное движение двух рук — одно повторение с пометкой «обе»."""
        if not self.definition.merge_sides:
            return None
        for other in reversed(self.reps[-3:]):
            if other.side is rep.side or other.side is Side.BOTH or other.status is not rep.status:
                continue
            overlap = min(rep.ended_at, other.ended_at) - max(rep.started_at, other.started_at)
            if overlap >= 0.5 * min(rep.duration, other.duration):
                other.extra[f"peak_{other.side.value}"] = other.peak_value or 0.0
                other.extra[f"peak_{rep.side.value}"] = rep.peak_value or 0.0
                other.side = Side.BOTH
                other.started_at = min(other.started_at, rep.started_at)
                other.ended_at = max(other.ended_at, rep.ended_at)
                return other
        return None

    def _samples(self, start: float, end: float) -> tuple[list[MotionSample], bool]:
        rows = [(s, ok) for s, ok in self._buffer if start - 1e-9 <= s.media_time <= end + 1e-9]
        good = sum(ok for _, ok in rows)
        return [s for s, _ in rows], bool(rows) and good >= 0.5 * len(rows)

    def _vote_side(self, samples: list[MotionSample]) -> Side:
        assert self.definition.side_filter is not None  # noqa: S101 — инвариант вызывающего кода
        votes = Counter(self.definition.side_filter(s, self.config.values) for s in samples)
        votes.pop(Side.NONE, None)
        if not votes:
            return Side.NONE
        side, n = votes.most_common(1)[0]
        return side if n >= 0.6 * sum(votes.values()) else Side.NONE

    def _evaluate(self, ctx: RepContext) -> list[TechniqueEvent]:
        rep = ctx.rep
        events: list[TechniqueEvent] = []
        if rep.status is RepStatus.INTERRUPTED:
            events.append(
                TechniqueEvent(
                    "REP_INTERRUPTED",
                    FeedbackCategory.OBSERVATION,
                    rep.ended_at,
                    self.definition.id,
                    rep_index=rep.index,
                    side=rep.side,
                )
            )
        elif rep.status is RepStatus.INCOMPLETE:
            code = "REP_NO_RETURN" if rep.extra.get("no_full_return") else "REP_INCOMPLETE"
            if self.definition.kind is ExerciseKind.HOLD:
                code = "HOLD_SHORT"
            limit = self.config.values.get("count")
            increasing = limit is not None and limit > self.config.values.get("rest", limit)
            events.append(
                TechniqueEvent(
                    code,
                    FeedbackCategory.DEVIATION,
                    rep.peak_time if rep.peak_time is not None else rep.ended_at,
                    self.definition.id,
                    rep.peak_value,
                    limit if increasing and code == "REP_INCOMPLETE" else None,
                    limit if not increasing and code == "REP_INCOMPLETE" else None,
                    rep.unit,
                    rep.confidence,
                    rep.index,
                    rep.side,
                )
            )
        if self.definition.kind is not ExerciseKind.HOLD:  # удержания проверяются непрерывно, см. _check_hold
            events.extend(self._run_rules(ctx))
        return events

    def _run_rules(self, ctx: RepContext) -> list[TechniqueEvent]:
        out: list[TechniqueEvent] = []
        rep = ctx.rep
        for rule in self.definition.rules:
            result = rule.evaluate(ctx)
            self.rule_outcomes[(rule.code, result.outcome.value)] += 1
            if result.outcome is not RuleOutcome.DEVIATION:
                continue
            out.append(
                TechniqueEvent(
                    rule.code,
                    FeedbackCategory.DEVIATION,
                    result.at if result.at is not None else rep.ended_at,
                    self.definition.id,
                    result.observed,
                    result.expected_min,
                    result.expected_max,
                    result.unit,
                    result.confidence,
                    rep.index,
                    result.side if result.side is not Side.NONE else rep.side,
                )
            )
        return out

    def _check_hold(self, t: float, update: EngineUpdate) -> None:
        """Правила удержания проверяются каждые ``HOLD_CHECK_S`` секунд, пока удержание идёт."""
        machine = self._machines.get("main")
        if self.definition.kind is not ExerciseKind.HOLD or machine is None or machine.phase is not PhaseName.HOLD:
            self._hold_check = None
            return
        if self._hold_check is None or t < self._hold_check:
            self._hold_check = t
        if t - self._hold_check < self.HOLD_CHECK_S:
            return
        samples, view_ok = self._samples(self._hold_check, t)
        rep = Repetition(len(self.reps) + 1, RepStatus.COMPLETE, self._hold_check, t)
        self._hold_check = t
        events = self._run_rules(RepContext(rep, samples, self.config.values, None, view_ok))
        self.events.extend(events)
        update.events.extend(events)


def phase_label(phase: PhaseName, exercise_id: str) -> str:
    """Название фазы с учётом направления движения в упражнении."""
    down_first = exercise_id in ("squat", "push_up", "lunge", "torso_bend")
    labels: Mapping[PhaseName, str] = {
        PhaseName.SETUP: "Примите исходное положение",
        PhaseName.START: "Исходное положение",
        PhaseName.OUTBOUND: "Опускание" if down_first else "Подъём",
        PhaseName.PEAK: "Крайняя точка",
        PhaseName.INBOUND: "Подъём" if down_first else "Опускание",
        PhaseName.HOLD: "Удержание",
        PhaseName.BROKEN: "Положение потеряно",
        PhaseName.LOST: "Наблюдение потеряно",
    }
    return labels[phase]
