"""Ключи внешних сервисов.

Порядок поиска: переменная окружения, затем системное хранилище (Credential Manager в Windows,
Secret Service в Linux). В файлы настроек, базу и журнал ключи не записываются.
"""

from __future__ import annotations

import os
from typing import Protocol

from ai_coach.domain.errors import ConfigurationError
from ai_coach.infrastructure.logging import get_logger

log = get_logger("secrets")
SERVICE = "AI-Coach"
ENV_NAMES = {"openai": "AI_COACH_OPENAI_API_KEY", "mistral": "AI_COACH_MISTRAL_API_KEY"}


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def source(self, name: str) -> str | None: ...


class SystemSecretStore:
    def _keyring_get(self, name: str) -> str | None:
        try:
            import keyring

            value = keyring.get_password(SERVICE, name)
            return str(value) if value else None
        except Exception as exc:  # бэкенды keyring бросают собственные типы исключений
            log.info("системное хранилище недоступно", extra={"context": {"error": type(exc).__name__}})
            return None

    def get(self, name: str) -> str | None:
        env = os.environ.get(ENV_NAMES.get(name, ""), "").strip()
        return env or self._keyring_get(name)

    def source(self, name: str) -> str | None:
        """Откуда взят ключ. Сам ключ интерфейсу не передаётся."""
        if os.environ.get(ENV_NAMES.get(name, ""), "").strip():
            return "environment"
        return "keyring" if self._keyring_get(name) else None

    def set(self, name: str, value: str) -> None:
        try:
            import keyring

            keyring.set_password(SERVICE, name, value)
        except Exception as exc:
            raise ConfigurationError(
                f"keyring: {type(exc).__name__}",
                user_message="Системное хранилище секретов недоступно, ключ не сохранён.",
                action=f"Задайте переменную окружения {ENV_NAMES.get(name, '')} и перезапустите приложение.",
            ) from exc

    def delete(self, name: str) -> None:
        try:
            import keyring

            if keyring.get_password(SERVICE, name):
                keyring.delete_password(SERVICE, name)
        except Exception as exc:
            raise ConfigurationError(
                f"keyring: {type(exc).__name__}", user_message="Не удалось удалить ключ из хранилища."
            ) from exc


class MemorySecretStore:
    """Хранилище в памяти процесса (тесты)."""

    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = dict(values or {})

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def set(self, name: str, value: str) -> None:
        self._values[name] = value

    def delete(self, name: str) -> None:
        self._values.pop(name, None)

    def source(self, name: str) -> str | None:
        return "memory" if name in self._values else None
