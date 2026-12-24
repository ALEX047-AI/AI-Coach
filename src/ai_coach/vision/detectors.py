"""Сменные детекторы позы за общим интерфейсом PoseDetector."""

from __future__ import annotations

import time
from collections.abc import Callable
from importlib import metadata
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, Self

import cv2
import numpy as np

from ai_coach.domain.errors import ModelError, PoseEstimationError
from ai_coach.domain.landmarks import COCO17, LM
from ai_coach.domain.models import ModelConfiguration
from ai_coach.domain.motion import Image, Landmark, PoseFrame, VideoFrame
from ai_coach.vision.models import ModelManager


class PoseDetector(Protocol):
    """Детектор: кадр → PoseFrame. Отсутствие человека — пустая поза, а не исключение."""

    name: str
    model_id: str

    def detect(self, frame: VideoFrame) -> PoseFrame: ...

    def close(self) -> None: ...


class _Managed:
    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        return None


class SyntheticPoseDetector(_Managed):
    """Возвращает позу, приложенную к кадру генератором. Инференса здесь нет."""

    name = "synthetic"
    model_id = "synthetic"

    def detect(self, frame: VideoFrame) -> PoseFrame:
        if frame.pose is None:
            raise PoseEstimationError("SyntheticPoseDetector получил кадр без приложенной позы")
        return frame.pose


class MediaPipePoseDetector(_Managed):
    """MediaPipe Pose Landmarker, режимы IMAGE и VIDEO.

    LIVE_STREAM не используется: он сам отбрасывает кадры и возвращает результат в чужом потоке, а
    стратегия «последний кадр» уже реализована в захвате (см. ADR-005).
    """

    name = "mediapipe"

    def __init__(
        self,
        model_path: Path,
        *,
        model_id: str = "pose_landmarker_lite",
        video_mode: bool = True,
        config: ModelConfiguration | None = None,
    ) -> None:
        cfg = config or ModelConfiguration()
        self.model_id = model_id
        self.video_mode = video_mode
        self._last_ms = -1
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision

            self._mp = mp
            options = vision.PoseLandmarkerOptions(
                # Содержимое передаётся байтами: путь с кириллицей нативная библиотека Windows не открывает.
                base_options=BaseOptions(model_asset_buffer=Path(model_path).read_bytes()),
                running_mode=vision.RunningMode.VIDEO if video_mode else vision.RunningMode.IMAGE,
                num_poses=1,
                min_pose_detection_confidence=cfg.min_detection_confidence,
                min_pose_presence_confidence=cfg.min_presence_confidence,
                min_tracking_confidence=cfg.min_tracking_confidence,
            )
            self._landmarker: Any = vision.PoseLandmarker.create_from_options(options)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise ModelError(
                f"MediaPipe: {type(exc).__name__}: {exc}",
                code="AIC-MDL-INIT",
                user_message="Не удалось запустить модель MediaPipe.",
                action="Проверьте модель в «Настройки → Модели» и откройте «Диагностику».",
            ) from exc

    def detect(self, frame: VideoFrame) -> PoseFrame:
        if self._landmarker is None:
            raise PoseEstimationError("детектор уже закрыт")
        rgb = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        started = time.perf_counter()
        try:
            if self.video_mode:
                # Режим VIDEO требует строго возрастающих целых миллисекунд.
                stamp = max(round(frame.media_time * 1000), self._last_ms + 1)
                self._last_ms = stamp
                result = self._landmarker.detect_for_video(image, stamp)
            else:
                result = self._landmarker.detect(image)
        except (RuntimeError, ValueError) as exc:
            raise PoseEstimationError(f"MediaPipe: {exc}") from exc
        elapsed = (time.perf_counter() - started) * 1000
        points: dict[LM, Landmark] = {}
        world: dict[LM, tuple[float, float, float]] | None = None
        if result.pose_landmarks:
            points = {
                LM(i): Landmark(p.x, p.y, p.z, p.visibility, p.presence)
                for i, p in enumerate(result.pose_landmarks[0])
            }
            if result.pose_world_landmarks:
                world = {LM(i): (p.x, p.y, p.z) for i, p in enumerate(result.pose_world_landmarks[0])}
        return PoseFrame(frame.media_time, points, frame.width, frame.height, self.name, world, elapsed)

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


