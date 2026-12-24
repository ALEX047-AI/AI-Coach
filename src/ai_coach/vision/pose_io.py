"""Компактный JSON-формат последовательности поз (схема ``ai-coach/pose-sequence``, версия 1).

Содержит только координаты точек. Изображений и сведений о личности в файле нет.
"""

from __future__ import annotations

import gzip
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_coach.domain.errors import StorageError, VideoSourceError
from ai_coach.domain.landmarks import LM
from ai_coach.domain.motion import Landmark, PoseFrame
from ai_coach.infrastructure.fileio import MAX_JSON_BYTES, atomic_write, read_json

SCHEMA = "ai-coach/pose-sequence"
VERSION = 1
MAX_FRAMES = 200_000


def poses_to_dict(poses: Sequence[PoseFrame], *, label: str = "", exercise_id: str = "") -> dict[str, Any]:
    first = poses[0] if poses else None
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "label": label,
        "exercise_id": exercise_id,
        "source": first.source if first else "",
        "width": first.width if first else 0,
        "height": first.height if first else 0,
        "frames": [
            {
                "t": round(p.media_time, 4),
                "p": {
                    str(int(k)): [
                        round(v.x, 5),
                        round(v.y, 5),
                        None if v.visibility is None else round(v.confidence, 3),
                    ]
                    for k, v in p.landmarks.items()
                },
            }
            for p in poses
        ],
    }


def poses_from_dict(data: Any) -> tuple[list[PoseFrame], dict[str, Any]]:
    """Проверяет недоверенные данные и восстанавливает позы. Возвращает позы и метаданные."""

    def fail(reason: str) -> VideoSourceError:
        return VideoSourceError(
            f"последовательность поз: {reason}",
            user_message="Файл не является записью поз AI-Coach или повреждён.",
            action="Выберите файл, сохранённый командой экспорта поз.",
        )

    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise fail("неизвестная схема")
    if data.get("version") != VERSION:
        raise fail(f"версия {data.get('version')} не поддерживается")
    frames, width, height = data.get("frames"), data.get("width"), data.get("height")
    if not isinstance(frames, list) or not frames or len(frames) > MAX_FRAMES:
        raise fail("недопустимое число кадров")
    if not (isinstance(width, int) and isinstance(height, int) and 0 < width <= 10000 and 0 < height <= 10000):
        raise fail("недопустимый размер кадра")
    source = str(data.get("source", "replay"))[:60]
    poses: list[PoseFrame] = []
    last = -math.inf
    try:
        for row in frames:
            t = float(row["t"])
            if not math.isfinite(t) or t <= last:
                raise fail("временные метки должны возрастать")
            last = t
            points = {}
            for key, (x, y, vis) in row["p"].items():
                point = Landmark(float(x), float(y), None, None if vis is None else float(vis))
                if not (math.isfinite(point.x) and math.isfinite(point.y)):
                    raise fail("нечисловая координата")
                points[LM(int(key))] = point
            poses.append(PoseFrame(t, points, width, height, source))
    except (KeyError, TypeError, ValueError) as exc:
        raise fail(f"{type(exc).__name__}: {exc}") from exc
    meta = {k: str(data.get(k, ""))[:200] for k in ("label", "exercise_id", "source")}
    return poses, meta


def save_poses(path: Path, poses: Sequence[PoseFrame], *, label: str = "", exercise_id: str = "") -> Path:
    payload = poses_to_dict(poses, label=label, exercise_id=exercise_id)
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    if Path(path).suffix.lower() == ".gz":
        return atomic_write(path, gzip.compress(text.encode(), compresslevel=9, mtime=0))
    return atomic_write(path, text)


def load_poses(path: Path) -> tuple[list[PoseFrame], dict[str, Any]]:
    """Читает запись поз: ``.json`` или сжатую ``.json.gz``."""
    path = Path(path)
    if path.suffix.lower() != ".gz":
        return poses_from_dict(read_json(path))
    try:
        with gzip.open(path) as f:
            raw = f.read(MAX_JSON_BYTES + 1)  # предел защищает от «архивной бомбы»
        if len(raw) > MAX_JSON_BYTES:
            raise ValueError("распакованный файл больше допустимого")
        data = json.loads(raw)
    except (OSError, EOFError, ValueError, RecursionError) as exc:
        raise StorageError(f"{path}: {exc}", user_message="Не удалось прочитать запись поз.") from exc
    return poses_from_dict(data)


def pack_poses(poses: Sequence[PoseFrame]) -> bytes:
    """Сжатый вид для хранения в базе."""
    return gzip.compress(json.dumps(poses_to_dict(poses), separators=(",", ":")).encode(), compresslevel=6)


def unpack_poses(blob: bytes) -> list[PoseFrame]:
    try:
        return poses_from_dict(json.loads(gzip.decompress(blob)))[0]
    except (OSError, ValueError, EOFError) as exc:
        raise StorageError(f"повреждён временной ряд: {exc}") from exc
