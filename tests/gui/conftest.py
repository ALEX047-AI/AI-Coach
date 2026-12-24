from __future__ import annotations

import sys
import threading
from collections.abc import Iterator

import pytest
from PySide6.QtWidgets import QApplication

from ai_coach.app.container import Services
from ai_coach.infrastructure.paths import AppPaths
from ai_coach.infrastructure.secrets import MemorySecretStore
from ai_coach.ui.main_window import MainWindow
from ai_coach.ui.theme import load_fonts
from ai_coach.ui.workers import FrameReader, LiveWorker, Task


@pytest.fixture(autouse=True, scope="session")
def _trace_qthreads():
    """Python не передаёт функцию покрытия в потоки Qt сам: без этого рабочие потоки считались бы непроверенными."""
    if threading.gettrace() is None:
        yield
        return
    patch = pytest.MonkeyPatch()
    for cls in (Task, LiveWorker, FrameReader):

        def run(self, _run=cls.run):
            sys.settrace(threading.gettrace())
            _run(self)

        patch.setattr(cls, "run", run)
    yield
    patch.undo()


def pytest_collection_modifyitems(items):
    for item in items:
        if "/gui/" in str(item.path).replace("\\", "/"):
            item.add_marker(pytest.mark.gui)


@pytest.fixture
def window(qtbot, services: Services, say_yes, monkeypatch) -> Iterator[MainWindow]:
    QApplication.setStyle("Fusion")
    load_fonts()
    monkeypatch.setattr("ai_coach.vision.sources.CameraSource.discover", staticmethod(lambda limit=5: []))
    services.settings.update(onboarding_done=True, countdown_seconds=0)
    w = MainWindow(services)
    qtbot.addWidget(w)
    w.show()
    yield w
    w.close()
    assert Task.stop_all()


@pytest.fixture
def new_window(qtbot, say_yes):
    """Второй запуск приложения с теми же данными."""
    opened = []

    def make(paths: AppPaths) -> MainWindow:
        s = Services.create(paths, secrets=MemorySecretStore())
        w = MainWindow(s)
        qtbot.addWidget(w)
        w.show()
        opened.append((w, s))
        return w

    yield make
    for w, s in opened:
        w.close()
        s.close()


@pytest.fixture(autouse=True)
def say_yes(monkeypatch):
    """Подтверждения отвечают «да» и записываются: модальное окно остановило бы тест."""
    asked = []

    def ask(_parent, title, *_a, **_k):
        asked.append(title)
        return True

    monkeypatch.setattr("ai_coach.ui.components.basic.ConfirmationDialog.ask", staticmethod(ask))
    return asked
