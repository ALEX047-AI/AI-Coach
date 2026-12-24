"""Feedback Engine: события → сообщения с приоритетами и подавлением повторов."""

from __future__ import annotations

import heapq
from collections.abc import Iterable
from dataclasses import dataclass, field

from ai_coach.domain.enums import ObservationStatus, Unit
from ai_coach.domain.motion import FeedbackMessage, ObservationQuality, TechniqueEvent
from ai_coach.feedback.catalog import STATUS_CODES, TEMPLATES, MessageTemplate

OBSERVATION_DELAY_S = 1.0
"""Состояние наблюдения должно продержаться столько секунд, прежде чем о нём сообщать."""
MESSAGE_TTL_S = 6.0
"""Отложенное сообщение теряет смысл, если движение давно закончилось."""


def format_value(value: float, unit: Unit | None) -> str:
    if unit is Unit.RATIO:
        return f"{value:.2f}"
    if unit is Unit.SECOND:
        return f"{value:.2f} с"
    return f"{value:.0f}{unit.label if unit else ''}"


def format_expected(event: TechniqueEvent) -> str | None:
    lo, hi, u = event.expected_min, event.expected_max, event.unit
    if lo is not None and hi is not None:
        return f"{format_value(lo, u)} – {format_value(hi, u)}"
    if lo is not None:
        return f"≥ {format_value(lo, u)}"
    if hi is not None:
        return f"≤ {format_value(hi, u)}"
    return None


@dataclass(order=True, slots=True)
class _Queued:
    key: tuple[int, int]
    message: FeedbackMessage = field(compare=False)


class FeedbackEngine:
    def __init__(self, exercise_id: str, *, min_interval_s: float = 4.0, repeat_s: float = 12.0) -> None:
        self.exercise_id = exercise_id
        self.min_interval_s = min_interval_s
        self.repeat_s = repeat_s
        self._last_shown: float | None = None
        self._last_by_code: dict[str, float] = {}
        self._queue: list[_Queued] = []
        self._seq = 0
        self._status = ObservationStatus.OK
        self._status_since = 0.0
        self._status_reported = False
        self.shown: list[FeedbackMessage] = []

    def process(
        self, t: float, events: Iterable[TechniqueEvent], quality: ObservationQuality | None = None
    ) -> list[FeedbackMessage]:
        """Принимает события кадра, возвращает сообщения, которые пора показать (не больше одного)."""
        if self._last_shown is not None and t < self._last_shown:
            self._last_shown = None
            self._last_by_code.clear()
            self._queue.clear()
        for e in events:
            template = TEMPLATES.get(e.code)
            if template is not None:
                self._push(self._from_event(e, template))
        if quality is not None:
            self._observe(t, quality)
        return self._pop(t)

    def _push(self, message: FeedbackMessage) -> None:
        if any(q.message.code == message.code for q in self._queue):
            return
        self._seq += 1
        heapq.heappush(self._queue, _Queued((-message.priority, self._seq), message))

    def _observe(self, t: float, quality: ObservationQuality) -> None:
        if quality.status is not self._status or t < self._status_since:
            self._status, self._status_since, self._status_reported = quality.status, t, False
        if self._status is ObservationStatus.OK or self._status_reported:
            return
        if t - self._status_since < OBSERVATION_DELAY_S:
            return
        self._status_reported = True
        code = STATUS_CODES[self._status]
        tpl = TEMPLATES[code]
        text = f"{tpl.text} ({quality.detail})" if quality.detail else tpl.text
        self._push(
            FeedbackMessage(
                code,
                tpl.category,
                tpl.title,
                text,
                t,
                tpl.priority,
                self.exercise_id,
                confidence=quality.score,
            )
        )

    def _from_event(self, e: TechniqueEvent, tpl: MessageTemplate) -> FeedbackMessage:
        return FeedbackMessage(
            e.code,
            tpl.category,
            tpl.title,
            tpl.text,
            e.media_time,
            tpl.priority,
            e.exercise_id,
            e.observed,
            format_expected(e),
            e.confidence,
            e.rep_index,
        )

    def _pop(self, t: float) -> list[FeedbackMessage]:
        if self._last_shown is not None and t - self._last_shown < self.min_interval_s:
            return []
        while self._queue:
            message = heapq.heappop(self._queue).message
            if t - message.media_time > MESSAGE_TTL_S:
                continue
            last = self._last_by_code.get(message.code)
            if last is not None and t - last < self.repeat_s:
                continue
            self._last_shown = t
            self._last_by_code[message.code] = t
            self.shown.append(message)
            return [message]
        return []
