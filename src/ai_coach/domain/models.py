"""Сохраняемые и импортируемые сущности. Все проходят валидацию Pydantic."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_coach.domain.enums import DataOrigin, FilterKind


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


class Entity(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class UserProfile(Entity):
    id: str = Field(default_factory=new_id)
    name: str = Field(min_length=1, max_length=60)
    goal: str = Field(default="", max_length=400)
    share_goal_with_ai: bool = False
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("имя профиля не может быть пустым")
        return value


class ExerciseConfiguration(Entity):
    """Значения порогов упражнения. Хранятся только отличия от стандартных значений."""

    exercise_id: str
    profile: str = Field(default="default", min_length=1, max_length=60)
    version: int = Field(default=1, ge=1)
    overrides: dict[str, float] = Field(default_factory=dict)


class WorkoutExercise(Entity):
    exercise_id: str
    sets: int = Field(default=3, ge=1, le=20)
    reps: int | None = Field(default=10, ge=1, le=200)
    hold_seconds: int | None = Field(default=None, ge=5, le=1800)
    rest_seconds: int = Field(default=45, ge=0, le=900)

    @model_validator(mode="after")
    def _one_target(self) -> WorkoutExercise:
        if (self.reps is None) == (self.hold_seconds is None):
            raise ValueError("укажите либо повторения, либо время удержания")
        return self


class PlanOrigin(StrEnum):
    BUILTIN = "builtin"
    USER = "user"
    AI = "ai"


class WorkoutPlan(Entity):
    id: str = Field(default_factory=new_id)
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=600)
    origin: PlanOrigin = PlanOrigin.USER
    exercises: list[WorkoutExercise] = Field(min_length=1, max_length=30)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class WorkoutSession(Entity):
    id: str = Field(default_factory=new_id)
    plan_id: str | None = None
    plan_title: str
    profile_id: str | None = None
    started_at: datetime = Field(default_factory=utc_now)
    ended_at: datetime | None = None
    completed: bool = False
    planned_sets: int = Field(default=0, ge=0)
    completed_sets: int = Field(default=0, ge=0)


class RepRecord(Entity):
    index: int
    status: Literal["complete", "incomplete", "interrupted"]
    side: str
    started_at: float
    ended_at: float
    peak_time: float | None = None
    peak_value: float | None = None
    rest_value: float | None = None
    unit: str = "deg"
    outbound_s: float | None = None
    peak_s: float | None = None
    inbound_s: float | None = None
    return_s: float | None = None
    confidence: float = 1.0
    extra: dict[str, float] = Field(default_factory=dict)

    @property
    def duration(self) -> float:
        return self.ended_at - self.started_at

    @property
    def amplitude(self) -> float | None:
        if self.peak_value is None or self.rest_value is None:
            return None
        return abs(self.peak_value - self.rest_value)


class EventRecord(Entity):
    code: str
    category: str
    media_time: float
    ended_at: float | None = None
    observed: float | None = None
    expected_min: float | None = None
    expected_max: float | None = None
    unit: str | None = None
    confidence: float = 1.0
    rep_index: int | None = None
    side: str = "none"


class MeasurementAggregate(Entity):
    name: str
    unit: str
    minimum: float
    maximum: float
    mean: float
    valid_samples: int
    total_samples: int


class ExerciseSession(Entity):
    """Сохранённый результат анализа одного упражнения (одного подхода или одного видео)."""

    id: str = Field(default_factory=new_id)
    exercise_id: str
    profile_id: str | None = None
    workout_session_id: str | None = None
    set_index: int | None = None
    origin: DataOrigin
    source_label: str = Field(default="", max_length=300)
    started_at: datetime = Field(default_factory=utc_now)
    duration_s: float = Field(ge=0)
    frames_total: int = Field(default=0, ge=0)
    frames_usable: int = Field(default=0, ge=0)
    detector: str
    model_id: str = ""
    filter_kind: FilterKind = FilterKind.ONE_EURO
    config_profile: str = "default"
    config_hash: str
    config_values: dict[str, float] = Field(default_factory=dict)
    app_version: str
    video_path: str | None = None
    notes: str = Field(default="", max_length=2000)
    reps: list[RepRecord] = Field(default_factory=list)
    events: list[EventRecord] = Field(default_factory=list)
    aggregates: list[MeasurementAggregate] = Field(default_factory=list)

    @property
    def completed_reps(self) -> int:
        return sum(r.status == "complete" for r in self.reps)

    @property
    def incomplete_reps(self) -> int:
        return sum(r.status == "incomplete" for r in self.reps)

    @property
    def usable_share(self) -> float | None:
        return self.frames_usable / self.frames_total if self.frames_total else None


class SessionSummary(Entity):
    """Краткая строка истории, без повторений и рядов."""

    id: str
    exercise_id: str
    profile_id: str | None
    workout_session_id: str | None
    origin: DataOrigin
    source_label: str
    started_at: datetime
    duration_s: float
    completed_reps: int
    incomplete_reps: int
    deviations: int
    frames_total: int
    frames_usable: int
    config_hash: str
    config_profile: str
    detector: str
    mean_amplitude: float | None = None
    mean_outbound_s: float | None = None
    mean_inbound_s: float | None = None
    amplitude_unit: str | None = None
    hold_seconds: float | None = None


class ModelConfiguration(Entity):
    detector: Literal["mediapipe", "movenet"] = "mediapipe"
    variant: str = "pose_landmarker_lite"
    min_detection_confidence: float = Field(default=0.5, ge=0.1, le=0.95)
    min_presence_confidence: float = Field(default=0.5, ge=0.1, le=0.95)
    min_tracking_confidence: float = Field(default=0.5, ge=0.1, le=0.95)


class GroundTruthInterval(Entity):
    kind: Literal["repetition", "phase", "event", "exercise"]
    label: str = Field(default="", max_length=80)
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    comment: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _ordered(self) -> GroundTruthInterval:
        if self.end < self.start:
            raise ValueError("конец интервала раньше начала")
        return self


class GroundTruthAnnotation(Entity):
    """Ручная разметка. Поле ``annotator`` обязательно: разметка без автора не принимается."""

    schema_version: Literal[1] = 1
    id: str = Field(default_factory=new_id)
    source_id: str = Field(min_length=1, max_length=200, description="SHA-256 файла или id сценария")
    source_label: str = Field(default="", max_length=300)
    exercise_id: str
    annotator: str = Field(min_length=1, max_length=120)
    repetition_count: int | None = Field(default=None, ge=0, le=10000)
    intervals: list[GroundTruthInterval] = Field(default_factory=list, max_length=5000)
    reference_measurements: dict[str, float] = Field(
        default_factory=dict, description="Ключ: измерение.minimum, измерение.maximum или измерение.mean"
    )
    comment: str = Field(default="", max_length=2000)
    created_at: datetime = Field(default_factory=utc_now)


class ExperimentKind(StrEnum):
    COUNTING = "counting"
    FILTERS = "filters"
    MODELS = "models"


class ExperimentParameters(Entity):
    exercise_id: str
    source: str = Field(description="synthetic:<сценарий>, путь к видео или к записи позы")
    detector: str = "synthetic"
    model_variant: str = ""
    second_model_variant: str | None = None
    filter_kind: FilterKind = FilterKind.ONE_EURO
    filter_params: dict[str, float] = Field(default_factory=dict)
    config_overrides: dict[str, float] = Field(default_factory=dict)
    min_landmark_confidence: float = Field(
        default=0.5,
        ge=0.05,
        le=0.95,
        description="Оценки разных моделей не сопоставимы: для MoveNet нужен меньший порог",
    )
    ground_truth_path: str | None = None
    iou_threshold: float = Field(default=0.3, ge=0.05, le=0.95)
    exercise_window: bool = Field(default=False, description="анализировать только участок с меткой exercise")
    max_frames: int | None = Field(default=None, ge=10)


class ResearchExperiment(Entity):
    id: str = Field(default_factory=new_id)
    title: str = Field(min_length=1, max_length=120)
    hypothesis: str = Field(default="", max_length=2000)
    kind: ExperimentKind
    parameters: ExperimentParameters
    status: Literal["draft", "running", "done", "failed", "cancelled"] = "draft"
    created_at: datetime = Field(default_factory=utc_now)
    finished_at: datetime | None = None
    input_id: str = ""
    environment: dict[str, Any] = Field(default_factory=dict)
    results: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    error: str = ""


class StatSummary(Entity):
    n: int
    mean: float
    median: float
    p95: float
    minimum: float
    maximum: float
    unit: str


class BenchmarkResult(Entity):
    id: str = Field(default_factory=new_id)
    created_at: datetime = Field(default_factory=utc_now)
    scenario: str
    environment: dict[str, Any]
    conditions: dict[str, Any]
    metrics: dict[str, StatSummary]
    scalars: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class AIProviderKind(StrEnum):
    RULES = "rules"
    OPENAI = "openai"
    MISTRAL = "mistral"
    OLLAMA = "ollama"


class ApplicationSettings(Entity):
    """Все настройки приложения. Каждое поле читается соответствующим компонентом."""

    model_config = ConfigDict(extra="ignore", validate_assignment=True)

    onboarding_done: bool = False
    language: Literal["ru", "en"] = "ru"
    theme: Literal["dark", "light"] = "dark"
    ui_scale: float = Field(default=1.0, ge=0.8, le=1.6)
    active_profile_id: str | None = None

    camera_index: int = Field(default=0, ge=0, le=20)
    camera_width: int = Field(default=1280, ge=320, le=3840)
    camera_height: int = Field(default=720, ge=240, le=2160)
    camera_mirror: bool = True

    model: ModelConfiguration = Field(default_factory=ModelConfiguration)

    filter_kind: FilterKind = FilterKind.ONE_EURO
    min_landmark_confidence: float = Field(default=0.5, ge=0.1, le=0.95)
    countdown_seconds: int = Field(default=3, ge=0, le=15)
    show_skeleton: bool = True

    feedback_interval_s: float = Field(default=4.0, ge=1.0, le=30.0)
    feedback_repeat_s: float = Field(default=12.0, ge=2.0, le=120.0)
    voice_enabled: bool = False

    ai_enabled: bool = False
    ai_provider: AIProviderKind = AIProviderKind.RULES
    ai_model: str = Field(default="", max_length=120)
    ai_base_url: str = Field(default="", max_length=300)
    ai_timeout_s: float = Field(default=30.0, ge=3.0, le=300.0)
    ai_share_history: bool = False

    save_pose_series: bool = True
    series_retention_days: int = Field(default=30, ge=1, le=3650)
    allow_video_recording: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING"] = "INFO"
