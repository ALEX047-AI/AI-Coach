"""Воспроизводимые измерения производительности."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import psutil

from ai_coach.application.session import AnalysisSession
from ai_coach.domain.errors import OperationCancelled
from ai_coach.domain.models import BenchmarkResult, ModelConfiguration, StatSummary
from ai_coach.domain.motion import VideoFrame
from ai_coach.exercises.library import get_exercise
from ai_coach.research.environment import environment
from ai_coach.research.metrics import summarize
from ai_coach.synthetic.scenarios import generate, get_scenario
from ai_coach.vision.detectors import create_detector
from ai_coach.vision.models import ModelManager
from ai_coach.vision.sources import IMAGE_SUFFIXES, VideoFileSource, read_image

Cancelled = Callable[[], bool]


def _memory_mb() -> float:
    return float(psutil.Process().memory_info().rss) / 1024**2


def benchmark_core(repeats: int = 3, *, cancelled: Cancelled | None = None) -> BenchmarkResult:
    """Аналитическое ядро без инференса: фильтр, измерения, автомат, правила, сообщения."""
    poses = list(generate(get_scenario("squat.noise")))
    times: list[float] = []
    for run in range(repeats + 1):  # первый прогон — прогрев
        session = AnalysisSession(get_exercise("squat"))
        for pose in poses:
            if cancelled and cancelled():
                raise OperationCancelled("измерение отменено")
            t = time.perf_counter()
            session.process(pose)
            if run:
                times.append((time.perf_counter() - t) * 1000)
    stats = summarize(times, "ms")
    return BenchmarkResult(
        scenario="core",
        environment=environment(),
        conditions={"input": "synthetic:squat.noise", "frames": len(poses), "repeats": repeats, "warmup_runs": 1},
        metrics={"analysis_ms": stats},
        scalars={"memory_mb": _memory_mb()},
        notes=["Время анализа одного кадра без получения кадра и инференса."],
    )


def benchmark_pipeline(
    models: ModelManager,
    media: Path,
    variant: str,
    *,
    frames: int = 150,
    warmup: int = 10,
    cancelled: Cancelled | None = None,
) -> BenchmarkResult:
    """Полный путь кадра: чтение, инференс, анализ. Для фотографии чтение не измеряется."""
    definition = get_exercise("squat")
    detector = create_detector(models, ModelConfiguration(variant=variant))
    capture: list[float] = []
    inference: list[float] = []
    analysis: list[float] = []
    total: list[float] = []
    is_image = media.suffix.lower() in IMAGE_SUFFIXES
    image = read_image(media) if is_image else None
    video = None if is_image else VideoFileSource(media)
    if video is not None:
        video.open()
    session = AnalysisSession(definition)
    size = ""
    loops = 0
    offset = 0.0
    last = 0.0
    try:
        for n in range(frames + warmup):
            if cancelled and cancelled():
                raise OperationCancelled("измерение отменено")
            t0 = time.perf_counter()
            if image is not None:
                frame = VideoFrame(n, n / 30, time.perf_counter(), image)
            else:
                assert video is not None  # noqa: S101 — один из двух источников всегда задан
                got = video.read()
                if got is None:  # короткое видео повторяется с непрерывной шкалой времени
                    video.seek(0)
                    loops += 1
                    offset = last + 1 / 30
                    got = video.read()
                    if got is None:
                        break
                frame = got
                frame.media_time += offset
            last = frame.media_time
            t1 = time.perf_counter()
            pose = detector.detect(frame)
            t2 = time.perf_counter()
            session.process(pose)
            t3 = time.perf_counter()
            size = f"{frame.width}x{frame.height}"
            if n >= warmup:
                capture.append((t1 - t0) * 1000)
                inference.append((t2 - t1) * 1000)
                analysis.append((t3 - t2) * 1000)
                total.append((t3 - t0) * 1000)
    finally:
        detector.close()
        if video is not None:
            video.close()
    metrics: dict[str, StatSummary] = {
        "inference_ms": summarize(inference, "ms"),
        "analysis_ms": summarize(analysis, "ms"),
        "frame_total_ms": summarize(total, "ms"),
    }
    if not is_image:
        metrics["capture_ms"] = summarize(capture, "ms")
    return BenchmarkResult(
        scenario=f"pipeline:{variant}",
        environment=environment(),
        conditions={
            "model": variant,
            "resolution": size,
            "input": "image" if is_image else "video",
            "frames": len(total),
            "warmup_frames": warmup,
            "video_loops": loops,
        },
        metrics=metrics,
        scalars={"fps": 1000.0 / metrics["frame_total_ms"].mean, "memory_mb": _memory_mb()},
        notes=["Последовательная обработка без отображения. Чтение видео не равно задержке камеры."],
    )


def benchmark_startup(repeats: int = 5) -> BenchmarkResult:
    """Время от запуска процесса до показа главного окна (отдельный процесс, offscreen)."""
    code = "import sys;from ai_coach.ui.app import run_gui;sys.exit(run_gui(['bench'], exit_after_show=True))"
    env = {**os.environ, "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen")}
    times = []
    for run in range(repeats + 1):
        t = time.perf_counter()
        subprocess.run([sys.executable, "-c", code], check=True, env=env, capture_output=True, timeout=120)  # noqa: S603
        if run:
            times.append(time.perf_counter() - t)
    return BenchmarkResult(
        scenario="startup",
        environment=environment(),
        conditions={"repeats": repeats, "warmup_runs": 1, "platform": env["QT_QPA_PLATFORM"]},
        metrics={"startup_s": summarize(times, "s")},
        notes=["Полное время процесса: запуск, показ окна, закрытие. Дисковый кэш прогрет."],
    )
