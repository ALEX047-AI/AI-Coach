"""Источники кадров с единым интерфейсом.

``read`` возвращает следующий кадр или None в конце потока. Источник — контекстный менеджер и
освобождает ресурсы при выходе.
"""

from __future__ import annotations

import sys
import time
from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import cv2
import numpy as np

from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.errors import CameraError, VideoSourceError
from ai_coach.domain.landmarks import LM, SKELETON_EDGES
from ai_coach.domain.motion import Image, PoseFrame, VideoFrame
from ai_coach.synthetic.scenarios import Scenario, generate

VIDEO_SUFFIXES = (".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v")
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp")
MAX_VIDEO_BYTES = 4 * 1024**3
MAX_SIDE = 7680


@dataclass(frozen=True, slots=True)
class SourceInfo:
    label: str
    width: int
    height: int
    fps: float | None
    frame_count: int | None
    duration: float | None
    codec: str = ""


class FrameSource(ABC):
    origin: DataOrigin

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.close()

    @abstractmethod
    def open(self) -> SourceInfo: ...

    @abstractmethod
    def read(self) -> VideoFrame | None: ...

    @abstractmethod
    def close(self) -> None: ...

    def __iter__(self) -> Iterator[VideoFrame]:
        while (frame := self.read()) is not None:
            yield frame


def _camera_backend() -> int:
    """DirectShow в Windows открывается быстрее и не зависает на занятой камере, как MSMF."""
    return int(cv2.CAP_DSHOW) if sys.platform == "win32" else int(cv2.CAP_ANY)


def _silence_opencv() -> None:
    logging = getattr(cv2.utils, "logging", None)
    if logging is not None:
        logging.setLogLevel(logging.LOG_LEVEL_SILENT)


class CameraSource(FrameSource):
    origin = DataOrigin.CAMERA
    MAX_FAILURES = 15

    def __init__(
        self,
        index: int = 0,
        width: int = 1280,
        height: int = 720,
        *,
        mirror: bool = False,
        backend: int | None = None,
    ) -> None:
        self.index, self.width, self.height, self.mirror = index, width, height, mirror
        self._backend = _camera_backend() if backend is None else backend
        self._cap: Any = None
        self._count = 0
        self._start = 0.0
        self._offset = 0.0

    @staticmethod
    def discover(limit: int = 5) -> list[int]:
        """Индексы камер, которые открываются и отдают кадр."""
        _silence_opencv()
        found = []
        for i in range(limit):
            cap = cv2.VideoCapture(i, _camera_backend())
            try:
                if cap.isOpened() and cap.read()[0]:
                    found.append(i)
            finally:
                cap.release()
        return found

    def open(self) -> SourceInfo:
        _silence_opencv()
        self.close()
        cap = cv2.VideoCapture(self.index, self._backend)
        if not cap.isOpened():
            cap.release()
            raise CameraError(f"камера {self.index} не открывается", context={"index": self.index})
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        ok, image = cap.read()
        if not ok or image is None:
            cap.release()
            raise CameraError(f"камера {self.index} не отдаёт кадры", context={"index": self.index})
        self._cap = cap
        if not self._count:
            self._start = time.perf_counter()
        h, w = image.shape[:2]
        return SourceInfo(f"Камера {self.index}", w, h, float(cap.get(cv2.CAP_PROP_FPS)) or None, None, None)

    def read(self) -> VideoFrame | None:
        if self._cap is None:
            raise CameraError("камера не открыта")
        for _ in range(self.MAX_FAILURES):
            ok, image = self._cap.read()
            if ok and image is not None:
                break
            time.sleep(0.02)
        else:
            raise CameraError(
                f"камера {self.index} перестала отдавать кадры",
                user_message="Камера отключилась.",
                action="Подключите камеру и нажмите «Переподключить».",
            )
        now = time.perf_counter()
        if self.mirror:
            image = cv2.flip(image, 1)
        frame = VideoFrame(self._count, now - self._start, now, image)
        self._count += 1
        return frame

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def validate_media_path(path: Path, suffixes: Sequence[str]) -> Path:
    path = Path(path)
    if not path.is_file():
        raise VideoSourceError(f"файл не найден: {path}", user_message="Файл не найден.")
    if path.suffix.lower() not in suffixes:
        raise VideoSourceError(
            f"неподдерживаемое расширение {path.suffix}",
            user_message=f"Формат «{path.suffix}» не поддерживается.",
            action="Поддерживаются: " + ", ".join(suffixes) + ".",
        )
    size = path.stat().st_size
    if size == 0 or size > MAX_VIDEO_BYTES:
        raise VideoSourceError(
            f"недопустимый размер файла: {size}",
            user_message="Файл пустой или слишком большой (предел 4 ГБ).",
        )
    return path


