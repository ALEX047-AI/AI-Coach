"""Базовые компоненты: раскладки, карточки, состояния экрана, уведомления, диалоги."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ai_coach.domain.errors import AICoachError
from ai_coach.ui.i18n import tr
from ai_coach.ui.icons import icon, render, svg
from ai_coach.ui.theme import px, tokens

W = TypeVar("W", bound=QWidget)
L = TypeVar("L", QVBoxLayout, QHBoxLayout)


def clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        if (w := item.widget()) is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif (sub := item.layout()) is not None:
            clear(sub)


def vbox(*items: QWidget | QLayout | int | None, spacing: int = 8, margins: int | tuple[int, ...] = 0) -> QVBoxLayout:
    return _fill(QVBoxLayout(), items, spacing, margins)


def hbox(*items: QWidget | QLayout | int | None, spacing: int = 8, margins: int | tuple[int, ...] = 0) -> QHBoxLayout:
    return _fill(QHBoxLayout(), items, spacing, margins)


def _fill(box: L, items: Iterable[QWidget | QLayout | int | None], spacing: int, margins: int | tuple[int, ...]) -> L:
    """``None`` — растяжение, целое число — отступ."""
    m = (margins,) * 4 if isinstance(margins, int) else margins
    box.setContentsMargins(*(px(v) if v else 0 for v in m))
    box.setSpacing(px(spacing) if spacing else 0)
    for item in items:
        if item is None:
            box.addStretch(1)
        elif isinstance(item, int):
            box.addSpacing(px(item))
        elif isinstance(item, QWidget):
            box.addWidget(item)
        else:
            box.addLayout(item)
    return box


def wrap(layout: QLayout, name: str = "transparent") -> QWidget:
    w = QWidget()
    w.setObjectName(name)
    w.setLayout(layout)
    return w


class WrapLabel(QLabel):
    """Подпись с переносом строк, которая не даёт раскладке обрезать себя по высоте."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

    def _fit(self) -> None:
        old = self.minimumHeight()
        self.setMinimumHeight(0)  # иначе heightForWidth вернёт не меньше прежнего значения
        need = max(0, self.heightForWidth(self.width()))
        self.setMinimumHeight(need)
        if need != old:
            self.updateGeometry()

    def setText(self, text: str) -> None:
        super().setText(text)
        self._fit()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()


def label(text: str = "", role: str = "", *, wrap_text: bool = False, selectable: bool = False) -> QLabel:
    w = WrapLabel(text) if wrap_text else QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        w.setObjectName(role)
    if selectable:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return w


def set_role(w: QWidget, role: str) -> None:
    """Меняет роль оформления и перерисовывает стиль."""
    if w.objectName() != role:
        w.setObjectName(role)
        w.style().unpolish(w)
        w.style().polish(w)


def button(
    text: str, on_click: Callable[[], Any] | None = None, *, role: str = "", ico: str = "", tip: str = ""
) -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setObjectName(role)
    if ico:
        t = tokens()
        color = {"primary": t.on_accent, "danger": t.error, "link": t.accent}.get(role, t.text)
        b.setIcon(icon(ico, color))
        b.setIconSize(QSize(px(18), px(18)))
    if tip:
        b.setToolTip(tip)
    if on_click is not None:
        b.clicked.connect(lambda _checked=False: on_click())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def icon_button(ico: str, tip: str, on_click: Callable[[], Any], *, checkable: bool = False) -> QToolButton:
    """Кнопка-значок. Подсказка обязательна: она же служит именем для программ чтения с экрана."""
    b = QToolButton()
    b.setIcon(icon(ico))
    b.setIconSize(QSize(px(20), px(20)))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    b.clicked.connect(lambda _checked=False: on_click())
    return b


def icon_label(ico: str, color: str, size: int = 18) -> QLabel:
    w = QLabel()
    w.setPixmap(render(svg(ico, color), px(size)))
    w.setFixedSize(px(size), px(size))
    return w


