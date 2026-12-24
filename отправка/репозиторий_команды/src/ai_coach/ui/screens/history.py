"""История сеансов и подробный отчёт."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFileDialog, QLabel, QPlainTextEdit, QWidget

from ai_coach.application.comparison import RepComparison, compare_reps
from ai_coach.application.export import export_session
from ai_coach.biomechanics.measurements import measurement_label, measurement_unit
from ai_coach.domain.enums import DataOrigin, RepStatus, Side, Unit
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import ExerciseSession, RepRecord, SessionSummary, utc_now
from ai_coach.domain.motion import MotionSample
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.feedback.catalog import event_title
from ai_coach.feedback.engine import format_value
from ai_coach.infrastructure.fileio import safe_filename
from ai_coach.storage.repository import REAL_ORIGINS, SessionFilter
from ai_coach.ui.components.basic import (
    Card,
    ConfirmationDialog,
    DataTable,
    EmptyState,
    ErrorState,
    Grid,
    MetricCard,
    Notice,
    button,
    clear,
    combo,
    hbox,
    label,
    vbox,
)
from ai_coach.ui.components.charts import ChartPanel
from ai_coach.ui.i18n import date_text, duration_text, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px

LOW_USABLE = 0.7
"""Ниже этой доли пригодных кадров результат сопровождается предупреждением."""
SESSION_HEADERS = ["Дата", "Упражнение", "Результат", "Отклонения", "Длительность", "Источник"]
PERIODS: list[tuple[str, int | None]] = [
    ("Всё время", None),
    ("7 дней", 7),
    ("30 дней", 30),
    ("90 дней", 90),
    ("Год", 365),
]
ORIGIN_SETS: list[tuple[str, tuple[DataOrigin, ...]]] = [
    ("Реальные данные", REAL_ORIGINS),
    ("Только камера", (DataOrigin.CAMERA,)),
    ("Только видео", (DataOrigin.VIDEO,)),
    ("Демонстрации и повторы", (DataOrigin.SYNTHETIC, DataOrigin.REPLAY)),
]


def exercise_name(exercise_id: str) -> str:
    ex = EXERCISES.get(exercise_id)
    return tr(ex.name) if ex else exercise_id


def low_visibility(r: SessionSummary) -> bool:
    return bool(r.frames_total) and r.frames_usable / r.frames_total < LOW_USABLE


def origin_text(r: SessionSummary) -> str:
    text = tr(r.origin.label)
    return f"{text}, {tr('видно')} {r.frames_usable / r.frames_total:.0%}" if low_visibility(r) else text


def session_row(r: SessionSummary) -> list[str]:
    result = duration_text(r.hold_seconds) if r.hold_seconds is not None else f"{r.completed_reps} {tr('повт.')}"
    if r.incomplete_reps:
        result += f" + {r.incomplete_reps} {tr('не заверш.')}"
    return [
        date_text(r.started_at),
        exercise_name(r.exercise_id),
        result,
        str(r.deviations),
        duration_text(r.duration_s),
        origin_text(r),
    ]


class HistoryScreen(Screen):
    title = "История"
    subtitle = "Сохранённые сеансы. Откройте строку, чтобы увидеть подробный отчёт."
    PAGE = 200

    def build(self) -> None:
        self.period = combo([(tr(n), d) for n, d in PERIODS], name=tr("Период"))
        self.exercise = combo(
            [(tr("Все упражнения"), None), *((tr(e.name), e.id) for e in EXERCISES.values())], name=tr("Упражнение")
        )
        self.origin = combo([(tr(n), v) for n, v in ORIGIN_SETS], REAL_ORIGINS, name=tr("Источник"))
        for c in (self.period, self.exercise, self.origin):
            c.currentIndexChanged.connect(lambda _i: self._load())
        self.add(hbox(self.period, self.exercise, self.origin, None, spacing=10))
        self.content = vbox(spacing=12)
        self.add(self.content, None)
        self.rows: list[SessionSummary] = []

    def enter(self, **_: Any) -> None:
        self._load()

    def _load(self) -> None:
        clear(self.content)
        days = self.period.currentData()
        flt = SessionFilter(
            since=utc_now() - timedelta(days=days) if days else None,
            exercise_id=self.exercise.currentData(),
            origins=tuple(DataOrigin(x) for x in self.origin.currentData()),
            profile_id=self.services.settings.current.active_profile_id,
            limit=self.PAGE,
        )
        self.rows = self.services.repo.summaries(flt)
        if not self.rows:
            self.content.addWidget(
                EmptyState(
                    "history",
                    tr("Сеансов не найдено"),
                    tr("Проведите тренировку, разберите видео или измените фильтры."),
                    button(tr("Начать тренировку"), lambda: self.go("live"), role="primary", ico="play"),
                )
            )
            return
        table = DataTable([tr(h) for h in SESSION_HEADERS], stretch=1)
        table.set_rows([session_row(r) for r in self.rows])
        table.setMinimumHeight(px(420))
        table.activatedRow.connect(self._open)
        table.selectRow(0)
        self.table = table
        self.content.addWidget(table)
        self.content.addLayout(
            hbox(
                button(tr("Открыть отчёт"), lambda: self._open(table.currentRow()), role="primary"),
                button(tr("Удалить сеанс"), self._delete, role="danger", ico="trash"),
                None,
            )
        )
        if len(self.rows) == self.PAGE:
            self.content.addWidget(
                label(tr("Показаны последние 200 сеансов. Уточните период, чтобы увидеть более ранние."), "small")
            )

    def _open(self, row: int) -> None:
        if 0 <= row < len(self.rows):
            self.go("report", session_id=self.rows[row].id)

    def _delete(self) -> None:
        row = self.table.currentRow()
        if not 0 <= row < len(self.rows):
            return
        r = self.rows[row]
        if ConfirmationDialog.ask(
            self,
            tr("Удалить сеанс?"),
            f"{exercise_name(r.exercise_id)}, {date_text(r.started_at)}. {tr('Восстановить его будет нельзя.')}",
            tr("Удалить"),
        ):
            self.services.repo.delete_session(r.id)
            self._load()
            self.toast("ok", tr("Сеанс удалён."))


class ReportScreen(Screen):
    title = "Отчёт"

    def enter(self, session_id: str = "", **_: Any) -> None:
        self.reset()
        self.subtitle_label.hide()
        self.title_label.setText(tr("Отчёт"))
        try:
            s = self.services.repo.session(session_id)
        except AICoachError as exc:
            self.add(ErrorState(exc, button(tr("К истории"), lambda: self.go("history"), role="primary")))
            return
        self.session = s
        loaded = self.services.load_samples(s)
        self.samples: Sequence[MotionSample] | None = loaded[1] if loaded else None
        self.title_label.setText(exercise_name(s.exercise_id))
        self.subtitle_label.setText(f"{date_text(s.started_at)} · {tr(s.origin.label)} · {s.source_label}")
        self.subtitle_label.show()
        self._actions()
        if not s.origin.is_real:
            self.add(
                Notice(
                    "info", tr("Данные сеанса синтетические или получены из записи поз. В статистику они не входят.")
                )
            )
        self._metrics()
        self._charts()
        self._reps()
        self._deviations()
        self._notes()
        self._technical()
        self.add(None)

    def _actions(self) -> None:
        self.export_format = combo(
            [("HTML", "html"), ("JSON", "json"), (tr("CSV: повторения"), "csv"), (tr("CSV: измерения"), "series")],
            name=tr("Формат"),
        )
        self.add(
            hbox(
                button(tr("К истории"), lambda: self.go("history"), ico="back"),
                button(tr("Спросить помощника"), lambda: self.go("coach", session_id=self.session.id), ico="chat"),
                None,
                self.export_format,
                button(tr("Экспортировать"), self.export, ico="download"),
                button(tr("Удалить"), self._delete, role="danger", ico="trash"),
            )
        )

    def _metrics(self) -> None:
        self.add(Grid(session_metrics(self.session), min_width=160, max_columns=5))

    def _charts(self) -> None:
        s = self.session
        if self.samples is None or s.exercise_id not in EXERCISES:
            self.add(
                Notice(
                    "info",
                    tr("Подробный ряд измерений не сохранён или удалён по сроку хранения. Итоги сеанса доступны."),
                )
            )
            return
        ex = get_exercise(s.exercise_id)
        card = Card()
        names = [n for n in ex.measurements if any(x.get(n) is not None for x in self.samples)]
        self.measure = combo([(tr(measurement_label(n)), n) for n in names], ex.primary, name=tr("Измерение"))
        self.measure.currentIndexChanged.connect(lambda _i: self._draw_series())
        card.add(hbox(label(tr("Ход движения"), "h3"), None, self.measure))
        self.chart_slot = vbox(spacing=0)
        card.add(self.chart_slot)
        self.add(card)
        self._draw_series()
        rated = [r for r in s.reps if r.status == "complete" and r.peak_time is not None and r.rest_value is not None]
        self.rated = rated
        if len(rated) >= 2:
            compare = Card()
            items = [(f"{tr('Повторение')} {r.index}", i) for i, r in enumerate(rated)]
            self.first = combo(items, 0, name=tr("Первое повторение"))
            self.second = combo(items, len(rated) - 1, name=tr("Второе повторение"))
            for c in (self.first, self.second):
                c.currentIndexChanged.connect(lambda _i: self._draw_comparison())
            compare.add(
                hbox(label(tr("Сравнение повторений"), "h3"), None, self.first, label(tr("и"), "muted"), self.second)
            )
            self.compare_slot = vbox(spacing=8)
            compare.add(self.compare_slot)
            self.add(compare)
            self._draw_comparison()

    def _draw_series(self) -> None:
        clear(self.chart_slot)
        assert self.samples is not None
        name = self.measure.currentData()
        if name is None:
            return
        unit = measurement_unit(name).label
        text = tr(measurement_label(name))
        chart = ChartPanel("", tr("Время, с"), f"{text}{', ' + unit if unit else ''}")
        chart.line([x.media_time for x in self.samples], [x.get(name) for x in self.samples])
        for r in self.session.reps:
            if r.status == "complete":
                chart.region(r.started_at, r.ended_at)
        self.chart_slot.addWidget(chart)
        self.chart_slot.addWidget(
            label(
                tr("Подсвечены завершённые повторения. Разрыв линии означает, что измерения в этот момент не было."),
                "small",
                wrap_text=True,
            )
        )

    def _draw_comparison(self) -> None:
        clear(self.compare_slot)
        assert self.samples is not None
        name = get_exercise(self.session.exercise_id).primary
        a, b = self.rated[self.first.currentData()], self.rated[self.second.currentData()]
        try:
            c = compare_reps(self.samples, a, b, name)
        except AICoachError as exc:
            self.compare_slot.addWidget(Notice("info", tr(exc.user_message)))
            return
        self.compare_slot.addWidget(comparison_chart(c, a.index, b.index))
        self.compare_slot.addWidget(comparison_text(c))

    def _reps(self) -> None:
        s = self.session
        if not s.reps:
            self.add(Notice("info", tr("Повторений не найдено.")))
            return
        table = DataTable([tr(h) for h in REP_HEADERS], stretch=1)
        table.set_rows([rep_row(r) for r in s.reps])
        table.fit_height()
        self.add(label(tr("Повторения"), "h2"), table)

    def _deviations(self) -> None:
        counts = Counter(e.code for e in self.session.events if e.category == "deviation")
        if not counts:
            return
        card = Card(title=tr("Наблюдаемые отклонения"))
        for code, n in counts.most_common():
            sample = next(e for e in self.session.events if e.code == code)
            unit = Unit(sample.unit) if sample.unit else None
            seen = "" if sample.observed is None else f" ({tr('например')} {format_value(sample.observed, unit)})"
            card.add(label(f"{tr(event_title(code))}: {n}{seen}", wrap_text=True))
        self.add(card)

    def _notes(self) -> None:
        self.notes = QPlainTextEdit(self.session.notes)
        self.notes.setPlaceholderText(tr("Заметка к сеансу"))
        self.notes.setAccessibleName(tr("Заметка к сеансу"))
        self.notes.setFixedHeight(px(80))
        self.add(Card(self.notes, hbox(button(tr("Сохранить заметку"), self._save_notes), None), title=tr("Заметка")))

    def _save_notes(self) -> None:
        self.services.repo.set_notes(self.session.id, self.notes.toPlainText())
        self.toast("ok", tr("Заметка сохранена."))

    def _technical(self) -> None:
        s = self.session
        self.add(
            label(
                f"{tr('Детектор')}: {s.detector} {s.model_id} · {tr('фильтр')}: {tr(s.filter_kind.label)} · "
                f"{tr('конфигурация')}: {s.config_hash} · {tr('кадров')}: {s.frames_total} · AI-Coach {s.app_version}",
                "small",
                wrap_text=True,
                selectable=True,
            )
        )

    def export(self) -> None:
        fmt = self.export_format.currentData()
        s = self.session
        if fmt == "series" and not self.samples:
            self.toast("warning", tr("Ряд измерений не сохранён, выберите другой формат."))
            return
        ext = "csv" if fmt == "series" else fmt
        name = safe_filename(f"{exercise_name(s.exercise_id)}_{s.started_at.astimezone():%Y-%m-%d_%H-%M}")
        folder = self.services.paths.exports
        path, _f = QFileDialog.getSaveFileName(self, tr("Экспортировать"), str(folder / f"{name}.{ext}"), f"*.{ext}")
        if not path:
            return
        try:
            export_session(s, Path(path), fmt, self.samples)
        except AICoachError as exc:
            self.show_error(exc)
            return
        self.toast("ok", f"{tr('Файл сохранён')}: {Path(path).name}")

    def _delete(self) -> None:
        if ConfirmationDialog.ask(self, tr("Удалить сеанс?"), tr("Восстановить его будет нельзя."), tr("Удалить")):
            self.services.repo.delete_session(self.session.id)
            self.go("history")
            self.toast("ok", tr("Сеанс удалён."))


def session_metrics(s: ExerciseSession) -> list[QWidget]:
    """Показатели сеанса для отчёта и для итога подхода."""
    hold = [r for r in s.reps if r.rest_value is None]
    share = "—" if s.usable_share is None else f"{s.usable_share:.0%}"
    done = [r for r in s.reps if r.status == "complete"]
    if hold:
        first = MetricCard(tr("Удержание"), duration_text(sum(r.duration for r in hold)))
    else:
        note = f"{tr('не завершено')}: {s.incomplete_reps}" if s.incomplete_reps else ""
        first = MetricCard(tr("Повторения"), str(s.completed_reps), note)
    amps = [r.amplitude for r in done if r.amplitude is not None]
    unit = Unit(done[0].unit) if done else None
    cards: list[QWidget] = [first, MetricCard(tr("Длительность"), duration_text(s.duration_s))]
    if amps:
        cards.append(MetricCard(tr("Средняя амплитуда"), format_value(sum(amps) / len(amps), unit)))
    cards.append(MetricCard(tr("Отклонения"), str(sum(e.category == "deviation" for e in s.events))))
    cards.append(MetricCard(tr("Пригодные кадры"), share))
    return cards


REP_HEADERS = [
    "№",
    "Состояние",
    "Сторона",
    "Крайнее значение",
    "Амплитуда",
    "Туда, с",
    "Крайняя точка, с",
    "Обратно, с",
]


def rep_row(r: RepRecord) -> list[str]:
    unit = Unit(r.unit)

    def sec(v: float | None) -> str:
        return "—" if v is None else f"{v:.2f}"

    return [
        str(r.index),
        tr(RepStatus(r.status).label),
        tr(Side(r.side).label),
        "—" if r.peak_value is None else format_value(r.peak_value, unit),
        "—" if r.amplitude is None else format_value(r.amplitude, unit),
        sec(r.outbound_s),
        sec(r.peak_s),
        sec(r.inbound_s),
    ]


def comparison_chart(c: RepComparison, first: int, second: int) -> ChartPanel:
    unit = measurement_unit(c.measure).label
    text = tr(measurement_label(c.measure))
    chart = ChartPanel("", tr("Доля повторения, %"), f"{text}{', ' + unit if unit else ''}")
    xs = [g * 100 for g in c.grid]
    chart.line(xs, c.first, f"{tr('Повторение')} {first}")
    chart.line(xs, c.second, f"{tr('Повторение')} {second}", dashed=True)
    return chart


def comparison_text(c: RepComparison) -> QLabel:
    unit = measurement_unit(c.measure)

    def show(v: float | None, u: Unit) -> str:
        if v is None:
            return "—"
        return f"{v:.2f} {tr('с')}" if u is Unit.SECOND else format_value(v, u)

    def pair(a: float | None, b: float | None, u: Unit) -> str:
        return f"{show(a, u)} / {show(b, u)}"

    mean, top = show(c.mean_difference, unit), show(c.max_difference, unit)
    return label(
        f"{tr('Амплитуда')}: {pair(*c.amplitude, unit)}. {tr('Длительность')}: {pair(*c.duration, Unit.SECOND)}. "
        f"{tr('Расхождение траекторий')}: {tr('среднее')} {mean}, {tr('наибольшее')} {top}. "
        f"{tr('Середина оси соответствует крайней точке движения.')}",
        "muted",
        wrap_text=True,
    )
