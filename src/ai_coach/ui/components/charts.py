"""Графики (pyqtgraph) и шкала событий.

Правила: одна ось значений на график, подписи осей с единицами, не больше четырёх линий, разрыв линии
там, где измерения нет.
"""

from __future__ import annotations

import html
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from ai_coach.ui.components.basic import label
from ai_coach.ui.i18n import date_text, language, tr
from ai_coach.ui.theme import font, px, tokens

pg.setConfigOptions(antialias=True)

SERIES = {
    "dark": ("#38BDF8", "#FBBF24", "#A3E635", "#F472B6"),
    "light": ("#0369A1", "#B45309", "#4D7C0F", "#BE185D"),
}


def series_color(i: int) -> str:
    colors = SERIES[tokens().name]
    return colors[i % len(colors)]


class ChartPanel(QWidget):
    """Линейный график с необязательным курсором времени."""

    clicked = Signal(float)

    def __init__(self, title: str, x_label: str, y_label: str, *, height: int = 220) -> None:
        super().__init__()
        t = tokens()
        self.plot = pg.PlotWidget(background=None)
        self.plot.setStyleSheet("background: transparent;")  # фон карточки, а не страницы
        self.plot.setFixedHeight(px(height))
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=False, y=True, alpha=0.12)
        self.plot.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.plot.setAccessibleName(f"{title}. {x_label}, {y_label}")
        for name, text in (("bottom", x_label), ("left", y_label)):
            axis = self.plot.getAxis(name)
            axis.setPen(pg.mkPen(t.line))
            axis.setTextPen(pg.mkPen(t.muted))
            axis.setTickFont(font(12))
            axis.enableAutoSIPrefix(False)
            self.plot.setLabel(name, text, color=t.muted, **{"font-size": f"{px(12)}px"})
        self._cursor: pg.InfiniteLine | None = None
        self._names: list[str] = []
        self._n = 0
        self.plot.scene().sigMouseClicked.connect(self._on_click)
        box = QVBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(px(4))
        self.title = label(title, "h3")
        self.title.setVisible(bool(title))
        box.addWidget(self.title)
        self.legend = QLabel()
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.hide()
        box.addWidget(self.legend)
        box.addWidget(self.plot)
        self.setLayout(box)

    def _on_click(self, e: object) -> None:
        pos = e.scenePos()  # type: ignore[attr-defined]
        if self.plot.sceneBoundingRect().contains(pos):
            self.clicked.emit(float(self.plot.getViewBox().mapSceneToView(pos).x()))

    def clear(self) -> None:
        self.plot.clear()
        self._cursor, self._n = None, 0
        self._names.clear()
        self.legend.hide()

    def line(
        self,
        xs: Sequence[float],
        ys: Sequence[float | None],
        name: str = "",
        *,
        points: bool = False,
        dashed: bool = False,
        color: str | None = None,
    ) -> None:
        color = color or series_color(self._n)
        self._n += 1
        if name:
            mark = "╌╌" if dashed else "━━"
            part = f'<span style="color:{color}">{mark}</span> {html.escape(name)}'
            self._names.append(part)
            self.legend.setText("&nbsp;&nbsp;&nbsp;".join(self._names))
            self.legend.show()
        data = [math.nan if y is None else float(y) for y in ys]
        style = Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine
        self.plot.plot(
            list(xs),
            data,
            pen=pg.mkPen(color, width=2, style=style),
            name=name or None,
            connect="finite",
            symbol="o" if points else None,
            symbolSize=px(8),
            symbolBrush=color,
            symbolPen=pg.mkPen(tokens().surface, width=1),
        )

    def dots(self, points: Sequence[tuple[float, float]]) -> None:
        """Отметки на уже построенной линии."""
        t = tokens()
        self.plot.plot(
            [x for x, _ in points],
            [y for _, y in points],
            pen=None,
            symbol="o",
            symbolSize=px(8),
            symbolBrush=t.sport,
            symbolPen=pg.mkPen(t.surface, width=1),
        )

    def bars(self, xs: Sequence[float], heights: Sequence[float], *, width: float = 0.6) -> None:
        self.plot.addItem(
            pg.BarGraphItem(x=list(xs), height=list(heights), width=width, brush=series_color(0), pen=pg.mkPen(None))
        )
        top = max(heights, default=1) or 1
        self.plot.setYRange(0, top * 1.1, padding=0)
        for name in ("bottom", "left"):
            self.plot.getAxis(name).setStyle(tickLength=0)
        if all(float(h).is_integer() for h in heights):
            step = max(1, math.ceil(top / 5))
            self.ticks("left", [(v, str(v)) for v in range(0, int(top) + 1, step)])

    def threshold(self, value: float, text: str) -> None:
        t = tokens()
        item = pg.InfiniteLine(
            value,
            0,
            pen=pg.mkPen(t.muted, width=1, style=Qt.PenStyle.DashLine),
            label=text,
            labelOpts={"position": 0.02, "anchors": [(0, 1), (0, 1)], "color": t.muted},
        )
        self.plot.addItem(item)

    def region(self, start: float, end: float) -> None:
        c = QColor(tokens().accent)
        c.setAlpha(28)
        item = pg.LinearRegionItem((start, end), movable=False, brush=c, pen=pg.mkPen(None))
        item.setZValue(-10)
        self.plot.addItem(item)

    def ticks(self, axis: str, values: Sequence[tuple[float, str]]) -> None:
        self.plot.getAxis(axis).setTicks([list(values)])

    def time_axis(self, moments: Sequence[datetime]) -> None:
        """Подписи дат: не больше шести, чтобы они не накладывались."""
        step = max(1, math.ceil(len(moments) / 6))
        self.ticks("bottom", [(i, date_text(m, time=False)) for i, m in enumerate(moments) if i % step == 0])

    def set_cursor(self, x: float) -> None:
        if self._cursor is None:
            self._cursor = pg.InfiniteLine(x, 90, pen=pg.mkPen(tokens().text, width=1))
            self.plot.addItem(self._cursor)
        self._cursor.setValue(x)

    def image(self) -> QPixmap:
        """Снимок для экспорта PNG: непрозрачный фон темы и заголовок."""
        source = self.grab()
        out = QPixmap(source.size())
        out.setDevicePixelRatio(source.devicePixelRatio())
        out.fill(QColor(tokens().surface))
        p = QPainter(out)
        p.drawPixmap(0, 0, source)
        p.end()
        return out