class Card(QFrame):
    """Поверхность для содержимого, которое действительно нужно отделить от страницы."""

    def __init__(self, *items: QWidget | QLayout | int | None, title: str = "", role: str = "card") -> None:
        super().__init__()
        self.setObjectName(role)
        self.body = vbox(spacing=10, margins=16)
        self.setLayout(self.body)
        if title:
            self.body.addWidget(label(title, "h3"))
        for item in items:
            self.add(item)

    def add(self, item: QWidget | QLayout | int | None) -> None:
        if item is None:
            self.body.addStretch(1)
        elif isinstance(item, int):
            self.body.addSpacing(px(item))
        elif isinstance(item, QWidget):
            self.body.addWidget(item)
        else:
            self.body.addLayout(item)


class ClickCard(Card):
    """Карточка-кнопка: доступна с клавиатуры и мышью."""

    clicked = Signal()

    def __init__(self, *items: QWidget | QLayout | int | None, name: str) -> None:
        super().__init__(*items)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(name)
        self._restyle()

    def _restyle(self) -> None:
        t = tokens()
        on = self.hasFocus() or self.underMouse()
        self.setStyleSheet(
            f"ClickCard {{ border: {2 if self.hasFocus() else 1}px solid {t.accent if on else t.line}; }}"
        )

    def event(self, e: QEvent) -> bool:
        result = super().event(e)
        if e.type() in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self._restyle()
        return result

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)


class MetricCard(Card):
    def __init__(self, title: str, value: str = "—", note: str = "") -> None:
        super().__init__()
        self.body.setSpacing(px(2))
        self.value = label(value, "metric")
        self.note = label(note, "small", wrap_text=True)
        self.note.setVisible(bool(note))
        self.add(label(title, "muted"))
        self.add(self.value)
        self.add(self.note)
        self.add(None)  # в ряду карточек значения стоят на одной высоте, даже если примечание есть не у всех
        self.setAccessibleName(f"{title}: {value}")

    def set(self, value: str, note: str = "") -> None:
        self.value.setText(value)
        self.note.setText(note)
        self.note.setVisible(bool(note))


_STATUS = {
    "ok": ("check", "sport"),
    "info": ("info", "accent"),
    "warning": ("warning", "warning"),
    "error": ("error", "error"),
    "idle": ("info", "muted"),
}


class StatusIndicator(QWidget):
    """Состояние со значком и текстом: цвет не единственный признак."""

    def __init__(self, state: str = "idle", text: str = "") -> None:
        super().__init__()
        self._icon = QLabel()
        self._text = label(text, wrap_text=True)
        self._text.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setLayout(hbox(self._icon, self._text, spacing=8))
        layout = self.layout()
        assert isinstance(layout, QHBoxLayout)
        layout.setStretch(1, 1)
        layout.setAlignment(self._icon, Qt.AlignmentFlag.AlignTop)
        self._state = ""
        self.set(state, text)

    @property
    def state(self) -> str:
        return self._state

    def text(self) -> str:
        return self._text.text()

    def set(self, state: str, text: str) -> None:
        if state != self._state:
            self._state = state
            name, token = _STATUS[state]
            self._icon.setPixmap(render(svg(name, getattr(tokens(), token)), px(18)))
        if self._text.text() != text:
            self._text.setText(text)
            self.setAccessibleName(text)


class Notice(QFrame):
    """Сообщение внутри страницы с необязательным действием."""

    def __init__(
        self, kind: str, text: str, action: str = "", on_action: Callable[[], Any] | None = None, *, detail: str = ""
    ) -> None:
        super().__init__()
        self.setObjectName({"warning": "noticeWarning", "error": "noticeError"}.get(kind, "noticeInfo"))
        texts = vbox(StatusIndicator(kind, text), spacing=4)
        if detail:
            texts.addWidget(label(detail, "small", wrap_text=True, selectable=True))
        row = hbox(texts, spacing=12, margins=(12, 10, 12, 10))
        row.setStretch(0, 1)
        if action and on_action:
            row.addWidget(button(action, on_action), 0, Qt.AlignmentFlag.AlignVCenter)
        self.setLayout(row)


