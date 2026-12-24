"""Сведения об окружении для воспроизводимости. Имени компьютера и пользователя здесь нет."""

from __future__ import annotations

import os
import platform
import sys
from importlib import metadata
from typing import Any

import psutil

from ai_coach import __version__

PACKAGES = (
    "mediapipe",
    "opencv-contrib-python",
    "numpy",
    "PySide6-Essentials",
    "pyqtgraph",
    "pydantic",
    "httpx",
    "ai-edge-litert",
)


def package_versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = None
    return out


def _cpu_name() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:  # noqa: PTH123 — системный файл Linux
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "неизвестно"


def environment() -> dict[str, Any]:
    return {
        "ai_coach": __version__,
        "python": sys.version.split()[0],
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "cpu": _cpu_name(),
        "cpu_count": os.cpu_count(),
        "memory_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "packages": package_versions(),
    }
