"""Конечные автоматы повторений и удержаний.

Автомат не знает, какой сустав он наблюдает: он получает сигнал и пороги. Направление движения
определяется знаком разности ``count − rest``.

    SETUP → START → OUTBOUND → PEAK → INBOUND → START
                       │                  │
                       └── возврат без ───┘ повторный пик без возврата
                           достижения       (второй раз не считается)
                           порога: незавершённое движение

Из любой активной фазы потеря наблюдения дольше ``lost_timeout`` ведёт в LOST: текущее движение
помечается прерванным, счёт возобновляется после возвращения в исходное положение.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ai_coach.domain.enums import PhaseName, RepStatus, Side, Unit
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.motion import ExercisePhase, Repetition


@dataclass(frozen=True, slots=True)
class Signal:
    """Сигнал канала в одном кадре.

    Для составных упражнений ``toward`` (по нему проверяется достижение пика) и ``back`` (по нему
    проверяется возврат) различаются: пик требует, чтобы сошлись все части движения.
    """

    toward: float
    back: float
    confidence: float = 1.0
    side: Side = Side.NONE

    @classmethod
    def single(cls, value: float, confidence: float = 1.0, side: Side = Side.NONE) -> Signal:
        return cls(value, value, confidence, side)


@dataclass(frozen=True, slots=True)
class CycleThresholds:
    """Пороги цикла. Порядок по ходу движения: rest, leave, peak_exit, count."""

    rest: float
    leave: float
    count: float
    peak_exit: float
    confirm_s: float = 0.06
    setup_s: float = 0.2
    min_rep_s: float = 0.4
    lost_timeout: float = 0.6
    min_excursion: float = 0.35
    partial_return: float = 0.6

    def __post_init__(self) -> None:
        seq = (self.rest, self.leave, self.peak_exit, self.count)
        if not all(math.isfinite(v) for v in seq):
            raise ConfigurationError("пороги автомата должны быть конечными числами")
        d = 1.0 if self.count > self.rest else -1.0
        ordered = [d * v for v in seq]
        if not (ordered[0] < ordered[1] < ordered[3] and ordered[1] <= ordered[2] < ordered[3]):
            raise ConfigurationError(
                f"нарушен порядок порогов: rest={self.rest}, leave={self.leave}, "
                f"peak_exit={self.peak_exit}, count={self.count}",
                user_message="Пороги упражнения противоречат друг другу: между ними нет зазора.",
            )

    @property
    def direction(self) -> float:
        return 1.0 if self.count > self.rest else -1.0


@dataclass(slots=True)
class FsmOutput:
    phase: PhaseName
    transitions: list[ExercisePhase] = field(default_factory=list)
    reps: list[Repetition] = field(default_factory=list)


class _Dwell:
    """Подтверждение условия: оно должно выполняться непрерывно ``duration`` секунд и два кадра."""

    __slots__ = ("count", "key", "since")

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.key: str | None = None
        self.since = 0.0
        self.count = 0

    def confirmed(self, key: str, t: float, duration: float) -> bool:
        if self.key != key:
            self.key, self.since, self.count = key, t, 1
            return False
        self.count += 1
        return self.count >= 2 and t - self.since >= duration - 1e-9


class CycleStateMachine:
    """Подсчёт повторений одного канала."""

    def __init__(self, thresholds: CycleThresholds, *, channel: str = "", unit: Unit = Unit.DEGREE) -> None:
        self.th = thresholds
        self.channel = channel
        self.unit = unit
        self.reset()

    def reset(self) -> None:
        self.phase = PhaseName.SETUP
        self._phase_since: float | None = None
        self._dwell = _Dwell()
        self._last_t: float | None = None
        self._last_valid: float | None = None
        self._rest_value: float | None = None
        self._clear_rep()

    def _clear_rep(self) -> None:
        self._start = 0.0
        self._peak: tuple[float, float] | None = None
        self._peak_in: float | None = None
        self._peak_out: float | None = None
        self._turn: tuple[float, float] | None = None
        self._history: list[tuple[float, float]] = []
        self._conf_sum = 0.0
        self._conf_n = 0
        self._side = Side.NONE

    @property
    def active(self) -> bool:
        return self.phase in (PhaseName.OUTBOUND, PhaseName.PEAK, PhaseName.INBOUND)

    @property
    def rep_started_at(self) -> float | None:
        return self._start if self.active else None

    def progress(self, signal: Signal | None) -> float | None:
        """Доля пути от исходного положения до порога засчитывания, 0..1 (для индикатора)."""
        if signal is None:
            return None
        th = self.th
        return min(1.0, max(0.0, (signal.toward - th.rest) / (th.count - th.rest)))

    def _go(self, phase: PhaseName, t: float, out: FsmOutput) -> None:
        if self._phase_since is not None:
            out.transitions.append(ExercisePhase(self.phase, self._phase_since, t, self.channel))
        self.phase = phase
        self._phase_since = t
        self._dwell.reset()

    def _finish(self, status: RepStatus, t: float, out: FsmOutput) -> None:
        peak_t, peak_v = self._peak or (None, None)
        rep = Repetition(
            index=0,
            status=status,
            started_at=self._start,
            ended_at=t,
            side=self._side,
            peak_time=peak_t,
            peak_value=peak_v,
            rest_value=self._rest_value,
            unit=self.unit,
            confidence=self._conf_sum / self._conf_n if self._conf_n else 0.0,
        )
        if self._peak_in is not None:
            rep.outbound_s = self._peak_in - self._start
            if self._peak_out is not None:
                rep.peak_s = self._peak_out - self._peak_in
                rep.inbound_s = t - self._peak_out
                rep.return_s = self._return_time(rep, t)
        out.reps.append(rep)

    def _return_time(self, rep: Repetition, end: float) -> float | None:
        """Время возврата, приведённое к полной амплитуде.

        Пороги разных упражнений отстоят от крайних точек по-разному, поэтому «время между порогами»
        несравнимо. Берётся участок от последнего кадра в пределах 10 % от пика до порога исходного
        положения и делится на пройденную долю амплитуды.
        """
        if rep.peak_value is None or rep.rest_value is None:
            return None
        span = rep.peak_value - rep.rest_value
        if abs(span) < 1e-9:
            return None
        rows = [(t, (v - rep.rest_value) / span) for t, v in self._history if t <= end + 1e-9]
        start = max((i for i, (_, part) in enumerate(rows) if part >= 0.9), default=None)
        if start is None or start + 1 >= len(rows):
            return None
        travelled = rows[start][1] - rows[-1][1]
        return (rows[-1][0] - rows[start][0]) / travelled if travelled > 0.2 else None

    def update(self, t: float, signal: Signal | None) -> FsmOutput:
        out = FsmOutput(self.phase)
        if self._last_t is not None and t < self._last_t:
            # Перемотка назад: прежнее состояние к новому участку не относится.
            self.reset()
        if self._phase_since is None:
            self._phase_since = t
        self._last_t = t

        gap = self._last_valid is not None and t - self._last_valid > self.th.lost_timeout
        if gap and self.phase not in (PhaseName.LOST, PhaseName.SETUP):
            lost_at = self._last_valid or t
            if self.active:
                self._finish(RepStatus.INTERRUPTED, lost_at, out)
            self._go(PhaseName.LOST, lost_at, out)
            self._clear_rep()
        if signal is None or not (math.isfinite(signal.toward) and math.isfinite(signal.back)):
            self._dwell.reset()
            out.phase = self.phase
            return out
        self._last_valid = t
        if self.phase is PhaseName.LOST:
            self._go(PhaseName.SETUP, t, out)
        self._step(t, signal, out)
        out.phase = self.phase
        return out

    def _step(self, t: float, s: Signal, out: FsmOutput) -> None:
        th, d = self.th, self.th.direction
        at_rest = d * (th.rest - s.back) >= 0
        left_rest = d * (s.back - th.leave) > 0
        at_peak = d * (s.toward - th.count) >= 0
        left_peak = d * (th.peak_exit - s.toward) > 0

        if self.phase is PhaseName.SETUP:
            if at_rest:
                if self._dwell.confirmed("rest", t, th.setup_s):
                    self._rest_value = s.back
                    self._go(PhaseName.START, t, out)
            else:
                self._dwell.reset()
            return

        if self.phase is PhaseName.START:
            if self._rest_value is None or d * (self._rest_value - s.back) > 0:
                self._rest_value = s.back
            if left_rest:
                if self._dwell.key != "leave":
                    self._clear_rep()
                    self._start = t
                self._track(t, s)
                if self._dwell.confirmed("leave", t, th.confirm_s):
                    self._go(PhaseName.OUTBOUND, self._start, out)
            else:
                self._dwell.reset()
            return

        self._track(t, s)
        if self.phase is PhaseName.OUTBOUND:
            self._step_outbound(t, at_peak, at_rest, out)
        elif self.phase is PhaseName.PEAK:
            if not left_peak:
                self._dwell.reset()
            elif self._dwell.confirmed("exit", t, th.confirm_s):
                self._peak_out = self._dwell.since
                self._turn = (t, s.back)
                self._go(PhaseName.INBOUND, self._peak_out, out)
        elif self.phase is PhaseName.INBOUND:
            self._step_inbound(t, s, at_peak, at_rest, out)

    def _track(self, t: float, s: Signal) -> None:
        d = self.th.direction
        if self._peak is None or d * (s.toward - self._peak[1]) > 0:
            self._peak = (t, s.toward)
            if s.side is not Side.NONE:
                self._side = s.side
        self._history.append((t, s.toward))
        self._conf_sum += s.confidence
        self._conf_n += 1

    def _step_outbound(self, t: float, at_peak: bool, at_rest: bool, out: FsmOutput) -> None:
        th = self.th
        if at_peak:
            if self._dwell.confirmed("peak", t, th.confirm_s):
                self._peak_in = self._dwell.since
                self._go(PhaseName.PEAK, self._peak_in, out)
        elif at_rest:
            if self._dwell.confirmed("back", t, th.confirm_s):
                end = self._dwell.since
                peak = self._peak[1] if self._peak else th.rest
                excursion = (peak - th.rest) / (th.count - th.rest)
                if excursion >= th.min_excursion and end - self._start >= th.min_rep_s / 2:
                    self._finish(RepStatus.INCOMPLETE, end, out)
                self._go(PhaseName.START, end, out)
                self._clear_rep()
                self._rest_value = None
        else:
            self._dwell.reset()

    def _step_inbound(self, t: float, s: Signal, at_peak: bool, at_rest: bool, out: FsmOutput) -> None:
        th, d = self.th, self.th.direction
        if self._turn is None or d * (self._turn[1] - s.back) > 0:
            self._turn = (t, s.back)
        if at_rest:
            if self._dwell.confirmed("rest", t, th.confirm_s):
                end = self._dwell.since
                if end - self._start >= th.min_rep_s:
                    self._finish(RepStatus.COMPLETE, end, out)
                self._go(PhaseName.START, end, out)
                self._clear_rep()
                self._rest_value = None
        elif at_peak:
            if self._dwell.confirmed("peak", t, th.confirm_s):
                again = self._dwell.since
                turn_t, turn_v = self._turn
                returned = (th.count - turn_v) / (th.count - th.rest)
                if returned >= th.partial_return:
                    # Человек не вернулся полностью, но начал новое движение.
                    self._finish(RepStatus.INCOMPLETE, turn_t, out)
                    out.reps[-1].extra["no_full_return"] = 1.0
                    side = self._side
                    self._clear_rep()
                    self._start, self._side = turn_t, side
                    self._rest_value = turn_v
                    self._peak_in = again
                    self._peak = (t, s.toward)
                self._go(PhaseName.PEAK, again, out)
        else:
            self._dwell.reset()

    def finish(self, t: float) -> FsmOutput:
        """Конец потока: начатое движение помечается прерванным."""
        out = FsmOutput(self.phase)
        if self.active:
            self._finish(RepStatus.INTERRUPTED, t, out)
        self._go(PhaseName.SETUP, t, out)
        self._clear_rep()
        out.phase = self.phase
        return out


@dataclass(frozen=True, slots=True)
class HoldThresholds:
    """Удержание засчитывается, пока значение внутри [lower, upper]."""

    lower: float
    upper: float
    enter_s: float = 0.5
    exit_s: float = 0.5
    min_hold_s: float = 3.0
    lost_timeout: float = 1.0

    def __post_init__(self) -> None:
        if not (math.isfinite(self.lower) and math.isfinite(self.upper) and self.lower < self.upper):
            raise ConfigurationError(f"недопустимый диапазон удержания {self.lower}..{self.upper}")


class HoldStateMachine:
    """Интервалы удержания: SETUP → HOLD → BROKEN → HOLD …, при потере наблюдения LOST."""

    def __init__(self, thresholds: HoldThresholds, *, channel: str = "", unit: Unit = Unit.DEGREE) -> None:
        self.th = thresholds
        self.channel = channel
        self.unit = unit
        self.reset()

    def reset(self) -> None:
        self.phase = PhaseName.SETUP
        self._phase_since: float | None = None
        self._dwell = _Dwell()
        self._last_t: float | None = None
        self._last_valid: float | None = None
        self._start = 0.0
        self._values: list[float] = []
        self._conf_sum = 0.0

    @property
    def active(self) -> bool:
        return self.phase is PhaseName.HOLD

    @property
    def rep_started_at(self) -> float | None:
        return self._start if self.active else None

    def progress(self, signal: Signal | None) -> float | None:
        if signal is None:
            return None
        return 1.0 if self.th.lower <= signal.toward <= self.th.upper else 0.0

    def _go(self, phase: PhaseName, t: float, out: FsmOutput) -> None:
        if self._phase_since is not None:
            out.transitions.append(ExercisePhase(self.phase, self._phase_since, t, self.channel))
        self.phase, self._phase_since = phase, t
        self._dwell.reset()

    def _finish(self, status: RepStatus, t: float, out: FsmOutput) -> None:
        if t <= self._start:
            return
        if status is RepStatus.COMPLETE and t - self._start < self.th.min_hold_s:
            status = RepStatus.INCOMPLETE
        n = len(self._values)
        out.reps.append(
            Repetition(
                index=0,
                status=status,
                started_at=self._start,
                ended_at=t,
                peak_value=sum(self._values) / n if n else None,
                unit=self.unit,
                peak_s=t - self._start,
                confidence=self._conf_sum / n if n else 0.0,
            )
        )

    def update(self, t: float, signal: Signal | None) -> FsmOutput:
        out = FsmOutput(self.phase)
        if self._last_t is not None and t < self._last_t:
            self.reset()
        if self._phase_since is None:
            self._phase_since = t
        self._last_t = t
        if self._last_valid is not None and t - self._last_valid > self.th.lost_timeout:
            if self.phase is PhaseName.HOLD:
                self._finish(RepStatus.INTERRUPTED, self._last_valid, out)
            if self.phase not in (PhaseName.LOST, PhaseName.SETUP):
                self._go(PhaseName.LOST, self._last_valid, out)
        if signal is None or not math.isfinite(signal.toward):
            self._dwell.reset()
            out.phase = self.phase
            return out
        self._last_valid = t
        inside = self.th.lower <= signal.toward <= self.th.upper
        if self.phase is PhaseName.HOLD:
            if inside:
                self._values.append(signal.toward)
                self._conf_sum += signal.confidence
                self._dwell.reset()
            elif self._dwell.confirmed("out", t, self.th.exit_s):
                end = self._dwell.since
                self._finish(RepStatus.COMPLETE, end, out)
                self._go(PhaseName.BROKEN, end, out)
        else:
            if self.phase is PhaseName.LOST:
                self._go(PhaseName.SETUP, t, out)
            if not inside:
                self._dwell.reset()
            elif self._dwell.confirmed("in", t, self.th.enter_s):
                start = self._dwell.since
                self._go(PhaseName.HOLD, start, out)
                self._start, self._values, self._conf_sum = start, [signal.toward], signal.confidence
        out.phase = self.phase
        return out

    def finish(self, t: float) -> FsmOutput:
        """Конец потока завершает удержание штатно: пользователь остановил запись сам."""
        out = FsmOutput(self.phase)
        if self.phase is PhaseName.HOLD:
            self._finish(RepStatus.COMPLETE, t, out)
        self._go(PhaseName.SETUP, t, out)
        out.phase = self.phase
        return out


StateMachine = CycleStateMachine | HoldStateMachine
