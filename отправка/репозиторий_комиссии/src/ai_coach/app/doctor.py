"""Диагностика: состояние окружения, модели, камеры, базы и AI-провайдера."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any

from ai_coach.app.container import Services
from ai_coach.research.environment import environment
from ai_coach.vision.detectors import movenet_available
from ai_coach.vision.models import MODELS, ModelState
from ai_coach.vision.sources import CameraSource


class CheckState(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    state: CheckState
    detail: str
    action: str = ""


def run_checks(services: Services, *, camera: bool = True, ai: bool = False) -> list[Check]:
    """Сетевая проверка AI выполняется только по запросу: без него приложение в сеть не обращается."""
    out: list[Check] = []
    env = environment()
    missing = [k for k, v in env["packages"].items() if v is None and k != "ai-edge-litert"]
    out.append(
        Check(
            "Библиотеки",
            CheckState.ERROR if missing else CheckState.OK,
            "Не установлены: " + ", ".join(missing) if missing else "Все обязательные библиотеки установлены.",
            "Переустановите приложение." if missing else "",
        )
    )
    selected = services.settings.current.model.variant
    state = services.models.state(selected) if selected in MODELS else ModelState.MISSING
    out.append(
        Check(
            "Модель распознавания",
            CheckState.OK if state is ModelState.READY else CheckState.ERROR,
            f"{MODELS[selected].title if selected in MODELS else selected}: {state.label.lower()}.",
            "" if state is ModelState.READY else "Загрузите модель: «Настройки → Модели».",
        )
    )
    out.append(
        Check(
            "MoveNet",
            CheckState.OK if movenet_available() else CheckState.SKIPPED,
            "Среда выполнения установлена."
            if movenet_available()
            else "Дополнение не установлено. Оно нужно только для сравнения моделей.",
        )
    )
    if camera:
        found = CameraSource.discover()
        out.append(
            Check(
                "Камера",
                CheckState.OK if found else CheckState.WARNING,
                f"Найдены камеры: {', '.join(map(str, found))}." if found else "Камеры не найдены.",
                "" if found else "Подключите камеру или работайте с видеофайлами.",
            )
        )
    stats = services.repo.storage_stats()
    out.append(
        Check(
            "База данных",
            CheckState.OK,
            f"Схема версии {services.db.version}, сеансов: {stats['sessions']}, "
            f"размер {stats['database_bytes'] / 1024**2:.1f} МБ.",
        )
    )
    s = services.settings.current
    if not s.ai_enabled:
        out.append(
            Check("AI-провайдер", CheckState.SKIPPED, "Внешние модели выключены, работает локальный помощник.")
        )
    elif ai:
        status = services.coach.check()
        out.append(Check("AI-провайдер", CheckState.OK if status.ok else CheckState.WARNING, status.message))
    else:
        out.append(Check("AI-провайдер", CheckState.SKIPPED, f"Выбран {s.ai_provider.value}, связь не проверялась."))
    return out


def report(services: Services, *, camera: bool = True, ai: bool = False) -> dict[str, Any]:
    return {
        "environment": environment(),
        "data_directory": str(services.paths.root),
        "checks": [asdict(c) for c in run_checks(services, camera=camera, ai=ai)],
    }
