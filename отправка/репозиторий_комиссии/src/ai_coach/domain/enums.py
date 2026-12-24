"""Перечисления предметной области."""

from __future__ import annotations

from enum import StrEnum


class Unit(StrEnum):
    DEGREE = "deg"
    DEGREE_PER_SECOND = "deg/s"
    SECOND = "s"
    RATIO = "ratio"
    PERCENT = "percent"

    @property
    def label(self) -> str:
        return {"deg": "°", "deg/s": "°/с", "s": "с", "ratio": "", "percent": "%"}[self.value]


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    BOTH = "both"
    NONE = "none"

    @property
    def label(self) -> str:
        return {"left": "левая", "right": "правая", "both": "обе", "none": "—"}[self.value]


class ViewAngle(StrEnum):
    SIDE = "side"
    FRONT = "front"
    OBLIQUE = "oblique"
    ANY = "any"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return {
            "side": "боковой",
            "front": "фронтальный",
            "oblique": "промежуточный",
            "any": "любой",
            "unknown": "не определён",
        }[self.value]


class ObservationStatus(StrEnum):
    """Состояние наблюдения (раздел 7.5 задания)."""

    OK = "ok"
    NO_PERSON = "no_person"
    OUT_OF_FRAME = "out_of_frame"
    LOW_VISIBILITY = "low_visibility"
    BAD_VIEW = "bad_view"
    UNSTABLE = "unstable"
    TRACKING_LOST = "tracking_lost"

    @property
    def label(self) -> str:
        return {
            "ok": "Наблюдение пригодно",
            "no_person": "Человек не обнаружен",
            "out_of_frame": "Часть тела вне кадра",
            "low_visibility": "Суставы видны плохо",
            "bad_view": "Неподходящий ракурс",
            "unstable": "Нестабильное распознавание",
            "tracking_lost": "Отслеживание потеряно",
        }[self.value]


class Validity(StrEnum):
    VALID = "valid"
    LOW_CONFIDENCE = "low_confidence"
    UNAVAILABLE = "unavailable"


class PhaseName(StrEnum):
    """Фазы конечного автомата повторений и удержаний."""

    SETUP = "setup"
    START = "start"
    OUTBOUND = "outbound"
    PEAK = "peak"
    INBOUND = "inbound"
    HOLD = "hold"
    BROKEN = "broken"
    LOST = "lost"


class RepStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        return {"complete": "завершено", "incomplete": "не завершено", "interrupted": "прервано"}[self.value]


class RuleOutcome(StrEnum):
    """Результат правила. UNKNOWN не является ошибкой техники."""

    OK = "ok"
    DEVIATION = "deviation"
    UNKNOWN = "unknown"


class FeedbackCategory(StrEnum):
    INFO = "info"
    ADVICE = "advice"
    DEVIATION = "deviation"
    OBSERVATION = "observation"
    TECHNICAL = "technical"

    @property
    def label(self) -> str:
        return {
            "info": "Информация",
            "advice": "Рекомендация",
            "deviation": "Наблюдаемое отклонение",
            "observation": "Качество наблюдения",
            "technical": "Техническая ошибка",
        }[self.value]


class DataOrigin(StrEnum):
    """Происхождение данных сессии. Синтетика никогда не смешивается с реальными тренировками."""

    CAMERA = "camera"
    VIDEO = "video"
    SYNTHETIC = "synthetic"
    REPLAY = "replay"

    @property
    def is_real(self) -> bool:
        return self in (DataOrigin.CAMERA, DataOrigin.VIDEO)

    @property
    def label(self) -> str:
        return {
            "camera": "камера",
            "video": "видеофайл",
            "synthetic": "синтетические данные",
            "replay": "повтор записи",
        }[self.value]


class FilterKind(StrEnum):
    NONE = "none"
    MOVING_AVERAGE = "moving_average"
    EXPONENTIAL = "exponential"
    ONE_EURO = "one_euro"

    @property
    def label(self) -> str:
        return {
            "none": "Без фильтра",
            "moving_average": "Скользящее среднее",
            "exponential": "Экспоненциальное сглаживание",
            "one_euro": "One Euro",
        }[self.value]


class ExerciseKind(StrEnum):
    REPETITION = "repetition"
    HOLD = "hold"
