"""Сквозной анализ источника: кадры → детектор → сеанс. Все кадры обрабатываются по порядку."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ai_coach.application.session import AnalysisFrame, AnalysisOptions, AnalysisSession
from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.errors import AnalysisError, OperationCancelled
from ai_coach.domain.models import ExerciseSession
from ai_coach.exercises.definition import ExerciseDefinition, ResolvedConfig
from ai_coach.vision.detectors import PoseDetector
from ai_coach.vision.sources import FrameSource, SourceInfo

Progress = Callable[[int, int | None], None]


@dataclass(slots=True)
class AnalysisResult:
    session: AnalysisSession
    record: ExerciseSession
    info: SourceInfo
    inference_ms: list[float] = field(default_factory=list)
    elapsed_s: float = 0.0


def analyze_source(
    source: FrameSource,
    detector: PoseDetector,
    definition: ExerciseDefinition,
    *,
    config: ResolvedConfig | None = None,
    options: AnalysisOptions | None = None,
    progress: Progress | None = None,
    cancelled: Callable[[], bool] | None = None,
    on_frame: Callable[[AnalysisFrame], None] | None = None,
    max_frames: int | None = None,
    time_range: tuple[float, float] | None = None,
    profile_id: str | None = None,
    video_path: str | None = None,
) -> AnalysisResult:
    """Анализирует источник до конца, до ``max_frames`` или до отмены.

    ``time_range`` ограничивает участок записи, размеченный пользователем как упражнение.
    """
    session = AnalysisSession(definition, config, options)
    inference: list[float] = []
    started = time.perf_counter()
    info = source.open()
    try:
        for n, frame in enumerate(source, 1):
            if cancelled and cancelled():
                raise OperationCancelled("анализ отменён")
            if max_frames is not None and n > max_frames:
                break
            if time_range is not None:
                if frame.media_time < time_range[0]:
                    continue
                if frame.media_time > time_range[1]:
                    break
            pose = detector.detect(frame)
            if pose.inference_ms is not None:
                inference.append(pose.inference_ms)
            result = session.process(pose)
            if on_frame:
                on_frame(result)
            if progress and (n % 5 == 0 or n == 1):
                progress(n, info.frame_count)
    finally:
        source.close()
    if session.frames_total == 0:
        raise AnalysisError("источник не содержит кадров", user_message="В выбранном участке нет кадров.")
    session.finish()
    record = session.to_record(
        origin=source.origin,
        detector=detector.name,
        model_id=detector.model_id,
        source_label=info.label,
        profile_id=profile_id,
        video_path=video_path if source.origin is DataOrigin.VIDEO else None,
    )
    return AnalysisResult(session, record, info, inference, time.perf_counter() - started)
