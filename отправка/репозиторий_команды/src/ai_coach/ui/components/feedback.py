"""Панель обратной связи: последнее сообщение крупно, предыдущие — списком."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QWidget

from ai_coach.domain.enums import FeedbackCategory
from ai_coach.domain.motion import FeedbackMessage
from ai_coach.ui.components.basic import clear, hbox, icon_label, label, vbox
from ai_coach.ui.i18n import duration_text, tr
from ai_coach.ui.theme import px, tokens

_ICON = {
    FeedbackCategory.INFO: ("info", "accent"),
    FeedbackCategory.ADVICE: ("check", "sport"),
    FeedbackCategory.DEVIATION: ("warning", "warning"),
    FeedbackCategory.OBSERVATION: ("camera", "accent"),
    FeedbackCategory.TECHNICAL: ("error", "error"),
}


class FeedbackPanel(QWidget):
    def __init__(self, *, keep: int = 4) -> None:
        super().__init__()
        self._messages: deque[FeedbackMessage] = deque(maxlen=keep)
        self._box = vbox(spacing=8)
        self.setLayout(self._box)
        self.setAccessibleName(tr("Подсказки"))
        self._render()

    def reset(self) -> None:
        self._messages.clear()
        self._render()

    def push(self, message: FeedbackMessage) -> None:
        self._messages.appendleft(message)
        self._render()

    @property
    def codes(self) -> list[str]:
        return [m.code for m in self._messages]

    def _render(self) -> None:
        clear(self._box)
        if not self._messages:
            self._box.addWidget(label(tr("Замечаний пока нет."), "muted", wrap_text=True))
            return
        for i, m in enumerate(self._messages):
            self._box.addWidget(self._row(m, first=i == 0))

    @staticmethod
    def _row(m: FeedbackMessage, *, first: bool) -> QFrame:
        name, token = _ICON[m.category]
        texts = vbox(spacing=2)
        texts.addWidget(label(tr(m.title), "h3" if first else "", wrap_text=True))
        if first:
            texts.addWidget(label(tr(m.text), "muted", wrap_text=True))
        meta = [tr(m.category.label), duration_text(m.media_time)]
        if m.rep_index:
            meta.append(f"{tr('повторение')} {m.rep_index}")
        texts.addWidget(label(" · ".join(meta), "small"))
        row = hbox(
            icon_label(name, getattr(tokens(), token), 20 if first else 16), texts, spacing=10, margins=(10, 8, 10, 8)
        )
        row.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.setStretch(1, 1)
        frame = QFrame()
        frame.setObjectName("strip" if first else "transparent")
        frame.setLayout(row)
        frame.setMinimumHeight(px(20))
        return frame