class MoveNetPoseDetector(_Managed):
    """MoveNet SinglePose Lightning (TFLite). Дополнительный исследовательский адаптер.

    Возвращает 17 точек COCO. Точек стопы и мировых координат у модели нет, оценка точки одна —
    она записывается в ``visibility``. Кадр обрабатывается целиком: слежение за областью с
    человеком, как в эталонной реализации Google, не воспроизведено.
    """

    name = "movenet"
    MIN_POSE_SCORE = 0.2

    def __init__(self, model_path: Path, *, model_id: str = "movenet_lightning", threads: int = 2) -> None:
        self.model_id = model_id
        try:
            from ai_edge_litert.interpreter import Interpreter
        except ImportError as exc:
            raise ModelError(
                f"ai-edge-litert не установлен: {exc}",
                code="AIC-MDL-RUNTIME",
                user_message="Для MoveNet нужен дополнительный компонент.",
                action="Установите дополнение: pip install ai-coach[movenet].",
            ) from exc
        try:
            self._it: Any = Interpreter(model_content=Path(model_path).read_bytes(), num_threads=threads)
            self._it.allocate_tensors()
        except (OSError, RuntimeError, ValueError) as exc:
            raise ModelError(f"MoveNet: {exc}", code="AIC-MDL-INIT") from exc
        self._in = self._it.get_input_details()[0]
        self._out = self._it.get_output_details()[0]
        self._size = int(self._in["shape"][1])

    def _letterbox(self, image: Image) -> tuple[Any, float, int, int]:
        h, w = image.shape[:2]
        scale = self._size / max(h, w)
        nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
        px, py = (self._size - nw) // 2, (self._size - nh) // 2
        canvas = np.zeros((self._size, self._size, 3), dtype=np.uint8)
        canvas[py : py + nh, px : px + nw] = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB), scale, px, py

    def detect(self, frame: VideoFrame) -> PoseFrame:
        if self._it is None:
            raise PoseEstimationError("детектор уже закрыт")
        canvas, scale, px, py = self._letterbox(frame.image)
        started = time.perf_counter()
        try:
            self._it.set_tensor(self._in["index"], canvas[None].astype(self._in["dtype"]))
            self._it.invoke()
            rows = self._it.get_tensor(self._out["index"])[0, 0]
        except (RuntimeError, ValueError) as exc:
            raise PoseEstimationError(f"MoveNet: {exc}") from exc
        elapsed = (time.perf_counter() - started) * 1000
        points: dict[LM, Landmark] = {}
        if float(np.mean(rows[:, 2])) >= self.MIN_POSE_SCORE:
            for point, (y, x, score) in zip(COCO17, rows, strict=True):
                points[point] = Landmark(
                    float((x * self._size - px) / scale / frame.width),
                    float((y * self._size - py) / scale / frame.height),
                    None,
                    float(score),
                )
        return PoseFrame(frame.media_time, points, frame.width, frame.height, self.name, None, elapsed)

    def close(self) -> None:
        self._it = None


DetectorFactory = Callable[[ModelConfiguration, bool], PoseDetector]


def create_detector(manager: ModelManager, config: ModelConfiguration, *, video_mode: bool = True) -> PoseDetector:
    """Создаёт детектор выбранной модели. Файл модели предварительно проверяется."""
    spec = manager.spec(config.variant)
    path = manager.require(config.variant)
    if spec.detector == "movenet":
        return MoveNetPoseDetector(path, model_id=spec.id)
    return MediaPipePoseDetector(path, model_id=spec.id, video_mode=video_mode, config=config)


def movenet_available() -> bool:
    try:
        metadata.version("ai-edge-litert")
    except metadata.PackageNotFoundError:
        return False
    return True