class StateView(QWidget):
    """Пустое состояние, загрузка или ошибка вместо содержимого."""

    def __init__(self, ico: str, title: str, text: str = "", *actions: QWidget, color: str = "") -> None:
        super().__init__()
        t = tokens()
        head = label(title, "h2", wrap_text=True)
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.head = head
        body = label(text, "muted", wrap_text=True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setMinimumWidth(px(300))
        body.setMaximumWidth(px(520))
        body.setVisible(bool(text))
        box = vbox(None, spacing=10, margins=24)
        box.addWidget(icon_label(ico, color or t.muted, 40), 0, Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(head)
        row = hbox(None, body, None)
        row.setStretch(1, 100)
        box.addLayout(row)
        if actions:
            box.addSpacing(px(4))
            box.addLayout(hbox(None, *actions, None))
        box.addStretch(1)
        self.setLayout(box)


class EmptyState(StateView):
    pass


class ErrorState(StateView):
    def __init__(self, error: AICoachError, *actions: QWidget) -> None:
        text = f"{tr(error.action)}\n{tr('Код')}: {error.code}"
        super().__init__("error", tr(error.user_message), text, *actions, color=tokens().error)


class Disclosure(QWidget):
    """Сворачиваемый блок для редких и технических настроек."""

    def __init__(self, title: str, content: QWidget, *, opened: bool = False) -> None:
        super().__init__()
        self.toggle = QPushButton(title)
        self.toggle.setObjectName("link")
        self.toggle.setCheckable(True)
        self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.content = content
        self.setLayout(vbox(hbox(self.toggle, None), content, spacing=8))
        self.toggle.toggled.connect(self._show)
        self.toggle.setChecked(opened)
        self._show(opened)

    def _show(self, on: bool) -> None:
        self.content.setVisible(on)
        self.toggle.setIcon(icon("up" if on else "down", tokens().accent))


class LoadingState(QWidget):
    """Ход операции с кнопкой отмены."""

    def __init__(self, text: str, on_cancel: Callable[[], Any] | None = None) -> None:
        super().__init__()
        self.text = label(text, "h3", wrap_text=True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(px(360))
        self.bar.setAccessibleName(text)
        box = vbox(None, self.text, spacing=14, margins=24)
        box.addWidget(self.bar, 0, Qt.AlignmentFlag.AlignHCenter)
        if on_cancel:
            self.cancel_button = button(tr("Отменить"), on_cancel)
            box.addWidget(self.cancel_button, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)
        self.setLayout(box)

    def progress(self, text: str, part: float) -> None:
        if part < 0:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 1000)
            self.bar.setValue(round(part * 1000))
            text = f"{text}: {part:.0%}"
        self.text.setText(text)


class ConfirmationDialog(QDialog):
    """Подтверждение необратимого действия. По умолчанию выбрана отмена."""

    def __init__(self, parent: QWidget, title: str, text: str, confirm: str, *, danger: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        body = label(text, wrap_text=True)
        body.setMinimumWidth(px(380))
        cancel = button(tr("Отменить"), self.reject)
        cancel.setDefault(True)
        self.confirm_button = button(confirm, self.accept, role="danger" if danger else "primary")
        self.confirm_button.setAutoDefault(False)
        self.setLayout(
            vbox(label(title, "h2"), body, 8, hbox(None, cancel, self.confirm_button), margins=20, spacing=12)
        )
        cancel.setFocus()

    @classmethod
    def ask(cls, parent: QWidget, title: str, text: str, confirm: str, *, danger: bool = True) -> bool:
        return cls(parent, title, text, confirm, danger=danger).exec() == QDialog.DialogCode.Accepted


class ToastNotification(QFrame):
    """Короткое уведомление в углу окна."""

    def __init__(self, parent: QWidget, kind: str, text: str, timeout_ms: int = 5000) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.status = StatusIndicator(kind, text)
        row = hbox(self.status, icon_button("close", tr("Закрыть"), self.close), margins=(12, 6, 6, 6))
        row.setStretch(0, 1)
        self.setLayout(row)
        self.setFixedWidth(px(380))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        parent.installEventFilter(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.close)
        self._timer.start(timeout_ms * (2 if kind == "error" else 1))
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()

    def _place(self) -> None:
        p = self.parentWidget()
        if p is not None:
            self.move(p.width() - self.width() - px(20), p.height() - self.height() - px(20))

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:
        if e.type() is QEvent.Type.Resize:
            self._place()
        return False


class _NoWheel(QObject):
    """Колесо мыши прокручивает страницу, а не меняет значение поля под курсором."""

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:
        if e.type() is QEvent.Type.Wheel and isinstance(obj, QWidget) and not obj.hasFocus():
            e.ignore()
            return True
        return False


_no_wheel: _NoWheel | None = None


def no_wheel(w: W) -> W:
    global _no_wheel
    if _no_wheel is None:
        _no_wheel = _NoWheel()
    w.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    w.installEventFilter(_no_wheel)
    return w


def combo(items: Iterable[tuple[str, Any]], current: Any = None, *, name: str = "") -> QComboBox:
    """Список: пары (текст, данные)."""
    c = no_wheel(QComboBox())
    c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    for text, data in items:
        c.addItem(text, data)
    select(c, current)
    if name:
        c.setAccessibleName(name)
    return c


def select(c: QComboBox, data: Any) -> None:
    for i in range(c.count()):
        if c.itemData(i) == data:
            c.setCurrentIndex(i)
            return


class DataTable(QTableWidget):
    """Таблица только для чтения с выбором строк. Двойной щелчок и Enter активируют строку."""

    activatedRow = Signal(int)

    def __init__(self, headers: list[str], *, stretch: int = 0) -> None:
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setTabKeyNavigation(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setHighlightSections(False)
        self.verticalHeader().setDefaultSectionSize(px(36))
        self.cellDoubleClicked.connect(lambda row, _col: self.activatedRow.emit(row))

    def set_rows(self, rows: list[list[str]]) -> None:
        self.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                self.setItem(i, j, QTableWidgetItem(text))

    def fit_height(self, max_rows: int = 12) -> None:
        rows = min(max(self.rowCount(), 1), max_rows)
        self.setFixedHeight(px(36) * rows + self.horizontalHeader().sizeHint().height() + px(6))

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentRow() >= 0:
            self.activatedRow.emit(self.currentRow())
        else:
            super().keyPressEvent(e)


def scroll(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(content)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return area


def balanced_columns(count: int, limit: int) -> int:
    """Столбцы сетки: одинокая карточка в последнем ряду не остаётся, если её можно убрать."""
    columns = max(1, min(count, limit))
    if columns > 2 and count > columns and count % columns == 1:
        columns -= 1
    return columns


class Grid(QWidget):
    """Сетка, число столбцов которой зависит от ширины."""

    def __init__(self, items: Iterable[QWidget], *, min_width: int = 220, max_columns: int = 6) -> None:
        super().__init__()
        self._items = list(items)
        self._min, self._max = min_width, max_columns
        self._columns = 0
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(px(12))
        self.setLayout(self._grid)
        self._arrange(balanced_columns(len(self._items), max_columns))

    def _arrange(self, columns: int) -> None:
        if columns == self._columns or not self._items:
            return
        for c in range(self._columns):
            self._grid.setColumnStretch(c, 0)
        self._columns = columns
        for i, w in enumerate(self._items):
            self._grid.addWidget(w, i // columns, i % columns)
        for c in range(columns):
            self._grid.setColumnStretch(c, 1)

    def resizeEvent(self, e: Any) -> None:
        super().resizeEvent(e)
        fit = max(1, (e.size().width() + px(12)) // (px(self._min) + px(12)))
        self._arrange(balanced_columns(len(self._items), min(self._max, fit)))

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        return QSize(px(self._min), hint.height())