class VideoFileSource(FrameSource):
    """Последовательное чтение видео. Все кадры отдаются по порядку, без пропусков."""

    origin = DataOrigin.VIDEO

    def __init__(self, path: Path) -> None:
        self.path = validate_media_path(path, VIDEO_SUFFIXES)
        self._cap: Any = None
        self._index = 0
        self._fps = 30.0
        self._last_time = -1.0
        self.info: SourceInfo | None = None

    def open(self) -> SourceInfo:
        self.close()
        cap = cv2.VideoCapture(str(self.path))
        if not cap.isOpened():
            cap.release()
            raise VideoSourceError(f"OpenCV не открывает {self.path.name}")
        ok, first = cap.read()
        if not ok or first is None:
            cap.release()
            raise VideoSourceError(f"в {self.path.name} нет читаемых кадров")
        h, w = first.shape[:2]
        if max(h, w) > MAX_SIDE:
            cap.release()
            raise VideoSourceError(f"разрешение {w}x{h} больше допустимого")
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        self._fps = fps if 1.0 <= fps <= 1000.0 else 30.0
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        count = count if count > 0 else 0
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
        codec = "".join(chr((fourcc >> 8 * i) & 0xFF) for i in range(4)).strip("\x00 ")
        self._cap, self._index, self._last_time = cap, 0, -1.0
        self.info = SourceInfo(
            self.path.name, w, h, self._fps, count or None, count / self._fps if count else None, codec
        )
        return self.info

    def read(self) -> VideoFrame | None:
        if self._cap is None:
            raise VideoSourceError("видео не открыто")
        ok, image = self._cap.read()
        if not ok or image is None:
            return None
        nominal = self._index / self._fps
        pos = float(self._cap.get(cv2.CAP_PROP_POS_MSEC)) / 1000.0
        # У записей с переменной частотой верны метки контейнера; если они не растут — номинальный шаг.
        t = pos if pos > self._last_time and abs(pos - nominal) < 2.0 + 0.1 * nominal else nominal
        if t <= self._last_time:
            t = self._last_time + 1.0 / self._fps
        frame = VideoFrame(self._index, t, time.perf_counter(), image)
        self._last_time = t
        self._index += 1
        return frame

    def seek(self, frame_index: int) -> None:
        if self._cap is None:
            raise VideoSourceError("видео не открыто")
        frame_index = max(0, frame_index)
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
        self._index = frame_index
        self._last_time = -1.0

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def read_image(path: Path) -> Image:
    """Чтение изображения через память: cv2.imread в Windows не открывает пути с кириллицей."""
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise VideoSourceError(f"{Path(path).name} не является изображением")
    return np.asarray(image, dtype=np.uint8)


class ImageSource(FrameSource):
    origin = DataOrigin.VIDEO

    def __init__(self, path: Path) -> None:
        self.path = validate_media_path(path, IMAGE_SUFFIXES)
        self._image: Image | None = None

    def open(self) -> SourceInfo:
        image = read_image(self.path)
        self._image = image
        return SourceInfo(self.path.name, image.shape[1], image.shape[0], None, 1, 0.0)

    def read(self) -> VideoFrame | None:
        if self._image is None:
            return None
        image, self._image = self._image, None
        return VideoFrame(0, 0.0, time.perf_counter(), image)

    def close(self) -> None:
        self._image = None


