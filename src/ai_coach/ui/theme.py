"""Design System «Performance Lab»: токены двух тем, шрифт и таблица стилей."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

from ai_coach.infrastructure.logging import get_logger
from ai_coach.infrastructure.paths import resource_path

log = get_logger("theme")


@dataclass(frozen=True, slots=True)
class Tokens:
    name: str
    bg: str
    surface: str
    raised: str
    """Дополнительная поверхность: поля ввода, выделенные строки."""
    line: str
    control: str
    """Граница элемента управления: контраст с фоном не ниже 3:1."""
    text: str
    muted: str
    accent: str
    on_accent: str
    accent_soft: str
    sport: str
    warning: str
    error: str
    canvas: str
    """Фон области видео: тёмный в обеих темах, чтобы не искажать восприятие кадра."""
    left: str
    right: str


DARK = Tokens(
    name="dark",
    bg="#0B1018",
    surface="#121B27",
    raised="#1A2534",
    line="#243246",
    control="#5B6B82",
    text="#F1F5F9",
    muted="#94A3B8",
    accent="#38BDF8",
    on_accent="#06131F",
    accent_soft="#143247",
    sport="#A3E635",
    warning="#FBBF24",
    error="#F87171",
    canvas="#05080D",
    left="#38BDF8",
    right="#FBBF24",
)

LIGHT = Tokens(
    name="light",
    bg="#EEF2F7",
    surface="#FFFFFF",
    raised="#F4F7FB",
    line="#D5DDE8",
    control="#74839A",
    text="#0F1B2D",
    muted="#51607A",
    accent="#0369A1",
    on_accent="#FFFFFF",
    accent_soft="#DCEEFA",
    sport="#3F6C0B",
    warning="#8F4A06",
    error="#B42318",
    canvas="#0B1018",
    left="#0369A1",
    right="#B45309",
)

THEMES = {"dark": DARK, "light": LIGHT}

_current: Tokens = DARK
_scale = 1.0
_family = "Inter"


def tokens() -> Tokens:
    return _current


def px(value: float) -> int:
    """Размер с учётом масштаба интерфейса."""
    return max(1, round(value * _scale))


def relative_luminance(color: str) -> float:
    c = QColor(color)

    def channel(v: float) -> float:
        return float(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)

    return 0.2126 * channel(c.redF()) + 0.7152 * channel(c.greenF()) + 0.0722 * channel(c.blueF())


def contrast(a: str, b: str) -> float:
    """Контраст по формуле WCAG 2."""
    hi, lo = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def load_fonts() -> str:
    """Inter с кириллицей поставляется с приложением. Если файл не читается, берётся системный шрифт."""
    global _family
    for name in ("Inter-Regular.otf", "Inter-SemiBold.otf", "Inter-Bold.otf"):
        if QFontDatabase.addApplicationFont(str(resource_path("fonts", name))) < 0:
            log.warning("шрифт не загружен", extra={"context": {"file": name}})
    available = set(QFontDatabase.families())
    for family in ("Inter", "Segoe UI", "Noto Sans", "DejaVu Sans"):
        if family in available:
            _family = family
            break
    return _family


def font(size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont(_family)
    f.setFamilies([_family, "Segoe UI", "Noto Sans", "DejaVu Sans"])
    f.setPixelSize(px(size))
    f.setWeight(weight)
    return f


def apply_theme(app: QApplication, name: str, scale: float, cache: Path) -> Tokens:
    """``cache`` — каталог, куда пишутся картинки для QSS."""
    from ai_coach.ui.icons import write_qss_icons  # значки зависят от токенов этого модуля

    global _current, _scale
    _current, _scale = THEMES[name], scale
    t = _current
    app.setFont(font(14))
    palette = QPalette()
    role = QPalette.ColorRole
    for r, c in (
        (role.Window, t.bg),
        (role.WindowText, t.text),
        (role.Base, t.raised),
        (role.AlternateBase, t.surface),
        (role.Text, t.text),
        (role.Button, t.raised),
        (role.ButtonText, t.text),
        (role.Highlight, t.accent),
        (role.HighlightedText, t.on_accent),
        (role.ToolTipBase, t.raised),
        (role.ToolTipText, t.text),
        (role.PlaceholderText, t.muted),
        (role.Link, t.accent),
    ):
        palette.setColor(r, QColor(c))
    for r in (role.Text, role.ButtonText, role.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, r, QColor(t.muted))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet(t, write_qss_icons(cache)))
    # Windows назначает этим классам свои шрифты (Tahoma, 8 pt), общий шрифт приложения их не меняет.
    # Первая установка таблицы стилей возвращает системные шрифты, поэтому замена идёт после неё.
    for widget_class in ("QAbstractItemView", "QHeaderView", "QMenu", "QMessageBox", "QToolTip"):
        app.setFont(font(14), widget_class)  # type: ignore[arg-type]  # описание типов PySide6 требует bytes, метод — str
    return t


def stylesheet(t: Tokens, images: dict[str, str]) -> str:
    values = {f.name: getattr(t, f.name) for f in fields(t)}
    sheet = _QSS
    for key, path in images.items():
        sheet = sheet.replace(f"@{key}@", path)
    for key, value in values.items():
        sheet = sheet.replace(f"@{key};", f"{value};").replace(f"@{key} ", f"{value} ")
    for size in range(1, 65):
        sheet = sheet.replace(f"${size}px", f"{px(size)}px")
    return sheet


_QSS = """
QWidget { color: @text; }
QMainWindow, QDialog, #page, #content { background: @bg; }
QScrollArea, #transparent { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QToolTip { background: @raised; color: @text; border: 1px solid @line; padding: $6px; }

