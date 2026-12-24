"""Сеанс анализа — единственный путь от позы к результату.

Его используют живая тренировка, Motion Studio, командная строка и Research Lab, поэтому все они
считают одинаково.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ai_coach import __version__
from ai_coach.biomechanics.filters import PoseFilter
from ai_coach.biomechanics.measurements import MeasurementEngine, measurement_unit
from ai_coach.domain.enums import DataOrigin, FeedbackCategory, FilterKind, ObservationStatus, PhaseName
from ai_coach.domain.models import EventRecord, ExerciseSession, MeasurementAggregate, RepRecord, new_id
from ai_coach.domain.motion import (
    FeedbackMessage,
    MotionSample,
    ObservationQuality,
    PoseFrame,
    Repetition,
    TechniqueEvent,
)
from ai_coach.exercises.definition import ExerciseDefinition, ResolvedConfig
from ai_coach.exercises.engine import ExerciseEngine
from ai_coach.feedback.engine import FeedbackEngine
from ai_coach.vision.quality import ObservationAssessor


@dataclass(frozen=True, slots=True)
class AnalysisOptions:
    filter_kind: FilterKind = FilterKind.ONE_EURO
    filter_params: Mapping[str, float] = field(default_factory=dict)
    min_landmark_confidence: float = 0.5
    feedback_interval_s: float = 4.0
    feedback_repeat_s: float = 12.0
    keep_samples: bool = True
    keep_poses: bool = True
    keep_raw: bool = False
    """Позы до сглаживания: нужны только для записи, которую анализируют повторно."""
    max_series_frames: int | None = None
    """Предел ряда в памяти. При превышении ряд отбрасывается целиком: неполный график вводил бы в заблуждение."""


@dataclass(slots=True)
class AnalysisFrame:
    """Результат обработки одного кадра для отображения."""

    media_time: float
    pose: PoseFrame
    sample: MotionSample
    quality: ObservationQuality
    phases: Mapping[str, PhaseName]
    progress: float | None
    completed: int
    incomplete: int
    hold_seconds: float
    new_reps: list[Repetition] = field(default_factory=list)
    events: list[TechniqueEvent] = field(default_factory=list)
    messages: list[FeedbackMessage] = field(default_factory=list)


class AnalysisSession:
    def __init__(
        self,
        definition: ExerciseDefinition,
        config: ResolvedConfig | None = None,
        options: AnalysisOptions | None = None,
    ) -> None:
        self.definition = definition
        self.config = config or definition.resolve()
        self.options = options or AnalysisOptions()
        conf = self.options.min_landmark_confidence
        self._filter = PoseFilter(self.options.filter_kind, self.options.filter_params, min_confidence=min(0.3, conf))
        self._measure = MeasurementEngine(min_confidence=conf)
        self._assess = ObservationAssessor(definition, min_confidence=conf)
        self.engine = ExerciseEngine(definition, self.config)
        self.feedback = FeedbackEngine(
            definition.id,
            min_interval_s=self.options.feedback_interval_s,
            repeat_s=self.options.feedback_repeat_s,
        )
        self.started_at = datetime.now(UTC)
        self.frames_total = 0
        self.frames_usable = 0
        self.first_time: float | None = None
        self.last_time = 0.0
        self._observed = 0.0
        self.samples: list[MotionSample] = []
        self.poses: list[PoseFrame] = []
        self.raw_poses: list[PoseFrame] = []  # как выдал детектор: пригодны для повторного анализа
        self._aggregates: dict[str, list[float]] = {}

    PAUSE_GAP_S = 1.0

    @property
    def duration(self) -> float:
        """Время наблюдения. Разрывы длиннее секунды (пауза, переподключение камеры) не входят."""
        return self._observed

    def process(self, pose: PoseFrame) -> AnalysisFrame:
        t = pose.media_time
        if self.first_time is None:
            self.first_time = t
        step = t - self.last_time if self.frames_total else 0.0
        if 0 < step <= self.PAUSE_GAP_S:
            self._observed += step
        self.last_time = max(self.last_time, t)
        smoothed = self._filter.apply(pose)
        sample = self._measure.measure(smoothed)
        quality = self._assess.assess(smoothed, sample)
        update = self.engine.update(sample, view_ok=quality.status is not ObservationStatus.BAD_VIEW)
        self.frames_total += 1
        self.frames_usable += quality.usable
        self._keep(pose, smoothed, sample)
        self._accumulate(sample)
        messages = self.feedback.process(t, update.events, quality)
        return AnalysisFrame(
            t,
            smoothed,
            sample,
            quality,
            update.phases,
            update.progress,
            self.engine.completed,
            self.engine.incomplete,
            self.engine.hold_seconds,
            update.new_reps,
            update.events,
            messages,
        )

    def _keep(self, raw: PoseFrame, smoothed: PoseFrame, sample: MotionSample) -> None:
        o = self.options
        if o.max_series_frames is not None and self.frames_total > o.max_series_frames:
            self.samples, self.poses, self.raw_poses = [], [], []
            return
        if o.keep_samples:
            self.samples.append(sample)
        if o.keep_poses:
            self.poses.append(smoothed)
        if o.keep_raw:
            self.raw_poses.append(raw)

    def _accumulate(self, sample: MotionSample) -> None:
        """Для каждого измерения: минимум, максимум, сумма, число пригодных значений."""
        for name in self.definition.measurements:
            v = sample.get(name)
            if v is None:
                continue
            agg = self._aggregates.get(name)
            if agg is None:
                self._aggregates[name] = [v, v, v, 1.0]
            else:
                agg[0] = min(agg[0], v)
                agg[1] = max(agg[1], v)
                agg[2] += v
                agg[3] += 1

    def finish(self) -> list[TechniqueEvent]:
        return self.engine.finish().events

    def to_record(
        self,
        *,
        origin: DataOrigin,
        detector: str,
        model_id: str = "",
        source_label: str = "",
        profile_id: str | None = None,
        workout_session_id: str | None = None,
        set_index: int | None = None,
        video_path: str | None = None,
    ) -> ExerciseSession:
        return ExerciseSession(
            id=new_id(),
            exercise_id=self.definition.id,
            profile_id=profile_id,
            workout_session_id=workout_session_id,
            set_index=set_index,
            origin=origin,
            source_label=source_label,
            started_at=self.started_at,
            duration_s=self.duration,
            frames_total=self.frames_total,
            frames_usable=self.frames_usable,
            detector=detector,
            model_id=model_id,
            filter_kind=self.options.filter_kind,
            config_profile=self.config.profile,
            config_hash=self.config.hash,
            config_values=dict(self.config.values),
            app_version=__version__,
            video_path=video_path,
            reps=[rep_to_record(r) for r in self.engine.reps],
            events=[event_to_record(e) for e in self.engine.events],
            aggregates=[
                MeasurementAggregate(
                    name=name,
                    unit=measurement_unit(name).value,
                    minimum=a[0],
                    maximum=a[1],
                    mean=a[2] / a[3],
                    valid_samples=int(a[3]),
                    total_samples=self.frames_total,
                )
                for name, a in self._aggregates.items()
            ],
        )


def rep_to_record(r: Repetition) -> RepRecord:
    return RepRecord(
        index=r.index,
        status=r.status.value,
        side=r.side.value,
        started_at=r.started_at,
        ended_at=r.ended_at,
        peak_time=r.peak_time,
        peak_value=r.peak_value,
        rest_value=r.rest_value,
        unit=r.unit.value,
        outbound_s=r.outbound_s,
        peak_s=r.peak_s,
        inbound_s=r.inbound_s,
        return_s=r.return_s,
        confidence=r.confidence,
        extra=dict(r.extra),
    )


def event_to_record(e: TechniqueEvent) -> EventRecord:
    return EventRecord(
        code=e.code,
        category=e.category.value,
        media_time=e.media_time,
        ended_at=e.ended_at,
        observed=e.observed,
        expected_min=e.expected_min,
        expected_max=e.expected_max,
        unit=e.unit.value if e.unit else None,
        confidence=e.confidence,
        rep_index=e.rep_index,
        side=e.side.value,
    )


def deviations(events: list[TechniqueEvent]) -> list[TechniqueEvent]:
    return [e for e in events if e.category is FeedbackCategory.DEVIATION]
