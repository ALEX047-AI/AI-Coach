"""Analytics Center: показатели сохранённых сеансов."""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from ai_coach.analytics.service import Overview, TrendPoint, mixed_configurations
from ai_coach.domain.enums import DataOrigin, Unit
from ai_coach.domain.models import utc_now
from ai_coach.exercises.library import EXERCISES
from ai_coach.feedback.catalog import event_title
from ai_coach.storage.repository import REAL_ORIGINS, SessionFilter
from ai_coach.ui.components.basic import (
    Card,
    EmptyState,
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
from ai_coach.ui.components.charts import BarList, ChartPanel
from ai_coach.ui.i18n import duration_text, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.history import ORIGIN_SETS, PERIODS, exercise_name

ALL = "all"


class AnalyticsScreen(Screen):
    title = "Аналитика"
    subtitle = "Только сохранённые сеансы. Демонстрации в общую статистику не входят."

    def build(self) -> None:
        self.period = combo([(tr(n), d) for n, d in PERIODS], 30, name=tr("Период"))
        self.exercise = combo(
            [(tr("Все упражнения"), None), *((tr(e.name), e.id) for e in EXERCISES.values())], name=tr("Упражнение")
        )
        self.origin = combo([(tr(n), v) for n, v in ORIGIN_SETS], REAL_ORIGINS, name=tr("Источник"))
        self.profile = combo([], name=tr("Профиль"))
        self.config = combo([], name=tr("Конфигурация"))
        self.add(hbox(self.period, self.exercise, self.origin, self.profile, self.config, None, spacing=8))
        self.content = vbox(spacing=16)
        self.add(self.content, None)
        for c in (self.period, self.origin, self.profile, self.config):
            c.currentIndexChanged.connect(lambda _i: self._load())
        self.exercise.currentIndexChanged.connect(lambda _i: self._on_exercise())

    def enter(self, **_: Any) -> None:
        self.profile.blockSignals(True)
        self.profile.clear()
        self.profile.addItem(tr("Все профили"), ALL)
        active = self.services.settings.current.active_profile_id
        for p in self.services.repo.profiles():
            self.profile.addItem(p.name, p.id)
            if p.id == active:
                self.profile.setCurrentIndex(self.profile.count() - 1)
        self.profile.blockSignals(False)
        self._on_exercise()

    def _on_exercise(self) -> None:
        self.config.blockSignals(True)
        self.config.clear()
        self.config.addItem(tr("Любые пороги"), None)
        ex = self.exercise.currentData()
        for digest, name in self.services.repo.config_hashes(ex) if ex else []:
            self.config.addItem(f"{digest[:8]} ({name})", digest)
        self.config.setVisible(self.config.count() > 2)
        self.config.blockSignals(False)
        self._load()

    def filter(self) -> SessionFilter:
        days = self.period.currentData()
        profile = self.profile.currentData()
        return SessionFilter(
            since=utc_now() - timedelta(days=days) if days else None,
            exercise_id=self.exercise.currentData(),
            origins=tuple(DataOrigin(x) for x in self.origin.currentData()),
            profile_id=None if profile == ALL else profile,
            config_hash=self.config.currentData(),
        )

    def _load(self) -> None:
        clear(self.content)
        a, flt = self.services.analytics, self.filter()
        rows = a.sessions(flt)
        if not rows:
            self.content.addWidget(
                EmptyState(
                    "chart",
                    tr("За выбранный период данных нет"),
                    tr("Графики строятся только по сохранённым сеансам. Измените фильтры или проведите тренировку."),
                    button(tr("Начать тренировку"), lambda: self.go("live"), role="primary", ico="play"),
                )
            )
            return
        mixed = mixed_configurations(rows)
        if mixed:
            names = ", ".join(exercise_name(m) for m in mixed[:4])
            self.content.addWidget(
                Notice(
                    "warning",
                    f"{tr('Сеансы посчитаны с разными порогами или детекторами, напрямую их сравнивать нельзя')}: {names}.",
                )
            )
        self._metrics(a.overview(flt))
        days = a.reps_per_day(flt)
        if days:
            chart = ChartPanel(tr("Повторения по дням"), tr("Дата"), tr("Повторения"))
            # Не меньше недели: один столбец на всю ширину ничего не показывает.
            last = days[-1][0]
            first = min(days[0][0], last - timedelta(days=6))
            xs = [(d - first).days for d, _n in days]
            chart.bars(xs, [n for _d, n in days])
            span = (last - first).days
            step = max(1, math.ceil((span + 1) / 8))
            moments = [(x, first + timedelta(days=x)) for x in range(0, span + 1, step)]
            chart.ticks("bottom", [(x, d.strftime("%d.%m")) for x, d in moments])
            chart.plot.setXRange(-0.6, span + 0.6, padding=0)
            self.content.addWidget(Card(chart))
        cards = []
        distribution = [(exercise_name(k), v) for k, v in a.distribution(flt)]
        if distribution:
            cards.append(Card(BarList(tr("Повторения по упражнениям"), distribution), None))
        deviations = [(tr(event_title(k)), v) for k, v in a.deviations(flt)]
        if deviations:
            cards.append(Card(BarList(tr("Наблюдаемые отклонения"), deviations), None))
        if cards:
            self.content.addWidget(Grid(cards, min_width=320, max_columns=2))
        self._trends(flt)
        self._comparison(flt)

    def _metrics(self, o: Overview) -> None:
        share = "—" if o.usable_share is None else f"{o.usable_share:.0%}"
        cards = [
            MetricCard(tr("Тренировки"), str(o.workouts)),
            MetricCard(tr("Время"), duration_text(o.total_seconds)),
            MetricCard(
                tr("Повторения"),
                str(o.completed_reps),
                f"{tr('не завершено')}: {o.incomplete_reps}" if o.incomplete_reps else "",
            ),
            MetricCard(tr("Отклонения"), str(o.deviations)),
            MetricCard(tr("Пригодные кадры"), share),
        ]
        if o.hold_seconds:
            cards.insert(3, MetricCard(tr("Удержание"), duration_text(o.hold_seconds)))
        self.content.addWidget(Grid(cards, min_width=160, max_columns=6))

    def _trends(self, flt: SessionFilter) -> None:
        a = self.services.analytics
        if flt.exercise_id is None:
            self.content.addWidget(
                label(
                    tr("Выберите одно упражнение, чтобы увидеть динамику амплитуды и темпа."), "muted", wrap_text=True
                )
            )
            return
        rows = a.sessions(flt)
        unit = next((Unit(r.amplitude_unit) for r in rows if r.amplitude_unit), None)
        suffix = f", {unit.label}" if unit and unit.label else ""
        charts = []
        amplitude = a.amplitude_trend(flt)
        if len(amplitude) >= 2:
            chart = ChartPanel(tr("Средняя амплитуда"), tr("Сеанс"), f"{tr('Амплитуда')}{suffix}")
            self._points(chart, amplitude, "")
            charts.append(Card(chart))
        out, back = a.phase_trends(flt)
        if len(out) >= 2:
            chart = ChartPanel(tr("Длительность фаз"), tr("Сеанс"), tr("Время, с"))
            self._points(chart, out, tr("Туда"))
            self._points(chart, back, tr("Обратно"), dashed=True)
            charts.append(Card(chart))
        if charts:
            self.content.addWidget(Grid(charts, min_width=400, max_columns=2))
        else:
            self.content.addWidget(label(tr("Динамика появится после второго сеанса этого упражнения."), "muted"))

    @staticmethod
    def _points(chart: ChartPanel, points: list[TrendPoint], name: str, *, dashed: bool = False) -> None:
        chart.line(range(len(points)), [p.value for p in points], name, points=True, dashed=dashed)
        chart.time_axis([p.at for p in points])

    def _comparison(self, flt: SessionFilter) -> None:
        days = self.period.currentData()
        if not days:
            return
        c = self.services.analytics.compare(flt, days=days, now=utc_now())
        card = Card(title=tr("Сравнение с предыдущим таким же периодом"))
        if not c.previous.sessions:
            card.add(label(tr("В предыдущем периоде данных нет."), "muted"))
        else:
            if c.warning:
                card.add(Notice("warning", tr(c.warning)))
            for name, now, before in (
                (tr("Тренировки"), str(c.current.workouts), str(c.previous.workouts)),
                (tr("Повторения"), str(c.current.completed_reps), str(c.previous.completed_reps)),
                (tr("Время"), duration_text(c.current.total_seconds), duration_text(c.previous.total_seconds)),
                (tr("Отклонения"), str(c.current.deviations), str(c.previous.deviations)),
            ):
                card.add(label(f"{name}: {now} ({tr('было')} {before})"))
        self.content.addWidget(card)
