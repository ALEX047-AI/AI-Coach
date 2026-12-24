"""AI Personal Coach: диалог, черновик программы, показ передаваемых данных."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDialog, QFrame, QPlainTextEdit

from ai_coach.ai.base import ChatMessage
from ai_coach.ai.context import CoachContext, build_context, context_json
from ai_coach.ai.service import MAX_QUESTION, Answer
from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import AIProviderKind, ExerciseSession, WorkoutPlan
from ai_coach.storage.repository import SessionFilter
from ai_coach.ui.components.basic import (
    Card,
    Grid,
    Notice,
    StateView,
    StatusIndicator,
    button,
    combo,
    hbox,
    label,
    scroll,
    vbox,
    wrap,
)
from ai_coach.ui.i18n import date_text, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.history import exercise_name
from ai_coach.ui.screens.workouts import item_text
from ai_coach.ui.theme import px
from ai_coach.ui.workers import Task

QUESTIONS = (
    "Как прошла последняя тренировка?",
    "Какие отклонения повторяются чаще всего?",
    "Как правильно поставить камеру?",
    "Чего приложение не умеет определять?",
)


class _Input(QPlainTextEdit):
    """Enter отправляет вопрос, Shift+Enter переносит строку."""

    def __init__(self, send: Any) -> None:
        super().__init__()
        self._send = send

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._send()
        else:
            super().keyPressEvent(e)


class _Bubble(QFrame):
    def __init__(self, author: str, text: str, *, mine: bool) -> None:
        super().__init__()
        self.setObjectName("cardAccent" if mine else "card")
        self.head = label(author, "small")
        self.text = label(text, wrap_text=True, selectable=True)
        self.setLayout(vbox(self.head, self.text, spacing=4, margins=(14, 10, 14, 12)))
        self.setMaximumWidth(px(760))


class CoachScreen(Screen):
    title = "Помощник"
    subtitle = "Отвечает по измерениям ваших сеансов. Не меняет результаты и не даёт медицинских советов."
    scrollable = False

    def build(self) -> None:
        self.history: list[ChatMessage] = []
        self.task: Task | None = None
        self._bubble: _Bubble | None = None
        self.status = StatusIndicator()
        self.session_box = combo([], name=tr("Сеанс"))
        self.session_box.setMinimumWidth(px(240))
        self.add(
            self.status,
            hbox(
                label(tr("О каком сеансе"), "muted"),
                self.session_box,
                button(tr("Какие данные передаются"), self._show_context, role="link"),
                None,
                spacing=10,
            ),
        )
        self.feed = vbox(spacing=10, margins=(0, 0, 8, 0))
        self.feed.addWidget(
            StateView(
                "chat",
                tr("Спросите о своих тренировках"),
                tr("Помощник видит измерения выбранного сеанса: повторения, амплитуду, темп и отклонения."),
            )
        )
        self.feed.addStretch(1)
        self.area = scroll(wrap(self.feed))
        bar = self.area.verticalScrollBar()
        bar.rangeChanged.connect(lambda _a, b: bar.setValue(b))
        self.body.addWidget(self.area, 1)
        self.input = _Input(self.send)
        self.input.setPlaceholderText(tr("Спросите о тренировке или измерениях"))
        self.input.setAccessibleName(tr("Вопрос помощнику"))
        self.input.setFixedHeight(px(74))
        self.send_button = button(tr("Отправить"), self.send, role="primary", ico="send")
        self.stop_button = button(tr("Остановить"), self.stop, ico="stop")
        self.stop_button.hide()
        self.plan_button = button(tr("Предложить программу"), self.propose_plan, ico="plan")
        row = hbox(
            self.input, vbox(self.send_button, self.stop_button, self.plan_button, None, spacing=6), spacing=10
        )
        row.setStretch(0, 1)
        questions = [button(tr(q), lambda text=q: self.ask(tr(text))) for q in QUESTIONS]
        self.add(Grid(questions, min_width=290, max_columns=4), row)

    def enter(self, session_id: str | None = None, **_: Any) -> None:
        s = self.services
        current = session_id or self.session_box.currentData()
        self.session_box.clear()
        rows = s.repo.summaries(
            SessionFilter(origins=tuple(DataOrigin), profile_id=s.settings.current.active_profile_id, limit=30)
        )
        if session_id and all(r.id != session_id for r in rows):
            # Сеанс старше последних тридцати: без него помощник молча ответил бы о другом.
            rows = [*rows, *s.repo.summaries(SessionFilter(origins=tuple(DataOrigin), session_id=session_id))]
        for r in rows:
            mark = "" if r.origin.is_real else f" ({tr('демо')})"
            self.session_box.addItem(f"{exercise_name(r.exercise_id)}{mark}, {date_text(r.started_at)}", r.id)
        self.session_box.addItem(tr("Без сеанса"), None)
        index = self.session_box.findData(current) if current else 0
        self.session_box.setCurrentIndex(max(0, index))
        self._refresh_status()

    def _refresh_status(self) -> None:
        c = self.services.settings.current
        if not c.ai_enabled or c.ai_provider is AIProviderKind.RULES:
            self.status.set("info", tr("Локальный помощник на правилах. Это не языковая модель, интернет не нужен."))
        elif c.ai_provider is AIProviderKind.OLLAMA:
            self.status.set("ok", f"Ollama: {c.ai_model}")
        else:
            self.status.set(
                "warning", f"{c.ai_provider.value.title()}: {c.ai_model}. {tr('Вопросы уходят во внешний сервис.')}"
            )

    # --- Контекст ---
    def context(self) -> CoachContext:
        s = self.services
        session: ExerciseSession | None = None
        sid = self.session_box.currentData()
        if sid:
            session = s.repo.session(sid)
        rows = s.repo.summaries(SessionFilter(profile_id=s.settings.current.active_profile_id, limit=20))
        return build_context(session, rows, s.active_profile(), share_history=s.settings.current.ai_share_history)

    def _show_context(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Какие данные передаются"))
        dialog.resize(px(640), px(560))
        text = QPlainTextEdit(context_json(self.context()))
        text.setReadOnly(True)
        text.setAccessibleName(tr("Данные для помощника"))
        note = tr(
            "Это полный набор данных, который получает помощник вместе с вопросом. "
            "Видео, изображения, имя профиля и заметки не передаются."
        )
        dialog.setLayout(
            vbox(label(note, wrap_text=True), text, hbox(None, button(tr("Закрыть"), dialog.accept)), margins=16)
        )
        dialog.exec()

    # --- Диалог ---
    def _add_bubble(self, author: str, text: str, *, mine: bool = False) -> _Bubble:
        b = _Bubble(author, text, mine=mine)
        row = hbox(None, b) if mine else hbox(b, None)
        row.setStretch(1 if mine else 0, 4)
        self.feed.insertLayout(self.feed.count() - 1, row)
        return b

    def _start_feed(self) -> None:
        """Первое сообщение заменяет приветствие."""
        first = self.feed.itemAt(0)
        if first is not None and isinstance(welcome := first.widget(), StateView):
            self.feed.removeWidget(welcome)
            welcome.hide()
            welcome.deleteLater()

    def _set_busy(self, busy: bool) -> None:
        self.send_button.setVisible(not busy)
        self.stop_button.setVisible(busy)
        self.plan_button.setEnabled(not busy)

    def send(self) -> None:
        self.ask(self.input.toPlainText())

    def ask(self, question: str) -> None:
        question = question.strip()[:MAX_QUESTION]
        if not question or self.task is not None:
            return
        self.input.clear()
        try:
            context = self.context()
        except AICoachError as exc:
            self.show_error(exc)
            return
        self._start_feed()
        self._add_bubble(tr("Вы"), question, mine=True)
        self._bubble = self._add_bubble(tr("Помощник"), tr("Думаю…"))
        self._text = ""
        history = list(self.history)
        self.history.append(ChatMessage("user", question))
        coach = self.services.coach
        self._set_busy(True)
        self.task = self.run_task(
            lambda task: coach.ask(question, context, history, on_chunk=task.chunk.emit, cancelled=task.is_cancelled),
            done=self._answered,
            failed=self._failed,
            cancelled=self._stopped,
            chunk=self._on_chunk,
        )

    def _on_chunk(self, text: str) -> None:
        self._text += text
        if self._bubble is not None:
            self._bubble.text.setText(self._text)

    def _answered(self, answer: Answer) -> None:
        self._done()
        self.history.append(ChatMessage("assistant", answer.text))
        if self._bubble is not None:
            kind = tr("языковая модель, возможны ошибки") if answer.is_language_model else tr("ответ по правилам")
            self._bubble.head.setText(f"{tr(answer.provider_title)} · {kind}")
            self._bubble.text.setText(answer.text)
        if answer.fallback_reason:
            self.feed.insertWidget(
                self.feed.count() - 1,
                Notice(
                    "warning",
                    f"{tr(answer.fallback_reason)} {tr('Ответил локальный помощник.')}",
                    tr("Настройки"),
                    lambda: self.go("settings", section="ai"),
                ),
            )

    def _failed(self, error: AICoachError) -> None:
        self._done()
        if self._bubble is not None:
            self._bubble.text.setText(f"{tr(error.user_message)} {tr(error.action)}")

    def _stopped(self) -> None:
        self._done()
        if self._bubble is not None:
            self._bubble.text.setText(f"{self._text}\n{tr('Ответ остановлен.')}".strip())

    def _done(self) -> None:
        self.task = None
        self._set_busy(False)

    def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()

    # --- Программа ---
    def propose_plan(self) -> None:
        if self.task is not None:
            return
        request = self.input.toPlainText().strip()
        context = self.context()
        coach = self.services.coach
        self._start_feed()
        self._add_bubble(tr("Вы"), request or tr("Предложите программу тренировки"), mine=True)
        self.input.clear()
        self._bubble = self._add_bubble(tr("Помощник"), tr("Составляю черновик…"))
        self._text = ""
        self._set_busy(True)
        self.task = self.run_task(
            lambda task: coach.propose_plan(request, context, cancelled=task.is_cancelled),
            done=self._on_plan,
            failed=self._failed,
            cancelled=self._stopped,
        )

    def _on_plan(self, payload: tuple[WorkoutPlan, Answer]) -> None:
        plan, answer = payload
        self._done()
        if self._bubble is not None:
            self._bubble.head.setText(tr(answer.provider_title))
            self._bubble.text.setText(tr("Черновик готов. Он ещё не сохранён."))
        card = Card(title=plan.title)
        if plan.description:
            card.add(label(plan.description, "muted", wrap_text=True))
        for item in plan.exercises:
            card.add(label(item_text(item)))
        card.add(
            hbox(button(tr("Проверить и сохранить"), lambda: self.go("plan_editor", plan=plan), role="primary"), None)
        )
        card.setMaximumWidth(px(760))
        if answer.fallback_reason:
            card.add(Notice("warning", f"{tr(answer.fallback_reason)} {tr('Черновик составлен по правилам.')}"))
        self.feed.insertWidget(self.feed.count() - 1, card)
