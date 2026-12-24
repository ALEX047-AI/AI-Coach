"""Хранение настроек приложения в JSON-файле пользовательского каталога."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from ai_coach.domain.errors import AICoachError, ConfigurationError
from ai_coach.domain.models import ApplicationSettings
from ai_coach.infrastructure.fileio import atomic_write, read_json
from ai_coach.infrastructure.logging import get_logger

log = get_logger("settings")


class SettingsStore:
    """Единственный владелец настроек. Подписчики получают уведомление после сохранения."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.recovered_from: Path | None = None
        self._current = self._load()

    @property
    def current(self) -> ApplicationSettings:
        return self._current

    def _load(self) -> ApplicationSettings:
        if not self.path.exists():
            return ApplicationSettings()
        try:
            return ApplicationSettings.model_validate(read_json(self.path, max_bytes=1_000_000))
        except (AICoachError, ValidationError) as exc:
            # Повреждённый файл сохраняется рядом, чтобы настройки можно было восстановить вручную.
            bad = self.path.with_suffix(".broken.json")
            self.path.replace(bad)
            self.recovered_from = bad
            log.warning("настройки повреждены, применены стандартные", extra={"context": {"error": str(exc)}})
            return ApplicationSettings()

    def update(self, **changes: Any) -> ApplicationSettings:
        data = {**self._current.model_dump(), **changes}
        try:
            updated = ApplicationSettings.model_validate(data)
        except ValidationError as exc:
            first = exc.errors()[0]
            field = ".".join(str(p) for p in first["loc"])
            raise ConfigurationError(f"{field}: {first['msg']}", context={"field": field}) from exc
        self._save(updated)
        return updated

    def reset(self) -> ApplicationSettings:
        fresh = ApplicationSettings(
            onboarding_done=self._current.onboarding_done, active_profile_id=self._current.active_profile_id
        )
        self._save(fresh)
        return fresh

    def _save(self, settings: ApplicationSettings) -> None:
        text = json.dumps(settings.model_dump(mode="json"), ensure_ascii=False, indent=2)
        atomic_write(self.path, text, error=ConfigurationError)
        self._current = settings