def render_pose(pose: PoseFrame, width: int, height: int) -> Image:
    """Схематичная фигура для синтетических кадров. Намеренно не похожа на съёмку человека."""
    image = np.full((height, width, 3), (32, 24, 16), dtype=np.uint8)
    ground = int(0.95 * height)
    cv2.line(image, (0, ground), (width, ground), (70, 56, 40), 2)

    def px(x: float, y: float) -> tuple[int, int]:
        return round(x * width), round(y * height)

    for a, b in SKELETON_EDGES:
        if a is LM.NOSE:
            continue
        la, lb = pose.landmarks.get(a), pose.landmarks.get(b)
        if la is not None and lb is not None:
            bright = min(la.confidence, lb.confidence)
            color = (int(60 + 100 * bright), int(60 + 90 * bright), int(60 + 70 * bright))
            cv2.line(image, px(la.x, la.y), px(lb.x, lb.y), color, 7, cv2.LINE_AA)
    return image


class PoseSequenceSource(FrameSource):
    """Общая часть источников, в которых поза уже известна."""

    def __init__(self, label: str, *, realtime: bool = False, render: bool = True) -> None:
        self.label = label
        self.realtime = realtime
        self.render = render
        self._iter: Iterator[PoseFrame] | None = None
        self._start = 0.0
        self._index = 0

    def _poses(self) -> Iterator[PoseFrame]:
        raise NotImplementedError

    def _describe(self) -> SourceInfo:
        raise NotImplementedError

    def open(self) -> SourceInfo:
        self._iter, self._index, self._start = self._poses(), 0, time.perf_counter()
        return self._describe()

    def read(self) -> VideoFrame | None:
        if self._iter is None:
            raise VideoSourceError("источник не открыт")
        pose = next(self._iter, None)
        if pose is None:
            return None
        if self.realtime:
            delay = pose.media_time - (time.perf_counter() - self._start)
            if delay > 0:
                time.sleep(min(delay, 1.0))
        image = (
            render_pose(pose, pose.width, pose.height)
            if self.render
            else np.zeros((pose.height, pose.width, 3), dtype=np.uint8)
        )
        frame = VideoFrame(self._index, pose.media_time, time.perf_counter(), image, pose)
        self._index += 1
        return frame

    def close(self) -> None:
        self._iter = None


class SyntheticPoseSource(PoseSequenceSource):
    origin = DataOrigin.SYNTHETIC

    def __init__(self, scenario: Scenario, *, realtime: bool = False, render: bool = True, loops: int = 1) -> None:
        super().__init__(f"Синтетика: {scenario.title}", realtime=realtime, render=render)
        self.scenario = scenario
        self.loops = loops

    def _poses(self) -> Iterator[PoseFrame]:
        shift = self.scenario.duration + 1.0 / self.scenario.fps
        for i in range(self.loops):
            for pose in generate(self.scenario):
                yield replace(pose, media_time=pose.media_time + i * shift) if i else pose

    def _describe(self) -> SourceInfo:
        s = self.scenario
        first = next(generate(s))
        return SourceInfo(self.label, first.width, first.height, s.fps, None, s.duration * self.loops)


class ReplaySource(PoseSequenceSource):
    """Повтор ранее сохранённой последовательности поз (без исходного видео)."""

    origin = DataOrigin.REPLAY

    def __init__(
        self,
        poses: Sequence[PoseFrame],
        label: str = "Повтор записи",
        *,
        realtime: bool = False,
        render: bool = True,
    ) -> None:
        super().__init__(label, realtime=realtime, render=render)
        if not poses:
            raise VideoSourceError("пустая последовательность поз", user_message="В записи нет поз.")
        self._data = list(poses)

    def _poses(self) -> Iterator[PoseFrame]:
        return iter(self._data)

    def _describe(self) -> SourceInfo:
        first, last = self._data[0], self._data[-1]
        span = last.media_time - first.media_time
        fps = (len(self._data) - 1) / span if span > 0 else None
        return SourceInfo(self.label, first.width, first.height, fps, len(self._data), span)