#sidebar { background: @surface; border: none; border-right: 1px solid @line; }
#sidebar QLabel#navGroup { color: @muted; font-size: $12px; padding: $12px $12px $4px $12px; }
QPushButton#nav {
  background: transparent; border: 2px solid transparent; border-radius: $8px; text-align: left;
  padding: $7px $10px; color: @muted; font-size: $14px;
}
QPushButton#nav:hover { background: @raised; color: @text; }
QPushButton#nav:checked { background: @accent_soft; color: @text; font-weight: 600; }
QPushButton#nav:focus { border-color: @accent; }

#card { background: @surface; border: 1px solid @line; border-radius: $12px; }
#cardAccent { background: @accent_soft; border: 1px solid @line; border-radius: $12px; }
#strip { background: @raised; border: none; border-radius: $8px; }
#noticeWarning { background: @surface; border: 1px solid @warning; border-radius: $8px; }
#noticeError { background: @surface; border: 1px solid @error; border-radius: $8px; }
#noticeInfo { background: @surface; border: 1px solid @line; border-radius: $8px; }

QLabel#title { font-size: $26px; font-weight: 700; }
QLabel#subtitle { font-size: $14px; color: @muted; }
QLabel#h2 { font-size: $18px; font-weight: 600; }
QLabel#h3 { font-size: $15px; font-weight: 600; }
QLabel#muted { color: @muted; }
QLabel#small { color: @muted; font-size: $12px; }
QLabel#metric { font-size: $28px; font-weight: 700; }
QLabel#counter { font-size: $64px; font-weight: 700; color: @sport; }
QLabel#countdown { font-size: $64px; font-weight: 700; color: @accent; }
QLabel#warning { color: @warning; }
QLabel#error { color: @error; }
QLabel#sport { color: @sport; }

