"""Фоновая работа интерфейса.

* :class:`Task` — одна операция вне потока GUI: прогресс, отмена, результат или ошибка.
* :class:`LiveWorker` — живой контур: захват и анализ в разных потоках, обрабатывается последний кадр.
* :class:`FrameReader` — кадры видео для плеера: выполняется только последний запрос.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
from PySide6.QtCore import QObject, QThread, QTimer, Signal

from ai_coach.application.session import AnalysisFrame, AnalysisOptions, AnalysisSession
from ai_coach.biomechanics.filters import PoseFilter
from ai_coach.biomechanics.measurements import MeasurementEngine
from ai_coach.domain.enums import ObservationStatus, ViewAngle
from ai_coach.domain.errors import AICoachError, OperationCancelled
from ai_coach.domain.motion import (
    FeedbackMessage,
    Image,
    ObservationQuality,
    PoseFrame,
    Repetition,
    TechniqueEvent,
    VideoFrame,
)
from ai_coach.exercises.autodetect import DetectionResult, ExerciseClassifier
from ai_coach.exercises.definition import ExerciseDefinition, ResolvedConfig
from ai_coach.infrastructure.logging import get_logger
from ai_coach.vision.detectors import PoseDetector
from ai_coach.vision.quality import ObservationAssessor
from ai_coach.vision.sources import FrameSource, SourceInfo, VideoFileSource

log = get_logger("ui.workers")


def as_app_error(exc: BaseException) -> AICoachError:
    """Неожиданное исключение превращается в ошибку приложения и попадает в журнал."""
    if isinstance(exc, AICoachError):
        log.warning("операция не выполнена", extra={"context": exc.to_dict()})
        return exc
    log.error("необработанная ошибка", exc_info=exc)
    return AICoachError(f"{type(exc).__name__}: {exc}")


class Task(QThread):
    """Выполняет ``work(task)`` в отдельном потоке."""

    progress = Signal(str, float)
    """Текст и доля 0..1; отрицательная доля — длительность неизвестна."""
    chunk = Signal(str)
    done = Signal(object)
    failed = Signal(object)
    cancelled = Signal()

    _alive: set[Task] = set()

    def __init__(self, work: Callable[[Task], Any], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._work = work
        self._stop = threading.Event()

    def begin(self) -> Task:
        Task._alive.add(self)
        self.finished.connect(lambda: Task._alive.discard(self))
        self.start()
        return self

    def cancel(self) -> None:
        self._stop.set()

    def is_cancelled(self) -> bool:
        return self._stop.is_set()

    def report(self, text: str, part: float | None = None) -> None:
        self.progress.emit(text, -1.0 if part is None else max(0.0, min(1.0, part)))

    def run(self) -> None:
        try:
            result = self._work(self)
        except OperationCancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(as_app_error(exc))
        else:
            if self.is_cancelled():
                self.cancelled.emit()
            else:
                self.done.emit(result)

    @staticmethod
    def stop_all(timeout_ms: int = 5000) -> bool:
        """Корректное завершение при выходе: отмена и ожидание. False — кто-то не остановился."""
        tasks = list(Task._alive)
        for t in tasks:
            t.cancel()
        return all([t.wait(timeout_ms) for t in tasks])  # noqa: C419 — нужно дождаться каждой


@dataclass(slots=True)
class LiveUpdate:
    """Всё, что произошло с прошлого обновления экрана. События между кадрами не теряются."""

    image: Image
    pose: PoseFrame
    quality: ObservationQuality
    frame: AnalysisFrame | None = None
    detection: DetectionResult | None = None
    capture_fps: float | None = None
    process_fps: float | None = None
    latency_ms: float | None = None
    inference_ms: float | None = None
    new_reps: list[Repetition] = field(default_factory=list)
    events: list[TechniqueEvent] = field(default_factory=list)
    messages: list[FeedbackMessage] = field(default_factory=list)


class _Rate:
    """Измеренная частота событий по последним 30 отметкам."""

    def __init__(self) -> None:
        self._times: deque[float] = deque(maxlen=30)

    def tick(self) -> None:
        self._times.append(time.perf_counter())

    @property
    def value(self) -> float | None:
        if len(self._times) < 5:
            return None
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else None


class LiveWorker(QThread):
    """Живой анализ.

    Поток захвата кладёт кадр в ячейку «последний кадр». Поток анализа (этот QThread) забирает его,
    распознаёт позу и передаёт в сеанс. Если анализ медленнее камеры, промежуточные кадры
    пропускаются, а задержка не накапливается.
    """

    opened = Signal(object)
    updated = Signal()
    """Появилось обновление: экран забирает его методом :meth:`take`."""
    failed = Signal(object)
    ended = Signal()

    def __init__(
        self,
        source: FrameSource,
        make_detector: Callable[[], PoseDetector],
        options: AnalysisOptions,
        *,
        recording: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.source = source
        self._make_detector = make_detector
        self.options = options
        self.recording = recording
        self.detector_name = ""
        self.model_id = ""
        self._stop = threading.Event()
        self._cond = threading.Condition()
        self._latest: VideoFrame | None = None
        self._eof = False
        self._error: AICoachError | None = None
        self._lock = threading.Lock()
        self._pending: LiveUpdate | None = None
        self._session: AnalysisSession | None = None
        self._session_paused = False
        self._assessor: ObservationAssessor | None = None
        self._classifier: ExerciseClassifier | None = None
        self._capture_rate = _Rate()
        self._process_rate = _Rate()

    # --- Управление из GUI ---
    def watch(self, definition: ExerciseDefinition | None) -> None:
        """Проверка положения перед началом. ``None`` — автоопределение упражнения."""
        with self._lock:
            self._session = None
            conf = self.options.min_landmark_confidence
            self._assessor = ObservationAssessor(definition, min_confidence=conf) if definition else None
            self._classifier = None if definition else ExerciseClassifier()

    def start_session(self, definition: ExerciseDefinition, config: ResolvedConfig) -> AnalysisSession:
        with self._lock:
            self._session = AnalysisSession(definition, config, self.options)
            self._session_paused = False
            self._classifier = None
            return self._session

    def pause_session(self, paused: bool) -> None:
        with self._lock:
            self._session_paused = paused

    def end_session(self) -> AnalysisSession | None:
        """Отсоединяет сеанс. После возврата поток анализа его больше не трогает."""
        with self._lock:
            session, self._session = self._session, None
        if session is not None:
            session.finish()
        return session

    def take(self) -> LiveUpdate | None:
        with self._lock:
            update, self._pending = self._pending, None
            return update

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()

    # --- Потоки ---
    def _capture(self) -> None:
        writer: Any = None
        try:
            for frame in self.source:
                if self._stop.is_set():
                    break
                self._capture_rate.tick()
                if self.recording is not None:
                    fps = self._capture_rate.value
                    if writer is None and fps:  # частота камеры известна после первых кадров
                        writer = self._open_writer(self.recording, frame, fps)
                    if writer is not None:
                        writer.write(frame.image)
                with self._cond:
                    self._latest = frame  # непрочитанный кадр заменяется: показ не отстаёт от движения
                    self._cond.notify()
        except Exception as exc:
            self._error = as_app_error(exc)
        finally:
            if writer is not None:
                writer.release()
            with self._cond:
                self._eof = True
                self._cond.notify()

    @staticmethod
    def _open_writer(path: Path, frame: VideoFrame, fps: float) -> Any:
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*"mp4v"), fps, (frame.width, frame.height))
        if not writer.isOpened():
            raise AICoachError("VideoWriter не открылся", user_message="Не удалось начать запись видео.")
        return writer

    def run(self) -> None:
        detector: PoseDetector | None = None
        capture: threading.Thread | None = None
        try:
            detector = self._make_detector()
            self.detector_name, self.model_id = detector.name, detector.model_id
            info: SourceInfo = self.source.open()
            self.opened.emit(info)
            capture = threading.Thread(target=self._capture, name="capture", daemon=True)
            capture.start()
            self._loop(detector)
            if self._error is not None:
                raise self._error
        except Exception as exc:
            self.failed.emit(as_app_error(exc))
        finally:
            self._stop.set()
            if capture is not None:
                capture.join(timeout=3.0)
            self.source.close()
            if detector is not None:
                detector.close()
            self.ended.emit()

    def _loop(self, detector: PoseDetector) -> None:
        conf = self.options.min_landmark_confidence
        smooth = PoseFilter(self.options.filter_kind, self.options.filter_params, min_confidence=min(0.3, conf))
        measure = MeasurementEngine(min_confidence=conf)
        while not self._stop.is_set():
            with self._cond:
                if self._latest is None and not self._eof:
                    self._cond.wait(timeout=0.2)
                frame, self._latest = self._latest, None
                if frame is None:
                    if self._eof:
                        return
                    continue
            pose = detector.detect(frame)
            self._process_rate.tick()
            with self._lock:
                result: AnalysisFrame | None = None
                if self._session is not None and not self._session_paused:
                    result = self._session.process(pose)
                    shown, quality = result.pose, result.quality
                else:
                    shown = smooth.apply(pose)
                    quality = self._observe(shown, measure)
                self._publish(frame, shown, quality, result, pose.inference_ms)
            self.updated.emit()

    def _observe(self, pose: PoseFrame, measure: MeasurementEngine) -> ObservationQuality:
        sample = measure.measure(pose)
        if self._classifier is not None:
            self._classifier.push(sample)
        if self._assessor is not None:
            return self._assessor.assess(pose, sample)
        status = ObservationStatus.OK if pose.has_person else ObservationStatus.NO_PERSON
        return ObservationQuality(status, 1.0 if pose.has_person else 0.0, ViewAngle.UNKNOWN)

    def _publish(
        self,
        frame: VideoFrame,
        pose: PoseFrame,
        quality: ObservationQuality,
        result: AnalysisFrame | None,
        inference: float | None,
    ) -> None:
        old = self._pending
        update = LiveUpdate(
            frame.image,
            pose,
            quality,
            result,
            self._classifier.result() if self._classifier else None,
            self._capture_rate.value,
            self._process_rate.value,
            (time.perf_counter() - frame.capture_time) * 1000,
            inference,
        )
        for part in (old, result):
            if part is not None:
                update.new_reps += part.new_reps
                update.events += part.events
                update.messages += part.messages
        if old is not None and update.frame is None:
            update.frame = old.frame
        self._pending = update


class FrameReader(QThread):
    """Чтение произвольных кадров видео вне потока GUI."""

    ready = Signal(int, object)
    failed = Signal(object)

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.path = path
        self._cond = threading.Condition()
        self._wanted: int | None = None
        self._stop = False

    def request(self, index: int) -> None:
        with self._cond:
            self._wanted = max(0, index)
            self._cond.notify()

    def stop(self) -> None:
        with self._cond:
            self._stop = True
            self._cond.notify()
        self.wait(3000)

    def run(self) -> None:
        source = VideoFileSource(self.path)
        try:
            source.open()
            position = 0
            while True:
                with self._cond:
                    while self._wanted is None and not self._stop:
                        self._cond.wait()
                    if self._stop:
                        return
                    index, self._wanted = self._wanted, None
                if index is None:
                    continue
                if not position <= index <= position + 12:
                    source.seek(index)
                    position = index
                frame = None
                while position <= index:  # короткий шаг вперёд дешевле перемотки
                    frame = source.read()
                    position += 1
                    if frame is None:
                        break
                if frame is not None:
                    self.ready.emit(index, frame.image)
        except Exception as exc:
            self.failed.emit(as_app_error(exc))
        finally:
            source.close()


def single_shot(parent: QObject, ms: int, fn: Callable[[], None]) -> QTimer:
    """Таймер, привязанный к виджету: не срабатывает после его удаления."""
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.timeout.connect(fn)
    timer.start(ms)
    return timer