@dataclass(frozen=True, slots=True)
class Mark:
    """Отметка шкалы: интервал или момент."""

    lane: int
    start: float
    end: float | None
    text: str
    color: str
    hatched: bool = False


class Timeline(QWidget):
    """Шкала записи: повторения, события и пользовательская разметка. Щелчок переводит к моменту."""

    seek = Signal(float)

    def __init__(self, lanes: Sequence[str]) -> None:
        super().__init__()
        self.lanes = list(lanes)
        self._marks: list[Mark] = []
        self._duration = 1.0
        self._position = 0.0
        self.setFixedHeight(px(26) * len(self.lanes) + px(24))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("Шкала событий"))
        self.setToolTip("")

    def sizeHint(self) -> QSize:
        return QSize(px(600), self.height())

    def set_data(self, duration: float, marks: Sequence[Mark]) -> None:
        self._duration = max(duration, 0.001)
        self._marks = list(marks)
        self.update()

    def set_position(self, t: float) -> None:
        self._position = t
        self.update()

    @property
    def _left(self) -> int:
        return px(112)

    def _x(self, t: float) -> float:
        return self._left + (self.width() - self._left - px(10)) * t / self._duration

    def _t(self, x: float) -> float:
        span = self.width() - self._left - px(10)
        return max(0.0, min(self._duration, (x - self._left) / span * self._duration))

    def _rect(self, m: Mark) -> QRectF:
        x0 = self._x(m.start)
        x1 = self._x(m.end) if m.end is not None else x0
        return QRectF(x0, m.lane * px(26) + px(5), max(x1 - x0, px(4)), px(16))

    def paintEvent(self, _e: QPaintEvent) -> None:
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(font(12))
        for i, name in enumerate(self.lanes):
            y = i * px(26)
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(px(4), y, self._left - px(10), px(26)), Qt.AlignmentFlag.AlignVCenter, name)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.raised))
            p.drawRoundedRect(QRectF(self._left, y + px(5), self.width() - self._left - px(10), px(16)), 3, 3)
        for m in self._marks:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(m.color))
            rect = self._rect(m)
            p.drawRoundedRect(rect, 3, 3)
            if m.hatched:
                p.setBrush(QColor(t.surface))
                p.setPen(QPen(QColor(m.color), 2))
                p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 3, 3)
        base = px(26) * len(self.lanes)
        p.setPen(QColor(t.muted))
        for i in range(6):
            at = self._duration * i / 5
            x = self._x(at)
            align = Qt.AlignmentFlag.AlignHCenter
            r = QRectF(x - px(30), base, px(60), px(20))
            if i == 5:
                r, align = QRectF(x - px(60), base, px(60), px(20)), Qt.AlignmentFlag.AlignRight
            p.drawText(r, align | Qt.AlignmentFlag.AlignVCenter, f"{at:.1f}")
        p.setPen(QPen(QColor(t.text), 2))
        x = self._x(self._position)
        p.drawLine(QPointF(x, 0), QPointF(x, base))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(t.accent), 2))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 5, 5)
        p.end()

    def _mark_at(self, pos: QPointF) -> Mark | None:
        for m in reversed(self._marks):
            if self._rect(m).adjusted(-3, -3, 3, 3).contains(pos):
                return m
        return None

    def mousePressEvent(self, e: QMouseEvent) -> None:
        if e.button() == Qt.MouseButton.LeftButton and e.position().x() >= self._left:
            m = self._mark_at(e.position())
            self.seek.emit(m.start if m else self._t(e.position().x()))

    def mouseMoveEvent(self, e: QMouseEvent) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton and e.position().x() >= self._left:
            self.seek.emit(self._t(e.position().x()))
            return
        m = self._mark_at(e.position())
        QToolTip.showText(e.globalPosition().toPoint(), m.text if m else "", self)

    def keyPressEvent(self, e: QKeyEvent) -> None:
        if e.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = self._duration / 100 * (1 if e.key() == Qt.Key.Key_Right else -1)
            self.seek.emit(max(0.0, min(self._duration, self._position + step)))
        else:
            super().keyPressEvent(e)


