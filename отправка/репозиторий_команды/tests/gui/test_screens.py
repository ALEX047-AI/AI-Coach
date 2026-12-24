"""Каждый экран открывается, кнопки что-то делают, тексты переведены, темы контрастны."""

import ast
import json
import re

import pytest
from PySide6.QtCore import SIGNAL, Qt
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel, QLineEdit, QWidget

from ai_coach.domain.models import ApplicationSettings
from ai_coach.infrastructure.paths import resource_path
from ai_coach.ui import theme
from ai_coach.ui.i18n import plural, set_language, tr
from ai_coach.ui.main_window import SCREENS
from tests.conftest import ROOT

SRC = ROOT / "src" / "ai_coach"
CYRILLIC = re.compile("[А-Яа-яЁё]")


def texts(w):
    return [x.text() for x in w.findChildren(QLabel) if x.isVisibleTo(w)]


@pytest.mark.parametrize("page", list(SCREENS))
def test_screen_opens_and_every_button_is_connected(window, qtbot, page, monkeypatch):
    assert window.navigate(page)
    screen = window.screens[page]
    qtbot.waitUntil(lambda: not screen.busy(), timeout=20000)
    assert window.current == page and screen.isVisible() and texts(screen)
    for b in screen.findChildren(QAbstractButton):
        if type(b).__name__ in ("QTableCornerButton", "QAbstractButton") or b.objectName() == "qt_spinbox":
            continue
        wired = b.receivers(SIGNAL("clicked(bool)")) + b.receivers(SIGNAL("toggled(bool)"))
        assert wired > 0 or getattr(b, "menu", lambda: None)() is not None or b.isCheckable(), (
            f"{page}: кнопка «{b.text()}» без действия"
        )


@pytest.mark.parametrize("page", list(SCREENS))
def test_controls_have_names_for_screen_reader(window, qtbot, page):
    window.navigate(page)
    screen = window.screens[page]
    qtbot.waitUntil(lambda: not screen.busy(), timeout=20000)
    for w in screen.findChildren(QWidget):
        if isinstance(w, QAbstractButton) and type(w).__name__ not in ("QAbstractButton", "QTableCornerButton"):
            if w.parent().__class__.__name__ in ("QTabBar",):
                continue
            assert w.text() or w.accessibleName() or w.toolTip(), f"{page}: {w}"
        if isinstance(w, QComboBox):
            assert w.accessibleName(), f"{page}: список без имени"
        if isinstance(w, QLineEdit) and not w.isReadOnly() and w.objectName() != "qt_spinbox_lineedit":
            assert w.accessibleName() or w.placeholderText(), f"{page}: поле без имени"


def test_keyboard_navigation(window, qtbot):
    # Без оконного менеджера QShortcut требует активного окна, поэтому проверяются и фокус, и сами сочетания.
    window.activateWindow()
    qtbot.keyClick(window, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: window.current == "exercises", timeout=2000)
    qtbot.keyClick(window, Qt.Key.Key_F1)
    qtbot.waitUntil(lambda: window.current == "help", timeout=2000)


@pytest.mark.parametrize("name", ["dark", "light"])
def test_text_contrast(name):
    t = theme.DARK if name == "dark" else theme.LIGHT
    for bg in (t.bg, t.surface):
        assert theme.contrast(t.text, bg) >= 7
        assert theme.contrast(t.muted, bg) >= 4.5
        for c in (t.accent, t.error, t.sport, t.warning):
            assert theme.contrast(c, bg) >= 4.5 if name == "light" else theme.contrast(c, bg) >= 3
    assert theme.contrast(t.on_accent, t.accent) >= 4.5


