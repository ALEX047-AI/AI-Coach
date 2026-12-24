"""Сборка приложения: создание сервисов и передача зависимостей. Общая для GUI и CLI."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ai_coach.ai.service import CoachService
from ai_coach.analytics.service import AnalyticsService
from ai_coach.application.session import AnalysisOptions
from ai_coach.domain.errors import StorageError
from ai_coach.domain.models import ExerciseSession, UserProfile
from ai_coach.domain.motion import MotionSample, PoseFrame
from ai_coach.exercises.definition import ExerciseDefinition, ResolvedConfig
from ai_coach.exercises.library import EXERCISES
from ai_coach.infrastructure.logging import get_logger, setup_logging
from ai_coach.infrastructure.paths import AppPaths, default_paths
from ai_coach.infrastructure.secrets import SecretStore, SystemSecretStore
from ai_coach.infrastructure.settings import SettingsStore
from ai_coach.research.experiments import ExperimentRunner
from ai_coach.storage.database import Database, set_aside_corrupted
from ai_coach.storage.repository import Repository
from ai_coach.vision.models import ModelManager

log = get_logger("app")


@dataclass(slots=True)
class Services:
    paths: AppPaths
    settings: SettingsStore
    db: Database
    repo: Repository
    models: ModelManager
    secrets: SecretStore
    analytics: AnalyticsService
    coach: CoachService
    experiments: ExperimentRunner
    startup_warnings: list[str]

    @classmethod
    def create(cls, paths: AppPaths | None = None, *, secrets: SecretStore | None = None) -> Services:
        paths = (paths or default_paths()).ensure()
        warnings: list[str] = []
        settings = SettingsStore(paths.settings)
        setup_logging(paths.logs, settings.current.log_level)
        if settings.recovered_from is not None:
            warnings.append("Файл настроек был повреждён. Применены стандартные настройки, старый файл сохранён.")
        db = cls._open_database(paths.database, warnings)
        repo = Repository(db)
        secrets = secrets or SystemSecretStore()
        services = cls(
            paths,
            settings,
            db,
            repo,
            ModelManager(paths.models),
            secrets,
            AnalyticsService(repo),
            CoachService(lambda: settings.current, secrets),
            ExperimentRunner(ModelManager(paths.models)),
            warnings,
        )
        services._prepare()
        return services

    @staticmethod
    def _open_database(path: Path, warnings: list[str]) -> Database:
        try:
            return Database(path)
        except StorageError as exc:
            if exc.code != "AIC-DB-CORRUPT":
                raise
            saved = set_aside_corrupted(path)
            log.error("база повреждена, создана новая", extra={"context": {"saved": saved.name}})
            warnings.append(
                f"База данных была повреждена. Создана новая, старый файл сохранён как {saved.name}. "
                "Историю можно восстановить из резервной копии в настройках."
            )
            return Database(path)

    def _prepare(self) -> None:
        profiles = self.repo.profiles()
        if not profiles:
            profile = UserProfile(name="Основной")
            self.repo.save_profile(profile)
            profiles = [profile]
        if self.repo.profile(self.settings.current.active_profile_id) is None:
            self.settings.update(active_profile_id=profiles[0].id)
        removed = self.repo.purge_series(self.settings.current.series_retention_days)
        if removed:
            log.info("удалены устаревшие ряды", extra={"context": {"count": removed}})

    # --- Общие операции ---
    def active_profile(self) -> UserProfile | None:
        return self.repo.profile(self.settings.current.active_profile_id)

    def exercise_config(self, definition: ExerciseDefinition, profile: str = "default") -> ResolvedConfig:
        return definition.resolve(self.repo.config(definition.id, profile))

    def analysis_options(self) -> AnalysisOptions:
        s = self.settings.current
        return AnalysisOptions(
            filter_kind=s.filter_kind,
            min_landmark_confidence=s.min_landmark_confidence,
            feedback_interval_s=s.feedback_interval_s,
            feedback_repeat_s=s.feedback_repeat_s,
        )

    def save_result(self, record: ExerciseSession, poses: Sequence[PoseFrame] | None) -> None:
        self.repo.save_session(record, poses if self.settings.current.save_pose_series else None)

    def load_samples(self, session: ExerciseSession) -> tuple[list[PoseFrame], list[MotionSample]] | None:
        """Восстанавливает ряд измерений сохранённого сеанса из ряда поз (они уже сглажены)."""
        from ai_coach.biomechanics.measurements import MeasurementEngine

        poses = self.repo.poses(session.id)
        if poses is None or session.exercise_id not in EXERCISES:
            return None
        engine = MeasurementEngine(min_confidence=self.settings.current.min_landmark_confidence)
        return poses, [engine.measure(p) for p in poses]

    def close(self) -> None:
        self.db.close()
