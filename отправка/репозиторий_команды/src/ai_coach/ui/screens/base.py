"""Основа экрана: заголовок, прокрутка, доступ к сервисам и навигации, запуск фоновых задач."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QHBoxLayout, QLayout, QVBoxLayout, QWidget

from ai_coach.app.container import Services
from ai_coach.domain.errors import AICoachError
from ai_coach.ui.components.basic import clear, hbox, label, scroll, vbox
from ai_coach.ui.i18n import tr
from ai_coach.ui.theme import px
from ai_coach.ui.workers import Task

if TYPE_CHECKING:
    from ai_coach.ui.main_window import MainWindow


class Screen(QWidget):
    """``build`` создаёт содержимое один раз, ``enter`` вызывается при каждом показе."""

    title = ""
    subtitle = ""
    scrollable = True

    def __init__(self, window: MainWindow) -> None:
        super().__init__()
        self.setObjectName("page")
        self.window_ = window
        self.services: Services = window.services
        self._tasks: list[Task] = []
        self.header: QHBoxLayout = hbox(spacing=8)
        self.title_label = label(tr(self.title), "title", wrap_text=True)
        self.subtitle_label = label(tr(self.subtitle), "subtitle", wrap_text=True)
        self.subtitle_label.setVisible(bool(self.subtitle))
        titles = vbox(self.title_label, self.subtitle_label, spacing=2)
        self.header.addLayout(titles, 1)
        self.body: QVBoxLayout = vbox(spacing=16)
        inner = QWidget()
        inner.setObjectName("content")
        inner.setLayout(vbox(self.header, self.body, spacing=18, margins=(28, 22, 28, 24)))
        outer = QVBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        if self.scrollable:
            inner.setMaximumWidth(px(1500))
            self.area = scroll(inner)
            outer.addWidget(self.area)
        else:
            outer.addWidget(inner)
        self.setLayout(outer)
        self.build()

    def build(self) -> None: ...

    def enter(self, **_params: Any) -> None: ...

    def leave(self) -> bool:
        """Вызывается перед уходом. False — экран просит остаться."""
        return True

    def shutdown(self) -> None:
        """Остановка потоков экрана при закрытии или пересборке окна."""
        for t in self._tasks:
            t.cancel()

    # --- Помощники ---
    def reset(self) -> None:
        clear(self.body)

    def add(self, *items: QWidget | QLayout | None) -> None:
        for item in items:
            if item is None:
                self.body.addStretch(1)
            elif isinstance(item, QWidget):
                self.body.addWidget(item)
            else:
                self.body.addLayout(item)

    def go(self, page: str, **params: Any) -> None:
        self.window_.navigate(page, **params)

    def toast(self, kind: str, text: str) -> None:
        self.window_.toast(kind, text)

    def show_error(self, error: AICoachError) -> None:
        action = tr(error.action)
        self.toast("error", f"{tr(error.user_message)} {action}".strip())

    def run_task(
        self,
        work: Callable[[Task], Any],
        *,
        done: Callable[[Any], Any],
        failed: Callable[[AICoachError], Any] | None = None,
        cancelled: Callable[[], Any] | None = None,
        progress: Callable[[str, float], Any] | None = None,
        chunk: Callable[[str], Any] | None = None,
    ) -> Task:
        """Работа вне потока GUI. Обработчики — методы экрана, вызываются в потоке GUI."""
        relay = _Relay(self, done, failed or self.show_error, cancelled, progress, chunk)
        task = Task(work)
        task.done.connect(relay.on_done)
        task.failed.connect(relay.on_failed)
        task.cancelled.connect(relay.on_cancelled)
        task.progress.connect(relay.on_progress)
        task.chunk.connect(relay.on_chunk)
        self._tasks.append(task)
        task.finished.connect(relay.on_finished)
        relay.task = task
        return task.begin()

    def busy(self) -> bool:
        return bool(self._tasks)


class _Relay(QObject):
    """Получатель сигналов задачи в потоке GUI. Удаляется вместе с экраном, поэтому поздний сигнал безопасен."""

    task: Task

    def __init__(
        self,
        screen: Screen,
        done: Callable[[Any], Any],
        failed: Callable[[AICoachError], Any],
        cancelled: Callable[[], Any] | None,
        progress: Callable[[str, float], Any] | None,
        chunk: Callable[[str], Any] | None,
    ) -> None:
        super().__init__(screen)
        self._screen = screen
        self._done, self._failed, self._cancelled = done, failed, cancelled
        self._progress, self._chunk = progress, chunk

    def on_done(self, result: object) -> None:
        self._done(result)

    def on_failed(self, error: object) -> None:
        assert isinstance(error, AICoachError)
        self._failed(error)

    def on_cancelled(self) -> None:
        if self._cancelled:
            self._cancelled()

    def on_progress(self, text: str, part: float) -> None:
        if self._progress:
            self._progress(text, part)

    def on_chunk(self, text: str) -> None:
        if self._chunk:
            self._chunk(text)

    def on_finished(self) -> None:
        if self.task in self._screen._tasks:
            self._screen._tasks.remove(self.task)
        self.deleteLater()
