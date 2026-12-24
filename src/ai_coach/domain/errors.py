"""Иерархия ошибок приложения.

Каждая ошибка несёт два текста: технический (для журнала) и пользовательский (для интерфейса),
а также код, контекст и рекомендуемое действие.
"""

from __future__ import annotations

from typing import Any


class AICoachError(Exception):
    """Базовая ошибка AI-Coach."""

    code = "AIC-000"
    default_user_message = "Произошла внутренняя ошибка приложения."
    default_action = "Повторите действие. Если ошибка повторяется, откройте раздел «Диагностика»."

    def __init__(
        self,
        technical: str,
        *,
        user_message: str | None = None,
        action: str | None = None,
        code: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(technical)
        self.technical = technical
        self.user_message = user_message or self.default_user_message
        self.action = action or self.default_action
        self.code = code or type(self).code
        self.context: dict[str, Any] = context or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "code": self.code,
            "technical": self.technical,
            "user_message": self.user_message,
            "action": self.action,
            "context": self.context,
        }


class CameraError(AICoachError):
    code = "AIC-CAM"
    default_user_message = "Камера недоступна."
    default_action = "Проверьте подключение камеры и что её не использует другое приложение."


class VideoSourceError(AICoachError):
    code = "AIC-VID"
    default_user_message = "Не удалось прочитать видеофайл или изображение."
    default_action = "Проверьте, что файл существует и открывается в обычном проигрывателе."


class ModelError(AICoachError):
    code = "AIC-MDL"
    default_user_message = "Модель распознавания позы недоступна."
    default_action = "Откройте «Настройки → Модели» и загрузите модель."


class PoseEstimationError(AICoachError):
    code = "AIC-POS"
    default_user_message = "Ошибка при распознавании позы."
    default_action = "Перезапустите анализ. При повторении выберите другой вариант модели."


class AnalysisError(AICoachError):
    code = "AIC-ANL"
    default_user_message = "Ошибка анализа движения."


class StorageError(AICoachError):
    code = "AIC-DB"
    default_user_message = "Не удалось прочитать или сохранить данные."
    default_action = "Проверьте свободное место на диске. Базу можно восстановить из резервной копии."


class ConfigurationError(AICoachError):
    code = "AIC-CFG"
    default_user_message = "Недопустимое значение настройки."
    default_action = "Исправьте значение или восстановите стандартные настройки."


class AIProviderError(AICoachError):
    code = "AIC-AI"
    default_user_message = "AI-провайдер недоступен."
    default_action = "Проверьте адрес, ключ и сеть. Локальный помощник продолжает работать без сети."


class ExportError(AICoachError):
    code = "AIC-EXP"
    default_user_message = "Не удалось сохранить файл экспорта."
    default_action = "Выберите другую папку и проверьте права на запись."


class OperationCancelled(AICoachError):
    """Операция отменена пользователем. Это не сбой."""

    code = "AIC-CANCEL"
    default_user_message = "Операция отменена."
    default_action = ""
