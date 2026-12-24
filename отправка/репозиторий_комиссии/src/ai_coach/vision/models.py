"""Model Manager: реестр моделей, загрузка с проверкой целостности, локальный кэш."""

from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import httpx

from ai_coach.domain.errors import ModelError, OperationCancelled
from ai_coach.infrastructure.fileio import sha256_file
from ai_coach.infrastructure.logging import get_logger

log = get_logger("models")
Progress = Callable[[int, int], None]
Cancelled = Callable[[], bool]

_MP = "https://storage.googleapis.com/mediapipe-models/pose_landmarker"
_MP_CARD = "https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker"


@dataclass(frozen=True, slots=True)
class ModelSpec:
    id: str
    title: str
    detector: str
    version: str
    filename: str
    url: str
    sha256: str
    size: int
    license: str
    homepage: str
    keypoints: int


# Официальные источники не публикуют SHA-256. Суммы ниже вычислены при первой загрузке с
# официальных адресов и закреплены в коде: любое расхождение с ними блокирует модель.
MODELS: dict[str, ModelSpec] = {
    m.id: m
    for m in (
        ModelSpec(
            "pose_landmarker_lite",
            "MediaPipe Pose Landmarker Lite",
            "mediapipe",
            "float16/1",
            "pose_landmarker_lite.task",
            f"{_MP}/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
            "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
            5777746,
            "Apache-2.0",
            _MP_CARD,
            33,
        ),
        ModelSpec(
            "pose_landmarker_full",
            "MediaPipe Pose Landmarker Full",
            "mediapipe",
            "float16/1",
            "pose_landmarker_full.task",
            f"{_MP}/pose_landmarker_full/float16/1/pose_landmarker_full.task",
            "5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1",
            9398198,
            "Apache-2.0",
            _MP_CARD,
            33,
        ),
        ModelSpec(
            "pose_landmarker_heavy",
            "MediaPipe Pose Landmarker Heavy",
            "mediapipe",
            "float16/1",
            "pose_landmarker_heavy.task",
            f"{_MP}/pose_landmarker_heavy/float16/1/pose_landmarker_heavy.task",
            "64437af838a65d18e5ba7a0d39b465540069bc8aae8308de3e318aad31fcbc7b",
            30664242,
            "Apache-2.0",
            _MP_CARD,
            33,
        ),
        ModelSpec(
            "movenet_lightning",
            "MoveNet SinglePose Lightning",
            "movenet",
            "tflite float16 v4",
            "movenet_singlepose_lightning_f16.tflite",
            "https://tfhub.dev/google/lite-model/movenet/singlepose/lightning/tflite/float16/4?lite-format=tflite",
            "0fac2226112d0371903ca86e3853cec24ef603a0b2f96f589b180f0ebdd135ab",
            4758512,
            "Apache-2.0",
            "https://www.kaggle.com/models/google/movenet",
            17,
        ),
    )
}


class ModelState(StrEnum):
    READY = "ready"
    MISSING = "missing"
    CORRUPTED = "corrupted"

    @property
    def label(self) -> str:
        return {"ready": "Готова", "missing": "Не загружена", "corrupted": "Повреждена"}[self.value]


class ModelManager:
    def __init__(self, directory: Path, *, client_factory: Callable[[], httpx.Client] | None = None) -> None:
        self.directory = directory
        self._client = client_factory or (lambda: httpx.Client(follow_redirects=True, timeout=30.0))
        self._verified: dict[str, tuple[int, int]] = {}

    @staticmethod
    def spec(model_id: str) -> ModelSpec:
        try:
            return MODELS[model_id]
        except KeyError:
            raise ModelError(
                f"неизвестная модель {model_id}", user_message=f"Модель «{model_id}» не найдена в реестре."
            ) from None

    def path(self, model_id: str) -> Path:
        return self.directory / self.spec(model_id).filename

    def state(self, model_id: str) -> ModelState:
        """Проверяет размер и SHA-256. Результат кэшируется, пока файл не изменился."""
        spec, path = self.spec(model_id), self.path(model_id)
        if not path.is_file():
            return ModelState.MISSING
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        if self._verified.get(model_id) == key:
            return ModelState.READY
        if stat.st_size != spec.size or sha256_file(path) != spec.sha256:
            return ModelState.CORRUPTED
        self._verified[model_id] = key
        return ModelState.READY

    def require(self, model_id: str) -> Path:
        state = self.state(model_id)
        if state is ModelState.MISSING:
            raise ModelError(
                f"модель {model_id} не загружена",
                code="AIC-MDL-MISSING",
                context={"model": model_id},
                user_message=f"Модель «{self.spec(model_id).title}» не загружена.",
            )
        if state is ModelState.CORRUPTED:
            raise ModelError(
                f"модель {model_id}: контрольная сумма не совпадает",
                code="AIC-MDL-CORRUPT",
                context={"model": model_id},
                user_message="Файл модели повреждён.",
                action="Загрузите модель заново в «Настройки → Модели».",
            )
        return self.path(model_id)

    def download(
        self, model_id: str, *, progress: Progress | None = None, cancelled: Cancelled | None = None
    ) -> Path:
        """Загрузка с официального адреса. Вызывается только по явному действию пользователя."""
        spec, target = self.spec(model_id), self.path(model_id)
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self.directory, prefix=".download-")
        tmp = Path(tmp_name)
        digest, done = hashlib.sha256(), 0
        try:
            with os.fdopen(fd, "wb") as out, self._client() as client, client.stream("GET", spec.url) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes(1 << 16):
                    if cancelled and cancelled():
                        raise OperationCancelled("загрузка модели отменена")
                    done += len(chunk)
                    if done > spec.size:
                        raise ModelError(f"{model_id}: сервер прислал больше {spec.size} байт")
                    out.write(chunk)
                    digest.update(chunk)
                    if progress:
                        progress(done, spec.size)
            if digest.hexdigest() != spec.sha256:
                raise ModelError(
                    f"{model_id}: SHA-256 загруженного файла не совпадает",
                    code="AIC-MDL-CORRUPT",
                    user_message="Загруженный файл не прошёл проверку целостности и удалён.",
                    action="Повторите загрузку позже.",
                )
            tmp.replace(target)
        except (httpx.HTTPError, OSError) as exc:
            raise ModelError(
                f"загрузка {model_id}: {type(exc).__name__}: {exc}",
                user_message="Не удалось загрузить модель.",
                action="Проверьте подключение к интернету и свободное место на диске.",
            ) from exc
        finally:
            tmp.unlink(missing_ok=True)
        log.info("модель загружена", extra={"context": {"model": model_id, "bytes": done}})
        return target

    def remove(self, model_id: str) -> None:
        self.path(model_id).unlink(missing_ok=True)
        self._verified.pop(model_id, None)