@pytest.mark.parametrize(
    ("language", "theme_name", "scale"), [("en", "light", 1.0), ("en", "dark", 1.4), ("ru", "light", 0.8)]
)
def test_language_theme_and_scale_apply(window, qtbot, language, theme_name, scale):
    window.services.settings.update(language=language, theme=theme_name, ui_scale=scale)
    window.rebuild_later()
    qtbot.wait(50)
    for page in ("dashboard", "live", "exercise", "workouts", "motion", "history", "help", "settings"):
        window.navigate(page)
        if language == "en":
            left = [x for x in texts(window.screens[page]) if CYRILLIC.search(x)]
            assert not left, f"{page}: {left}"
    assert window.nav["dashboard"].text() == ("Home" if language == "en" else "Главная")


def test_every_interface_string_is_translated():
    table = json.loads(resource_path("i18n", "en.json").read_text(encoding="utf-8"))
    missing = set()
    for f in (SRC / "ui").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("tr", "plural"):
                for a in n.args:
                    missing |= {
                        c.value
                        for c in ast.walk(a)
                        if isinstance(c, ast.Constant) and isinstance(c.value, str) and CYRILLIC.search(c.value)
                    }
    missing -= set(table)
    assert not missing
    assert not [k for k, v in table.items() if CYRILLIC.search(v) or k.count("{}") != v.count("{}")]


def test_translation_templates():
    set_language("en")
    try:
        assert tr("Модель «MediaPipe» не загружена.") == "Model “MediaPipe” is not downloaded."
        assert plural(1, "сеанс", "сеанса", "сеансов") == "1 session"
        assert tr("неизвестная строка") == "неизвестная строка"
    finally:
        set_language("ru")
    assert [plural(n, "сеанс", "сеанса", "сеансов") for n in (1, 3, 5, 11, 21)] == [
        "1 сеанс",
        "3 сеанса",
        "5 сеансов",
        "11 сеансов",
        "21 сеанс",
    ]


def test_every_setting_is_used_outside_settings_screen():
    """Настройка, которую читает только экран настроек, ни на что не влияет."""
    code = "\n".join(
        f.read_text(encoding="utf-8")
        for f in SRC.rglob("*.py")
        if f.name not in ("settings.py", "models.py") or f.parent.name == "vision"
    )
    unused = [name for name in ApplicationSettings.model_fields if not re.search(rf"\b{name}\b", code)]
    # Голос проверяет предупреждение прямо на экране, журнал настраивает контейнер.
    assert unused == []


def test_no_unfinished_interface_texts():
    code = "\n".join(f.read_text(encoding="utf-8") for f in SRC.rglob("*.py"))
    for bad in ("Coming Soon", "TODO", "FIXME", "Lorem ipsum", "в разработке", "Скоро появится"):
        assert bad.lower() not in code.lower(), bad


def test_system_fonts_of_tables_and_menus_are_replaced(qapp, window, tmp_path):
    """Windows задаёт таблицам и меню собственный мелкий шрифт, который не следует масштабу."""
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from ai_coach.ui.theme import apply_theme

    classes = ("QAbstractItemView", "QMenu", "QMessageBox")
    for name in classes:
        QApplication.setFont(QFont("Tahoma", 8), name)
    apply_theme(qapp, "dark", 1.0, tmp_path)
    for name in classes:
        assert QApplication.font(name).family() == QApplication.font().family()
        assert QApplication.font(name).pixelSize() == QApplication.font().pixelSize()


def test_grid_does_not_leave_a_lonely_card():
    from ai_coach.ui.components.basic import balanced_columns

    assert [balanced_columns(n, 3) for n in (1, 2, 3, 4, 5, 7)] == [1, 2, 3, 2, 3, 2]
    assert balanced_columns(12, 4) == 4 and balanced_columns(4, 1) == 1


def test_technical_thresholds_are_folded(window):
    window.navigate("exercise", exercise_id="squat")
    s = window.screens["exercise"]
    assert not s.advanced.content.isVisibleTo(s)
    s.advanced.toggle.click()
    assert s.advanced.content.isVisibleTo(s)


def test_cameras_are_numbered_for_people():
    from ai_coach.ui.i18n import camera_name

    set_language("ru")
    assert [camera_name(i) for i in (0, 1)] == ["Основная камера", "Камера 2"]
