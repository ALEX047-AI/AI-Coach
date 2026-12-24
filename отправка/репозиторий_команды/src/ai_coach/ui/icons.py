"""Собственный набор векторных значков: линии 24×24, цвет берётся из темы."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ai_coach.ui.theme import px, tokens

PATHS: dict[str, str] = {
    "home": '<path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"/>',
    "live": '<circle cx="12" cy="12" r="3"/><path d="M6.5 17.5a7.8 7.8 0 0 1 0-11M17.5 6.5a7.8 7.8 0 0 1 0 11"/>',
    "body": '<circle cx="12" cy="4.8" r="1.8"/><path d="M12 7v6.5M12 13.5 8.5 20M12 13.5l3.5 6.5M6.5 10h11"/>',
    "plan": '<path d="M8 6.5h12M8 12h12M8 17.5h12"/><path d="m3.5 6.5.9.9 1.6-1.8M3.5 12l.9.9L6 11.1M4 17.5h1.5"/>',
    "film": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="m10.5 9.5 4 2.5-4 2.5z"/>',
    "history": '<path d="M4.2 12a7.8 7.8 0 1 0 2.5-5.7L4.2 8.5"/><path d="M4 4.5v4h4M12 8v4.3l2.8 1.7"/>',
    "chart": '<path d="M4 4v15a1 1 0 0 0 1 1h15"/><path d="m7.5 14.5 3.7-4.2 3 2.7 4.8-6"/>',
    "chat": '<path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 16h-7l-4.5 4v-4H5a1.5 1.5 0 0 1-1.5-1.5v-8A1.5 1.5 0 0 1 5 5z"/><path d="M8 9h8M8 12h5"/>',
    "lab": '<path d="M9.5 4h5M10.5 4v5.5L5.3 18a1.4 1.4 0 0 0 1.2 2h11a1.4 1.4 0 0 0 1.2-2l-5.2-8.5V4"/><path d="M8 15h8"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "pulse": '<path d="M3 12h4l2.5-6 4.5 12 2.5-6H21"/>',
    "help": '<circle cx="12" cy="12" r="8.5"/><path d="M9.7 9.6a2.4 2.4 0 1 1 3.3 2.3c-.7.3-1 .8-1 1.6M12 16.5v.1"/>',
    "play": '<path d="M7.5 5.2v13.6L18.5 12z"/>',
    "pause": '<path d="M8.5 5.5v13M15.5 5.5v13"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5"/>',
    "back": '<path d="M14.5 6 8.5 12l6 6"/>',
    "forward": '<path d="m9.5 6 6 6-6 6"/>',
    "prev_frame": '<path d="M16.5 6 9.5 12l7 6zM7 6v12"/>',
    "next_frame": '<path d="m7.5 6 7 6-7 6zM17 6v12"/>',
    "up": '<path d="m6 14.5 6-6 6 6"/>',
    "down": '<path d="m6 9.5 6 6 6-6"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "trash": '<path d="M5 7h14M9.5 7V4.5h5V7M7 7l.8 12.5h8.4L17 7M10.2 10.5v5.5M13.8 10.5v5.5"/>',
    "edit": '<path d="M5 19l.8-3.8L16 5l3 3L8.8 18.2zM14 7l3 3"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
    "folder": '<path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2.5h8A1.5 1.5 0 0 1 20.5 9.5V17a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 17z"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "warning": '<path d="M12 4.5 21 19.5H3zM12 10v4.5M12 17v.1"/>',
    "error": '<circle cx="12" cy="12" r="8.5"/><path d="m9 9 6 6M15 9l-6 6"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.7v.1"/>',
    "camera": '<rect x="3" y="6.5" width="12.5" height="11" rx="2"/><path d="m15.5 11 5.5-3v8l-5.5-3z"/>',
    "camera_off": '<path d="M9 6.5h4.5a2 2 0 0 1 2 2V11l5.5-3v8M15 17.5H5a2 2 0 0 1-2-2v-7a2 2 0 0 1 1.5-1.9M4 4l16 16"/>',
    "record": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5" fill="currentColor"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="m15.5 15.5 4.5 4.5"/>',
    "refresh": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3l2.2 2.1"/><path d="M19.5 4.5v4.3h-4.3"/>',
    "close": '<path d="m6.5 6.5 11 11M17.5 6.5l-11 11"/>',
    "send": '<path d="M4.5 5 20 12 4.5 19l2-7zM6.5 12H13"/>',
    "timer": '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4.3l2.5 1.5M9.5 3h5"/>',
    "flag": '<path d="M6 20.5V4.5h11l-2 4 2 4H6"/>',
    "compare": '<path d="M4 16c3 0 3-9 7-9s4 9 9 9"/><path d="M4 18.5c4 0 5-7 8.5-7s3.5 7 7.5 7" stroke-dasharray="2 2.5"/>',
    "volume": '<path d="M4.5 9.5v5H8l4.5 4V5.5L8 9.5zM16 9a4.3 4.3 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/>',
    "mute": '<path d="M4.5 9.5v5H8l4.5 4V5.5L8 9.5zM16 9.5l5 5M21 9.5l-5 5"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M15.5 8.5V6A1.5 1.5 0 0 0 14 4.5H6A1.5 1.5 0 0 0 4.5 6v8A1.5 1.5 0 0 0 6 15.5h2.5"/>',
}

LOGO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<rect width="64" height="64" rx="15" fill="#0B1018"/>'
    '<path d="M15 47 27 34 24 20" fill="none" stroke="#F1F5F9" stroke-width="5.5" stroke-linecap="round" '
    'stroke-linejoin="round"/>'
    '<path d="M27 34 47 38" fill="none" stroke="#38BDF8" stroke-width="5.5" stroke-linecap="round"/>'
    '<path d="M37.8 36.2A11 11 0 0 0 25.4 24" fill="none" stroke="#A3E635" stroke-width="3" '
    'stroke-linecap="round"/>'
    '<circle cx="27" cy="34" r="5" fill="#A3E635"/><circle cx="24" cy="18" r="4" fill="#F1F5F9"/>'
    '<circle cx="48" cy="38" r="4" fill="#38BDF8"/><circle cx="15" cy="47" r="4" fill="#F1F5F9"/></svg>'
)
"""Логотип: сустав, два сегмента и дуга измеряемого угла."""


def svg(name: str, color: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" color="{color}">{PATHS[name]}</svg>'
    ).replace("currentColor", color)


def render(source: str, size: int, ratio: float = 2.0) -> QPixmap:
    pixmap = QPixmap(QSize(round(size * ratio), round(size * ratio)))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(source.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def icon(name: str, color: str | None = None, *, active: str | None = None) -> QIcon:
    t = tokens()
    out = QIcon(render(svg(name, color or t.text), px(20)))
    out.addPixmap(render(svg(name, QColor(t.muted).name()), px(20)), QIcon.Mode.Disabled)
    if active:
        out.addPixmap(render(svg(name, active), px(20)), QIcon.Mode.Normal, QIcon.State.On)
    return out


def logo_pixmap(size: int) -> QPixmap:
    return render(LOGO, size)


def write_qss_icons(folder: Path) -> dict[str, str]:
    """QSS умеет брать картинки только из файлов: стрелки и галочка пишутся в каталог данных."""
    t = tokens()
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, name, color in (
        ("chevron", "down", t.muted),
        ("chevronUp", "up", t.muted),
        ("check", "check", t.on_accent),
    ):
        path = folder / f"{key}-{t.name}.png"
        render(svg(name, color), 24, 1.0).save(str(path))
        out[key] = path.as_posix()
    return out
