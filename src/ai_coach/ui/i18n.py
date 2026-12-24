"""Локализация. Ключом служит русская строка, английский перевод лежит в ``resources/i18n/en.json``."""

from __future__ import annotations

import json
import re
from datetime import datetime

from ai_coach.infrastructure.logging import get_logger
from ai_coach.infrastructure.paths import resource_path

log = get_logger("i18n")
LANGUAGES = {"ru": "Русский", "en": "English"}

_language = "ru"
_table: dict[str, str] = {}
_patterns: list[tuple[re.Pattern[str], str]] = []


def set_language(code: str) -> None:
    global _language, _table, _patterns
    _language, _table, _patterns = code, {}, []
    if code == "ru":
        return
    try:
        _table = json.loads(resource_path("i18n", f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.exception("перевод не загружен, интерфейс останется на русском")
        _language = "ru"
        return
    for source, target in _table.items():
        if "{}" in source:
            _patterns.append((re.compile(re.escape(source).replace(r"\{\}", "(.+?)"), re.DOTALL), target))


def language() -> str:
    return _language


def tr(text: str) -> str:
    """Перевод строки. Непереведённая строка остаётся русской: это заметно и не ломает экран.

    Сообщения ядра приходят уже с подставленными значениями, для них в таблице лежат шаблоны
    с ``{}``: значения вынимаются, переводятся сами и встают в перевод.
    """
    if text in _table or not _table:
        return _table.get(text, text)
    for pattern, target in _patterns:
        if found := pattern.fullmatch(text):
            return target.format(*[_table.get(g, g) for g in found.groups()])
    return text


def date_text(value: datetime, *, time: bool = True) -> str:
    local = value.astimezone()
    if _language == "ru":
        return local.strftime("%d.%m.%Y %H:%M" if time else "%d.%m.%Y")
    return local.strftime("%Y-%m-%d %H:%M" if time else "%Y-%m-%d")


def duration_text(seconds: float) -> str:
    total = round(seconds)
    h, m, s = total // 3600, total % 3600 // 60, total % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def plural(n: int, one: str, few: str, many: str) -> str:
    """Число с существительным: русские формы передаются явно, каждая переводится отдельно."""
    if _language != "ru":
        return f"{n} {tr(one if n == 1 else many)}"
    d, h = n % 10, n % 100
    word = one if d == 1 and h != 11 else few if 2 <= d <= 4 and not 12 <= h <= 14 else many
    return f"{n} {word}"


def camera_name(index: int) -> str:
    """Имя камеры для человека: счёт с единицы, первая камера обычно единственная."""
    return tr("Основная камера") if index == 0 else f"{tr('Камера')} {index + 1}"
