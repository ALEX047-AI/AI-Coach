"""Запуск графического интерфейса."""

from __future__ import annotations

import os
import sys
from types import TracebackType

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from ai_coach import APP_NAME, __version__
from ai_coach.app.container import Services
from ai_coach.domain.errors import AICoachError
from ai_coach.infrastructure.logging import get_logger
from ai_coach.infrastructure.paths import AppPaths
from ai_coach.ui.main_window import MainWindow
from ai_coach.ui.theme import load_fonts

log = get_logger("ui")


def _install_excepthook(window: MainWindow) -> None:
    """Ошибка в обработчике не закрывает окно: она попадает в журнал и показывается пользователю."""

    def hook(kind: type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
        log.error("необработанная ошибка интерфейса", exc_info=(kind, exc, tb))
        error = exc if isinstance(exc, AICoachError) else AICoachError(f"{kind.__name__}: {exc}")
        window.toast("error", f"{error.user_message} {error.action}")

    sys.excepthook = hook


def _forget_opencv_qt() -> None:
    """OpenCV для Linux при импорте направляет Qt к своим плагинам. Их версия может не совпасть с PySide6."""
    for name in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_QPA_FONTDIR"):
        if f"cv2{os.sep}qt" in os.environ.get(name, ""):
            del os.environ[name]


def run_gui(argv: list[str], *, paths: AppPaths | None = None, exit_after_show: bool = False) -> int:
    """Код возврата процесса. ``exit_after_show`` нужен измерению времени запуска."""
    _forget_opencv_qt()
    app = QApplication.instance() or QApplication(argv)
    assert isinstance(app, QApplication)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    load_fonts()
    try:
        services = Services.create(paths)
    except (AICoachError, OSError) as exc:
        text = f"{exc.user_message}\n{exc.action}" if isinstance(exc, AICoachError) else str(exc)
        QMessageBox.critical(None, APP_NAME, text)
        return 1
    window = MainWindow(services)
    _install_excepthook(window)
    window.show()
    if exit_after_show:
        QTimer.singleShot(0, window.close)
    try:
        return app.exec()
    finally:
        services.close()
