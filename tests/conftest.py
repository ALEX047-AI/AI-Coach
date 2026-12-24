"""Общие фикстуры. Тесты не трогают данные пользователя: каждый работает в своём временном каталоге."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from functools import lru_cache
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHON_KEYRING_BACKEND", "keyring.backends.null.Keyring")

from ai_coach.app.container import Services
from ai_coach.application.session import AnalysisOptions, AnalysisSession
from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.models import ExerciseSession
from ai_coach.exercises.library import get_exercise
from ai_coach.infrastructure.paths import AppPaths
from ai_coach.infrastructure.secrets import MemorySecretStore
from ai_coach.synthetic.scenarios import generate, get_scenario

ROOT = Path(__file__).resolve().parent.parent
DATASETS = ROOT / "datasets"


def models_dir() -> Path | None:
    """Каталог с настоящими моделями: ``AI_COACH_TEST_MODELS`` или стандартный каталог приложения."""
    override = os.environ.get("AI_COACH_TEST_MODELS")
    if override:
        return Path(override)
    from ai_coach.infrastructure.paths import default_paths

    return default_paths().models


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    return AppPaths(tmp_path / "home")


@pytest.fixture
def services(paths: AppPaths) -> Iterator[Services]:
    s = Services.create(paths, secrets=MemorySecretStore())
    yield s
    s.close()


@lru_cache(maxsize=32)
def analyzed(scenario_id: str) -> AnalysisSession:
    """Сеанс анализа сценария. Кэшируется: тесты его только читают."""
    sc = get_scenario(scenario_id)
    session = AnalysisSession(get_exercise(sc.exercise_id), options=AnalysisOptions(keep_raw=True))
    for pose in generate(sc):
        session.process(pose)
    session.finish()
    return session


@pytest.fixture
def make_record() -> Callable[..., ExerciseSession]:
    def make(
        scenario_id: str = "squat.normal", origin: DataOrigin = DataOrigin.VIDEO, **changes: object
    ) -> ExerciseSession:
        record = analyzed(scenario_id).to_record(
            origin=origin, detector="mediapipe", model_id="pose_landmarker_lite", source_label="тест.mp4"
        )
        return record.model_copy(update=changes)

    return make