class BarList(QWidget):
    """Горизонтальные столбцы с подписями: распределения с длинными названиями."""

    ROW = 34

    def __init__(self, title: str, rows: Sequence[tuple[str, int]], *, limit: int = 8) -> None:
        super().__init__()
        self.title = title
        self.rows = list(rows[:limit])
        self.setFixedHeight(px(self.ROW) * max(1, len(self.rows)) + px(30))
        self.setMinimumWidth(px(260))
        self.setAccessibleName(f"{title}: " + "; ".join(f"{a} {b}" for a, b in self.rows))

    def paintEvent(self, _e: QPaintEvent) -> None:
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = font(15)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(t.text))
        p.drawText(QRectF(0, 0, self.width(), px(22)), Qt.AlignmentFlag.AlignLeft, self.title)
        top = max((n for _, n in self.rows), default=1)
        p.setFont(font(13))
        for i, (name, n) in enumerate(self.rows):
            y = px(28) + i * px(self.ROW)
            p.setPen(QColor(t.text))
            count = f"{n:,}".replace(",", " " if language() == "ru" else ",")
            room = self.width() - p.fontMetrics().horizontalAdvance(count) - px(12)
            text = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, room)
            p.drawText(QRectF(0, y, room, px(18)), Qt.AlignmentFlag.AlignVCenter, text)
            p.drawText(QRectF(0, y, self.width(), px(18)), Qt.AlignmentFlag.AlignRight, count)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.raised))
            p.drawRoundedRect(QRectF(0, y + px(20), self.width(), px(6)), px(3), px(3))
            p.setBrush(QColor(series_color(0)))
            p.drawRoundedRect(QRectF(0, y + px(20), max(px(6), self.width() * n / top), px(6)), px(3), px(3))
        p.end()