QPushButton {
  background: @raised; border: 1px solid @control; border-radius: $8px;
  padding: $8px $14px; font-size: $14px; min-height: $20px;
}
QPushButton:hover { border-color: @accent; }
QPushButton:pressed { background: @accent_soft; }
QPushButton:focus { border: 2px solid @accent; padding: $7px $13px; }
QPushButton:disabled { color: @muted; border-color: @line; background: transparent; }
QPushButton:checked { background: @accent_soft; border-color: @accent; }
QPushButton#primary { background: @accent; color: @on_accent; border: 2px solid @accent; font-weight: 600; }
QPushButton#primary:hover { background: @text; border-color: @text; color: @bg; }
QPushButton#primary:focus { border-color: @text; }
QPushButton#primary:disabled { background: @raised; color: @muted; border-color: @line; }
QPushButton#danger { color: @error; border-color: @error; }
QPushButton#link { background: transparent; border: 2px solid transparent; color: @accent; padding: $4px $6px; }
QPushButton#link:hover { text-decoration: underline; }
QPushButton#link:focus { border-color: @accent; }
QToolButton { background: transparent; border: 2px solid transparent; border-radius: $6px; padding: $5px; }
QToolButton:hover { background: @raised; }
QToolButton:focus { border-color: @accent; }
QToolButton:checked { background: @accent_soft; }

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit {
  background: @raised; border: 1px solid @control; border-radius: $8px; padding: $6px $10px;
  min-height: $20px; selection-background-color: @accent; selection-color: @on_accent;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QDateEdit:focus { border: 2px solid @accent; padding: $5px $9px; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
  color: @muted; border-color: @line;
}
QComboBox::drop-down { border: none; width: $26px; }
QComboBox::down-arrow { image: url("@chevron@"); width: $12px; height: $12px; }
QComboBox QAbstractItemView {
  background: @surface; border: 1px solid @control; selection-background-color: @accent_soft;
  selection-color: @text; outline: none; padding: $4px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
  border: none; width: $20px; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("@chevronUp@"); width: $10px; height: $10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("@chevron@"); width: $10px; height: $10px; }

QCheckBox { spacing: $10px; padding: $4px; border: 2px solid transparent; border-radius: $6px; }
QCheckBox:focus { border-color: @accent; }
QCheckBox::indicator {
  width: $18px; height: $18px; border: 1px solid @control; border-radius: $5px; background: @raised;
}
QCheckBox::indicator:checked { background: @accent; border-color: @accent; image: url("@check@"); }
QCheckBox::indicator:disabled { border-color: @line; }

QSlider::groove:horizontal { height: $4px; background: @line; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: 2px; }
QSlider::handle:horizontal {
  width: $16px; height: $16px; margin: -$6px 0; border-radius: $8px; background: @accent;
  border: 2px solid @surface;
}
QSlider:focus { border: 1px solid @accent; border-radius: $6px; }

QTableWidget, QListWidget {
  background: @surface; border: 1px solid @line; border-radius: $8px; gridline-color: @line;
  alternate-background-color: @raised; outline: none;
}
QTableWidget::item, QListWidget::item { padding: $6px $8px; border: none; }
QTableWidget::item:selected, QListWidget::item:selected { background: @accent_soft; color: @text; }
QTableWidget:focus, QListWidget:focus { border: 2px solid @accent; }
QHeaderView::section {
  background: @surface; color: @muted; border: none; border-bottom: 1px solid @line;
  padding: $8px; font-size: $12px;
}
QTableCornerButton::section { background: @surface; border: none; }

QProgressBar {
  background: @raised; border: none; border-radius: $4px; height: $8px; max-height: $8px; text-align: center;
}
QProgressBar::chunk { background: @accent; border-radius: $4px; }

QTabWidget::pane { border: none; }
QTabBar { background: transparent; }
QTabBar::tab {
  background: transparent; color: @muted; padding: $8px $12px; border: none;
  border-bottom: 2px solid transparent; font-size: $14px;
}
QTabBar::tab:selected { color: @text; border-bottom-color: @accent; }
QTabBar::tab:hover { color: @text; }
QTabBar::tab:focus { color: @accent; }

QScrollBar:vertical { background: transparent; width: $12px; margin: 0; }
QScrollBar::handle:vertical { background: @control; border-radius: $4px; min-height: $30px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: $12px; margin: 0; }
QScrollBar::handle:horizontal { background: @control; border-radius: $4px; min-width: $30px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
  background: transparent; border: none; width: 0; height: 0;
}
QSplitter::handle { background: transparent; }
#toast { background: @raised; border: 1px solid @control; border-radius: $10px; }
"""
