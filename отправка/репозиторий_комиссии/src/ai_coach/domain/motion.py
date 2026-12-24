"""Типы горячего контура: кадр, поза, измерение, повторение.

Это неизменяемые dataclass, а не Pydantic: они создаются десятки раз в секунду. Сохраняемые и
импортируемые данные описаны в :mod:`ai_coach.domain.models` и проходят полную валидацию.

Соглашение о времени (все значения в секундах):

* ``media_time`` — позиция на шкале записи или потока, по ней ведётся весь анализ;
* ``capture_time`` — монотонное время получения кадра, по нему считаются задержки;
* системные события хранят календарное время UTC отдельно (``datetime``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ai_coach.domain.enums import (
    FeedbackCategory,
    ObservationStatus,
    PhaseName,
    RepStatus,
    Side,
    Unit,
    Validity,
    ViewAngle,
)
from ai_coach.domain.landmarks import LM

Image = NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class Landmark:
    """Ключевая точка в нормализованных координатах кадра (0..1, ось y вниз)."""

    x: float
    y: float
    z: float | None = None
    visibility: float | None = None
    presence: float | None = None

    @property
    def confidence(self) -> float:
        """Оценка видимости. Если модель её не сообщает, считается 1.0 и это видно по visibility=None."""
        if self.visibility is None:
            return 1.0
        if self.presence is None:
            return self.visibility
        return min(self.visibility, self.presence)


@dataclass(frozen=True, slots=True)
class PoseFrame:
    """Результат распознавания позы для одного кадра. Пустой ``landmarks`` — человек не найден."""

    media_time: float
    landmarks: Mapping[LM, Landmark]
    width: int
    height: int
    source: str
    world: Mapping[LM, tuple[float, float, float]] | None = None
    inference_ms: float | None = None

    @property
    def has_person(self) -> bool:
        return bool(self.landmarks)

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 1.0


@dataclass(slots=True)
class VideoFrame:
    """Кадр источника. ``image`` в формате BGR (как в OpenCV)."""

    index: int
    media_time: float
    capture_time: float
    image: Image
    pose: PoseFrame | None = None

    @property
    def width(self) -> int:
        return int(self.image.shape[1])

    @property
    def height(self) -> int:
        return int(self.image.shape[0])


@dataclass(frozen=True, slots=True)
class JointMeasurement:
    """Измерение с единицей, источником и достоверностью.

    ``value is None`` означает «измерение недоступно». Ноль вместо него не подставляется.
    """

    name: str
    value: float | None
    unit: Unit
    media_time: float
    validity: Validity
    confidence: float
    source: str
    side: Side = Side.NONE

    @property
    def usable(self) -> bool:
        return self.value is not None and self.validity is Validity.VALID


@dataclass(frozen=True, slots=True)
class MotionSample:
    """Все измерения одного кадра."""

    media_time: float
    values: Mapping[str, JointMeasurement]

    def get(self, name: str) -> float | None:
        """Значение, пригодное для правил, либо None."""
        m = self.values.get(name)
        return m.value if m is not None and m.usable else None


@dataclass(frozen=True, slots=True)
class ObservationQuality:
    status: ObservationStatus
    score: float
    view: ViewAngle
    detail: str = ""
    missing: tuple[LM, ...] = ()

    @property
    def usable(self) -> bool:
        return self.status is ObservationStatus.OK


@dataclass(frozen=True, slots=True)
class ExercisePhase:
    name: PhaseName
    started_at: float
    ended_at: float | None = None
    channel: str = ""

    @property
    def duration(self) -> float | None:
        return None if self.ended_at is None else self.ended_at - self.started_at


@dataclass(slots=True)
class Repetition:
    """Повторение или интервал удержания."""

    index: int
    status: RepStatus
    started_at: float
    ended_at: float
    side: Side = Side.NONE
    peak_time: float | None = None
    peak_value: float | None = None
    rest_value: float | None = None
    unit: Unit = Unit.DEGREE
    outbound_s: float | None = None
    peak_s: float | None = None
    inbound_s: float | None = None
    return_s: float | None = None
    """Время возврата, приведённое к полной амплитуде (см. CycleStateMachine._return_time)."""
    confidence: float = 1.0
    extra: dict[str, float] = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return self.ended_at - self.started_at

    @property
    def amplitude(self) -> float | None:
        if self.peak_value is None or self.rest_value is None:
            return None
        return abs(self.peak_value - self.rest_value)


@dataclass(frozen=True, slots=True)
class TechniqueEvent:
    """Наблюдаемое событие: отклонение, незавершённое движение или проблема наблюдения."""

    code: str
    category: FeedbackCategory
    media_time: float
    exercise_id: str
    observed: float | None = None
    expected_min: float | None = None
    expected_max: float | None = None
    unit: Unit | None = None
    confidence: float = 1.0
    rep_index: int | None = None
    side: Side = Side.NONE
    ended_at: float | None = None


@dataclass(frozen=True, slots=True)
class FeedbackMessage:
    code: str
    category: FeedbackCategory
    title: str
    text: str
    media_time: float
    priority: int
    exercise_id: str
    observed: float | None = None
    expected: str | None = None
    confidence: float = 1.0
    rep_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category.value,
            "title": self.title,
            "text": self.text,
            "media_time": self.media_time,
            "priority": self.priority,
            "exercise_id": self.exercise_id,
            "observed": self.observed,
            "expected": self.expected,
            "confidence": self.confidence,
            "rep_index": self.rep_index,
        }
