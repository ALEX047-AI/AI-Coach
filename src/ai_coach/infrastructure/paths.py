"""Пользовательские каталоги. Данные никогда не пишутся в каталог установки."""

from __future__ import annotations

import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import platformdirs

ENV_HOME = "AI_COACH_HOME"
"""Переменная окружения для отдельного каталога данных (тесты, переносной режим)."""


@dataclass(frozen=True, slots=True)
class AppPaths:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "ai_coach.db"

    @property
    def settings(self) -> Path:
        return self.root / "settings.json"

    @property
    def models(self) -> Path:
        return self.root / "models"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def recordings(self) -> Path:
        return self.root / "recordings"

    @property
    def exports(self) -> Path:
        return self.root / "exports"

    def ensure(self) -> AppPaths:
        for p in (self.root, self.models, self.logs, self.backups, self.recordings, self.exports):
            p.mkdir(parents=True, exist_ok=True)
        return self


def default_paths() -> AppPaths:
    override = os.environ.get(ENV_HOME)
    if override:
        return AppPaths(Path(override).expanduser().resolve())
    return AppPaths(Path(platformdirs.user_data_dir("AI-Coach", appauthor=False)))


def resource_path(*parts: str) -> Path:
    """Путь к ресурсу пакета (работает и в сборке PyInstaller)."""
    return Path(str(resources.files("ai_coach").joinpath("resources", *parts)))
