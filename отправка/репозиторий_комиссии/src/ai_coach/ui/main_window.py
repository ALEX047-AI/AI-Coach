"""Главное окно: навигация, экраны, уведомления, пересборка при смене языка и темы."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from ai_coach import APP_NAME, __version__
from ai_coach.app.container import Services
from ai_coach.infrastructure.logging import get_logger
from ai_coach.ui.components.basic import LoadingState, Notice, ToastNotification, hbox, label, vbox
from ai_coach.ui.i18n import set_language, tr
from ai_coach.ui.icons import icon, logo_pixmap
from ai_coach.ui.screens.analytics import AnalyticsScreen
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.coach import CoachScreen
from ai_coach.ui.screens.dashboard import DashboardScreen
from ai_coach.ui.screens.diagnostics import DiagnosticsScreen
from ai_coach.ui.screens.exercises import ExerciseScreen, ExercisesScreen
from ai_coach.ui.screens.help import HelpScreen
from ai_coach.ui.screens.history import HistoryScreen, ReportScreen
from ai_coach.ui.screens.lab import LabScreen
from ai_coach.ui.screens.live import LiveScreen
from ai_coach.ui.screens.motion import MotionScreen
from ai_coach.ui.screens.onboarding import OnboardingScreen
from ai_coach.ui.screens.settings import SettingsScreen
from ai_coach.ui.screens.workouts import PlanEditorScreen, WorkoutsScreen
from ai_coach.ui.theme import apply_theme, px, tokens
from ai_coach.ui.workers import Task, single_shot

log = get_logger("ui")

SCREENS: dict[str, type[Screen]] = {
    "dashboard": DashboardScreen,
    "live": LiveScreen,
    "exercises": ExercisesScreen,
    "exercise": ExerciseScreen,
    "workouts": WorkoutsScreen,
    "plan_editor": PlanEditorScreen,
    "motion": MotionScreen,
    "history": HistoryScreen,
    "report": ReportScreen,
    "analytics": AnalyticsScreen,
    "coach": CoachScreen,
    "lab": LabScreen,
    "settings": SettingsScreen,
    "diagnostics": DiagnosticsScreen,
    "help": HelpScreen,
}
NAV: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "Тренировка",
        (
            ("dashboard", "Главная", "home"),
            ("live", "Живая тренировка", "live"),
            ("exercises", "Упражнения", "body"),
            ("workouts", "Программы", "plan"),
        ),
    ),
    (
        "Анализ",
        (
            ("motion", "Разбор видео", "film"),
            ("history", "История", "history"),
            ("analytics", "Аналитика", "chart"),
            ("coach", "Помощник", "chat"),
            ("lab", "Исследования", "lab"),
        ),
    ),
    (
        "",
        (
            ("settings", "Настройки", "settings"),
            ("diagnostics", "Диагностика", "pulse"),
            ("help", "Справка", "help"),
        ),
    ),
)
PARENT = {"exercise": "exercises", "plan_editor": "workouts", "report": "history"}


class NavigationItem(QPushButton):
    def __init__(self, key: str, text: str, ico: str) -> None:
        super().__init__(text)
        t = tokens()
        self.key = key
        self.setObjectName("nav")
        self.setCheckable(True)
        self.setIcon(icon(ico, t.muted, active=t.accent))
        self.setIconSize(QSize(px(20), px(20)))
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class ProgressDialog(QDialog):
    def __init__(self, parent: QWidget, title: str, on_cancel: Callable[[], Any]) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self._cancel = on_cancel
        self.loading = LoadingState(title, on_cancel)
        self.setLayout(vbox(self.loading, margins=8))
        self.setMinimumWidth(px(440))

    def reject(self) -> None:
        self._cancel()


class MainWindow(QMainWindow):
    def __init__(self, services: Services) -> None:
        super().__init__()
        self.services = services
        self.setWindowIcon(QIcon(logo_pixmap(128)))
        self.setWindowTitle(APP_NAME)
        self.screens: dict[str, Screen] = {}
        self.current = ""
        self._params: dict[str, Any] = {}
        self._rebuild_timer: Any = None
        self._build()
        screen = self.screen()  # None, если Windows не сообщает ни об одном мониторе (удалённый сеанс без экрана)
        area = screen.availableSize() if screen else QSize(1366, 768)
        self.setMinimumSize(min(px(1080), area.width()), min(px(660), area.height()))
        self.resize(min(px(1360), area.width()), min(px(860), area.height()))
        for i, (key, _t, _i) in enumerate([x for _g, items in NAV for x in items][:9], 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self).activated.connect(lambda k=key: self.navigate(k))
        QShortcut(QKeySequence("F1"), self).activated.connect(lambda: self.navigate("help"))
        if services.settings.current.onboarding_done:
            self.navigate("dashboard")
        else:
            self.show_onboarding()

    # --- Сборка ---
    def _build(self) -> None:
        s = self.services.settings.current
        set_language(s.language)
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        apply_theme(app, s.theme, s.ui_scale, self.services.paths.root / "cache")
        root = QWidget()
        root.setObjectName("page")
        self.sidebar = self._sidebar()
        self.stack = QStackedWidget()
        self.banner = vbox(spacing=8, margins=0)
        right = vbox(self.banner, self.stack, spacing=0)
        right.setStretch(1, 1)
        layout: QHBoxLayout = hbox(self.sidebar, right, spacing=0)
        layout.setStretch(1, 1)
        root.setLayout(layout)
        self.setCentralWidget(root)
        warnings, self.services.startup_warnings = self.services.startup_warnings, []
        for text in warnings:
            self.banner.addWidget(Notice("warning", tr(text)))

    def _sidebar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("sidebar")
        frame.setFixedWidth(px(228))
        logo = label()
        logo.setPixmap(logo_pixmap(px(34)))
        head = hbox(logo, vbox(label(APP_NAME, "h3"), label(__version__, "small"), spacing=0), None, spacing=10)
        head.setContentsMargins(px(10), px(6), 0, px(8))
        box = vbox(head, spacing=2, margins=(10, 12, 10, 12))
        self.nav: dict[str, NavigationItem] = {}
        self.group = QButtonGroup(self)
        for title, items in NAV:
            if title:
                box.addWidget(label(tr(title), "navGroup"))
            else:
                box.addStretch(1)
            for key, text, ico in items:
                item = NavigationItem(key, tr(text), ico)
                item.clicked.connect(lambda _c=False, k=key: self._nav_click(k))
                self.nav[key] = item
                self.group.addButton(item)
                box.addWidget(item)
        frame.setLayout(box)
        return frame

    def _nav_click(self, key: str) -> None:
        if not self.navigate(key):
            self._mark_nav(self.current)

    def _mark_nav(self, page: str) -> None:
        item = self.nav.get(PARENT.get(page, page))
        if item is not None:
            item.setChecked(True)

    # --- Навигация ---
    def navigate(self, page: str, **params: Any) -> bool:
        old = self.screens.get(self.current)
        if old is not None and self.current != page and not old.leave():
            return False
        screen = self.screens.get(page)
        if screen is None:
            screen = SCREENS[page](self)
            self.screens[page] = screen
            self.stack.addWidget(screen)
        self.sidebar.show()
        self.current, self._params = page, params
        self._mark_nav(page)
        screen.enter(**params)
        self.stack.setCurrentWidget(screen)
        self.setWindowTitle(f"{screen.title_label.text()} — {APP_NAME}")
        return True

    def show_onboarding(self, step: int = 0) -> None:
        old = self.screens.pop("onboarding", None)
        if old is not None:
            self.stack.removeWidget(old)
            old.deleteLater()
        screen = OnboardingScreen(self, self._finish_onboarding, step)
        self.screens["onboarding"] = screen
        self.stack.addWidget(screen)
        self.current = "onboarding"
        self.sidebar.hide()
        self.stack.setCurrentWidget(screen)

    def _finish_onboarding(self, page: str) -> None:
        self.services.settings.update(onboarding_done=True)
        if page == "live":
            self.open_demo()
        else:
            self.navigate(page)

    def open_demo(self) -> None:
        if self.navigate("live"):
            live = self.screens["live"]
            assert isinstance(live, LiveScreen)
            live.show_demo()

    def rebuild_later(self, onboarding_step: int | None = None) -> None:
        """Пересборка после выхода из обработчика сигнала: удалять виджет внутри него нельзя."""
        self._rebuild_timer = single_shot(self, 0, lambda: self._rebuild(onboarding_step))

    def _rebuild(self, onboarding_step: int | None) -> None:
        page, params = self.current, self._params
        self._stop_screens()
        self.screens.clear()
        self._build()
        if onboarding_step is not None:
            self.show_onboarding(onboarding_step)
        else:
            self.navigate(page, **params)

    # --- Сообщения ---
    def toast(self, kind: str, text: str) -> None:
        for old in self.findChildren(ToastNotification):
            old.close()
        central = self.centralWidget()
        if central is not None:
            ToastNotification(central, kind, text)

    def progress_dialog(self, title: str, on_cancel: Callable[[], Any]) -> ProgressDialog:
        return ProgressDialog(self, title, on_cancel)

    # --- Завершение ---
    def _stop_screens(self) -> None:
        for s in self.screens.values():
            s.shutdown()

    def closeEvent(self, e: QCloseEvent) -> None:
        old = self.screens.get(self.current)
        if old is not None and not old.leave():
            e.ignore()
            return
        self._stop_screens()
        if not Task.stop_all():
            log.warning("фоновая задача не завершилась вовремя")
        e.accept()
