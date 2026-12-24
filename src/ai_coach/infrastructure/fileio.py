"""Безопасная работа с файлами: атомарная запись, ограничение размера, безопасные имена."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai_coach.domain.errors import AICoachError, ExportError, StorageError

MAX_JSON_BYTES = 50 * 1024 * 1024
_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_filename(name: str, default: str = "file") -> str:
    """Имя файла без разделителей пути, управляющих символов и зарезервированных имён Windows."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    if not cleaned or set(cleaned) <= {"_", "."}:
        cleaned = default
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned[:120]


def atomic_write(path: Path, data: str | bytes, *, error: type[AICoachError] = ExportError) -> Path:
    """Пишет во временный файл рядом и переименовывает: прерванная запись не портит старый файл."""
    path = Path(path)
    raw = data.encode("utf-8") if isinstance(data, str) else data
    tmp = ""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        Path(tmp).replace(path)
    except OSError as exc:
        if tmp:
            Path(tmp).unlink(missing_ok=True)
        raise error(f"запись {path}: {exc}", context={"path": str(path)}) from exc
    return path


def read_json(path: Path, *, max_bytes: int = MAX_JSON_BYTES) -> Any:
    """Читает JSON с ограничением размера. Содержимое считается недоверенным и проверяется дальше."""
    path = Path(path)
    try:
        size = path.stat().st_size
        if size > max_bytes:
            raise StorageError(
                f"{path}: {size} байт больше предела {max_bytes}",
                user_message=f"Файл слишком большой: предел {max_bytes // 1024 // 1024} МБ.",
                action="Выберите файл меньшего размера.",
            )
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise StorageError(
            f"{path}: некорректный JSON: {exc}",
            user_message="Файл повреждён или имеет другой формат.",
            action="Выберите файл, экспортированный из AI-Coach.",
        ) from exc
    except OSError as exc:
        raise StorageError(f"чтение {path}: {exc}", user_message="Не удалось открыть файл.") from exc


def sha256_file(path: Path, progress: Callable[[int], None] | None = None) -> str:
    h = hashlib.sha256()
    done = 0
    with Path(path).open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done)
    return h.hexdigest()
