"""Research Lab: постановка эксперимента, запуск, результаты с ограничениями, экспорт."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from ai_coach.biomechanics.measurements import measurement_label
from ai_coach.domain.enums import FilterKind
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import BenchmarkResult, ExperimentKind, ExperimentParameters, ResearchExperiment
from ai_coach.exercises.library import EXERCISES
from ai_coach.infrastructure.fileio import atomic_write, safe_filename
from ai_coach.research.benchmark import benchmark_core, benchmark_pipeline
from ai_coach.synthetic.scenarios import scenarios_for
from ai_coach.ui.components.basic import (
    Card,
    ConfirmationDialog,
    DataTable,
    EmptyState,
    Grid,
    LoadingState,
    MetricCard,
    Notice,
    button,
    clear,
    combo,
    hbox,
    icon_button,
    label,
    no_wheel,
    vbox,
    wrap,
)
from ai_coach.ui.i18n import date_text, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px
from ai_coach.ui.workers import Task
from ai_coach.vision.models import MODELS, ModelState
from ai_coach.vision.sources import IMAGE_SUFFIXES, VIDEO_SUFFIXES

KIND = {
    ExperimentKind.COUNTING: "Точность подсчёта",
    ExperimentKind.FILTERS: "Сравнение фильтров",
    ExperimentKind.MODELS: "Сравнение моделей",
}
STATUS = {
    "draft": "черновик",
    "running": "выполняется",
    "done": "завершён",
    "failed": "ошибка",
    "cancelled": "отменён",
}
FILE = "file"


def num(v: Any, digits: int = 2, unit: str = "") -> str:
    return "—" if v is None else f"{v:.{digits}f}{unit}"


class LabScreen(Screen):
    title = "Исследования"
    subtitle = (
        "Воспроизводимые эксперименты с настройками анализа. Метрики качества считаются только при наличии эталона."
    )

    def build(self) -> None:
        self.task: Task | None = None
        self.tabs = QTabWidget()
        self.results = vbox(spacing=12, margins=(0, 14, 0, 0))
        self.bench = vbox(spacing=12, margins=(0, 14, 0, 0))
        self.tabs.addTab(self._form(), tr("Новый эксперимент"))
        self.tabs.addTab(wrap(self.results), tr("Результаты"))
        self.tabs.addTab(wrap(self.bench), tr("Производительность"))
        self.add(self.tabs)
        self.tabs.currentChanged.connect(lambda _i: self._refresh())

    def enter(self, **_: Any) -> None:
        self._refresh()

    def _refresh(self) -> None:
        if self.task is not None:
            return
        if self.tabs.currentIndex() == 1:
            self._list()
        elif self.tabs.currentIndex() == 2:
            self._benchmarks()

    # --- Постановка ---
    def _form(self) -> QWidget:
        form = QFormLayout()
        form.setHorizontalSpacing(px(20))
        form.setVerticalSpacing(px(12))
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.kind = combo([(tr(v), k) for k, v in KIND.items()], name=tr("Вид эксперимента"))
        self.name = QLineEdit()
        self.name.setMaxLength(120)
        self.name.setPlaceholderText(tr("Например: влияние шума на счёт приседаний"))
        self.hypothesis = QPlainTextEdit()
        self.hypothesis.setPlaceholderText(tr("Что вы ожидаете увидеть и почему"))
        self.hypothesis.setFixedHeight(px(70))
        self.exercise = combo([(tr(e.name), e.id) for e in EXERCISES.values()], name=tr("Упражнение"))
        self.source = combo([], name=tr("Источник"))
        self.source.setMinimumWidth(px(360))
        self.file_label = label("", "small", wrap_text=True)
        self.filter = combo([(tr(f.label), f) for f in FilterKind], FilterKind.ONE_EURO, name=tr("Фильтр"))
        ready = [(m.title, m.id) for m in MODELS.values() if self.services.models.state(m.id) is ModelState.READY]
        self.model_a = combo(ready, self.services.settings.current.model.variant, name=tr("Модель"))
        self.model_b = combo(ready, "pose_landmarker_full", name=tr("Вторая модель"))
        self.truth_path: Path | None = None
        self.truth_label = label(tr("не выбрана"), "muted", wrap_text=True)
        self.window_box = QCheckBox(tr("Только участок, отмеченный как упражнение"))
        self.window_box.setEnabled(False)
        self.max_frames = no_wheel(QSpinBox())
        self.max_frames.setRange(0, 100000)
        self.max_frames.setSpecialValueText(tr("все кадры"))
        self.max_frames.setSingleStep(100)
        self.media: Path | None = None
        fields: tuple[tuple[str, QWidget], ...] = (
            ("Вид эксперимента", self.kind),
            ("Название", self.name),
            ("Гипотеза", self.hypothesis),
            ("Упражнение", self.exercise),
            ("Источник", self.source),
        )
        for name, w in fields:
            form.addRow(label(tr(name)), w)
            w.setAccessibleName(tr(name))
        form.addRow("", self.file_label)
        self.filter_row = label(tr("Фильтр"))
        form.addRow(self.filter_row, self.filter)
        self.model_row, self.model_b_row = label(tr("Модель")), label(tr("Вторая модель"))
        form.addRow(self.model_row, self.model_a)
        form.addRow(self.model_b_row, self.model_b)
        self.truth_row = label(tr("Эталонная разметка"))
        self.truth_field = wrap(
            hbox(button(tr("Выбрать разметку"), self._choose_truth, ico="folder"), self.truth_label, None)
        )
        form.addRow(self.truth_row, self.truth_field)
        form.addRow("", self.window_box)
        form.addRow(label(tr("Предел кадров")), self.max_frames)
        self.kind.currentIndexChanged.connect(lambda _i: self._sync())
        self.exercise.currentIndexChanged.connect(lambda _i: self._sources())
        self.source.activated.connect(lambda _i: self._on_source())
        self.form_message = vbox(spacing=0)
        self.run_button = button(tr("Запустить"), self.run, role="primary", ico="play")
        box = vbox(
            Card(form),
            self.form_message,
            hbox(self.run_button, None),
            None,
            spacing=12,
            margins=(0, 14, 0, 0),
        )
        self._sources()
        self._sync()
        w = wrap(box)
        w.setMaximumWidth(px(900))
        return w

    def _sources(self) -> None:
        self.source.clear()
        for s in scenarios_for(self.exercise.currentData()):
            self.source.addItem(f"{tr('Синтетика')}: {tr(s.title)}", f"synthetic:{s.id}")
        if self.media is not None:
            self.source.addItem(self.media.name, str(self.media))
            self.source.setCurrentIndex(self.source.count() - 1)
        self.source.addItem(tr("Выбрать файл…"), FILE)

    def _on_source(self) -> None:
        if self.source.currentData() != FILE:
            self._sync()
            return
        patterns = " ".join(f"*{s}" for s in (*VIDEO_SUFFIXES, *IMAGE_SUFFIXES, ".json", ".json.gz"))
        path, _f = QFileDialog.getOpenFileName(
            self, tr("Выбрать файл"), "", f"{tr('Видео, фото, позы')} ({patterns})"
        )
        self.set_media(Path(path) if path else None)

    def set_media(self, path: Path | None) -> None:
        self.media = path
        self._sources()
        self._sync()

    def _pixels(self) -> bool:
        data = str(self.source.currentData())
        return not data.startswith("synthetic:") and data != FILE and not data.lower().endswith((".json", ".json.gz"))

    def _sync(self) -> None:
        kind = self.kind.currentData()
        models = kind == ExperimentKind.MODELS
        for w in (self.filter_row, self.filter, self.truth_row, self.truth_field, self.window_box):
            w.setVisible(not models)
        self.filter.setVisible(kind == ExperimentKind.COUNTING)
        self.filter_row.setVisible(kind == ExperimentKind.COUNTING)
        for w in (self.model_row, self.model_a):
            w.setVisible(models or self._pixels())
        for w in (self.model_b_row, self.model_b):
            w.setVisible(models)
        data = str(self.source.currentData())
        if data.startswith("synthetic:"):
            text = tr("Эталон синтетического сценария известен по построению. Точности на людях он не показывает.")
            if models:
                text = tr("Для сравнения моделей нужны изображения: выберите видео или фотографию.")
            self.file_label.setText(text)
        else:
            self.file_label.setText("")

    def _choose_truth(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, tr("Выбрать разметку"), "", "*.json")
        self.truth_path = Path(path) if path else None
        self.truth_label.setText(self.truth_path.name if self.truth_path else tr("не выбрана"))
        self.window_box.setEnabled(self.truth_path is not None)

    def run(self) -> None:
        if self.task is not None:
            return
        clear(self.form_message)
        data = str(self.source.currentData())
        if data == FILE:
            self.form_message.addWidget(Notice("error", tr("Выберите источник.")))
            return
        kind = ExperimentKind(self.kind.currentData())
        title = self.name.text().strip() or f"{tr(KIND[kind])}: {self.source.currentText()}"[:120]
        experiment = ResearchExperiment(
            title=title,
            hypothesis=self.hypothesis.toPlainText().strip()[:2000],
            kind=kind,
            parameters=ExperimentParameters(
                exercise_id=self.exercise.currentData(),
                source=data,
                model_variant=(self.model_a.currentData() or "") if self._pixels() else "",
                second_model_variant=self.model_b.currentData() if kind is ExperimentKind.MODELS else None,
                filter_kind=self.filter.currentData(),
                ground_truth_path=str(self.truth_path) if self.truth_path else None,
                exercise_window=self.truth_path is not None and self.window_box.isChecked(),
                max_frames=max(10, self.max_frames.value()) if self.max_frames.value() else None,
            ),
        )
        runner, repo = self.services.experiments, self.services.repo

        def work(task: Task) -> ResearchExperiment:
            done = runner.run(experiment, progress=task.report, cancelled=task.is_cancelled)
            repo.save_experiment(done)
            return done

        self.tabs.setCurrentIndex(1)
        self._wait(self.results, title, work, self._finished)

    def _wait(self, slot: Any, text: str, work: Any, done: Any) -> None:
        clear(slot)
        loading = LoadingState(text, self._cancel_task)
        loading.setMinimumHeight(px(260))
        slot.addWidget(loading)
        self.run_button.setEnabled(False)

        def finish(result: Any) -> None:
            self.task = None
            self.run_button.setEnabled(True)
            done(result)

        def fail(error: AICoachError) -> None:
            finish_none()
            self.show_error(error)

        def finish_none() -> None:
            self.task = None
            self.run_button.setEnabled(True)
            self._refresh()

        self.task = self.run_task(work, done=finish, failed=fail, cancelled=finish_none, progress=loading.progress)

    def _cancel_task(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def _finished(self, e: ResearchExperiment) -> None:
        self._show(e)

    # --- Результаты ---
    def _list(self) -> None:
        clear(self.results)
        self.rows = self.services.repo.experiments()
        if not self.rows:
            self.results.addWidget(
                EmptyState(
                    "lab",
                    tr("Экспериментов пока нет"),
                    tr("Поставьте первый: например, сравните фильтры на сценарии с шумом."),
                    button(tr("Новый эксперимент"), lambda: self.tabs.setCurrentIndex(0), role="primary"),
                )
            )
            return
        table = DataTable(
            [tr(h) for h in ("Дата", "Название", "Вид эксперимента", "Упражнение", "Состояние")], stretch=1
        )
        table.set_rows(
            [
                [
                    date_text(e.created_at),
                    e.title,
                    tr(KIND[e.kind]),
                    tr(EXERCISES[e.parameters.exercise_id].name) if e.parameters.exercise_id in EXERCISES else "—",
                    tr(STATUS[e.status]),
                ]
                for e in self.rows
            ]
        )
        table.setMinimumHeight(px(320))
        table.selectRow(0)
        table.activatedRow.connect(lambda i: self._show(self.rows[i]))
        self.results.addWidget(table)
        self.results.addLayout(
            hbox(
                button(tr("Открыть"), lambda: self._show(self.rows[max(0, table.currentRow())]), role="primary"), None
            )
        )

    def _show(self, e: ResearchExperiment) -> None:
        clear(self.results)
        box = self.results
        box.addLayout(
            hbox(
                button(tr("Все эксперименты"), self._list, ico="back"),
                None,
                button(tr("Экспортировать JSON"), lambda: self._export(e), ico="download"),
                icon_button("trash", tr("Удалить эксперимент"), lambda: self._delete(e)),
            )
        )
        box.addWidget(label(e.title, "h2", wrap_text=True))
        if e.hypothesis:
            box.addWidget(label(f"{tr('Гипотеза')}: {e.hypothesis}", "muted", wrap_text=True))
        if e.status == "failed":
            box.addWidget(Notice("error", tr("Эксперимент не выполнен."), detail=e.error))
        elif e.status == "cancelled":
            box.addWidget(Notice("warning", tr("Эксперимент отменён, результата нет.")))
        elif e.status == "done":
            {
                ExperimentKind.COUNTING: self._counting,
                ExperimentKind.FILTERS: self._filters,
                ExperimentKind.MODELS: self._models,
            }[e.kind](e.results)
        if e.limitations:
            card = Card(title=tr("Ограничения вывода"))
            for text in e.limitations:
                card.add(label(f"• {tr(text)}", wrap_text=True))
            box.addWidget(card)
        env = e.environment
        box.addWidget(
            label(
                f"{tr('Вход')}: {e.input_id}\n{tr('Окружение')}: AI-Coach {env.get('ai_coach')}, Python {env.get('python')}, "
                f"{env.get('os')}, {env.get('cpu')}",
                "small",
                wrap_text=True,
                selectable=True,
            )
        )
        box.addStretch(1)

    def _counting(self, r: dict[str, Any]) -> None:
        q = r["quality"]
        cards = [
            MetricCard(tr("Найдено повторений"), str(r["completed"]), f"{tr('не завершено')}: {r['incomplete']}"),
            MetricCard(tr("Пригодные кадры"), num((r["usable_share"] or 0) * 100, 0, "%")),
        ]
        if q["available"]:
            if "reference_count" in q:
                cards.insert(1, MetricCard(tr("По разметке"), str(q["reference_count"])))
                cards.append(MetricCard(tr("Ошибка счёта"), str(q["absolute_count_error"])))
            if "intervals" in q:
                i = q["intervals"]
                cards += [
                    MetricCard("Precision", num(i["precision"])),
                    MetricCard("Recall", num(i["recall"])),
                    MetricCard("F1", num(i["f1"]), f"IoU ≥ {i['iou_threshold']}"),
                ]
            if q["events"]["available"]:
                i = q["events"]
                cards += [
                    MetricCard(tr("F1 событий"), num(i["f1"]), f"P {num(i['precision'])}, R {num(i['recall'])}"),
                ]
        self.results.addWidget(Grid(cards, min_width=170, max_columns=6))
        if q["available"]:
            for name, m in q["measurements"].items():
                self.results.addWidget(
                    label(
                        f"{name}: {tr('эталон')} {num(m['reference'], 1)}, {tr('измерено')} {num(m['measured'], 1)}, "
                        f"{tr('ошибка')} {num(m['absolute_error'], 1)}",
                        "small",
                    )
                )
            self.results.addWidget(label(f"{tr('Автор разметки')}: {q['annotator']}", "muted", wrap_text=True))
        else:
            self.results.addWidget(Notice("info", tr(q["reason"])))

    def _filters(self, r: dict[str, Any]) -> None:
        table = DataTable(
            [
                tr(h)
                for h in (
                    "Фильтр",
                    "Повторения",
                    "Ошибка счёта",
                    "Шероховатость",
                    "Задержка, мс",
                    "Изменение амплитуды",
                )
            ]
        )
        rows = []
        for f in r["filters"]:
            lag = f["lag_s"]
            rows.append(
                [
                    tr(FilterKind(f["filter"]).label),
                    str(f["completed"]),
                    str(f.get("absolute_count_error", "—")),
                    num(f["roughness"]),
                    num(None if lag is None else lag * 1000, 0),
                    num(f["mean_amplitude"] and f["amplitude_change"], 2),
                ]
            )
        table.set_rows(rows)
        table.fit_height()
        self.results.addWidget(table)
        self.results.addWidget(
            label(
                f"{tr('Измерение')}: {tr(measurement_label(r['measure']))}. {tr('Задержка считается относительно')}: {tr(r['lag_reference'])}. "
                f"{tr('Меньшая шероховатость означает более гладкий ряд.')}",
                "muted",
                wrap_text=True,
            )
        )

    def _models(self, r: dict[str, Any]) -> None:
        table = DataTable(
            [
                tr(h)
                for h in ("Модель", "Кадры", "Человек найден", "Видимые точки", "Инференс, мс", "p95, мс", "Дрожание")
            ]
        )
        rows = []
        for name, m in r["models"].items():
            t = m["inference_ms"] or {}
            rows.append(
                [
                    MODELS[name].title if name in MODELS else name,
                    str(m["frames"]),
                    num((m["detected_share"] or 0) * 100, 0, "%"),
                    num((m["visible_points_share"] or 0) * 100, 0, "%"),
                    num(t.get("median"), 1),
                    num(t.get("p95"), 1),
                    num(m["jitter_torso"], 4),
                ]
            )
        table.set_rows(rows)
        table.fit_height()
        self.results.addWidget(table)
        a = r["agreement"]
        self.results.addWidget(
            label(
                f"{tr('Медианное расхождение точек')}: {num(a['median'], 3)} ({tr(a['unit'])}), {tr('кадров')}: {a['frames_compared']}. "
                f"{tr(a['note'])}",
                "muted",
                wrap_text=True,
            )
        )

    def _export(self, e: ResearchExperiment) -> None:
        name = safe_filename(e.title) + ".json"
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Экспортировать JSON"), str(self.services.paths.exports / name), "*.json"
        )
        if path:
            try:
                atomic_write(Path(path), json.dumps(e.model_dump(mode="json"), ensure_ascii=False, indent=2))
            except AICoachError as exc:
                self.show_error(exc)
                return
            self.toast("ok", f"{tr('Файл сохранён')}: {Path(path).name}")

    def _delete(self, e: ResearchExperiment) -> None:
        if ConfirmationDialog.ask(self, tr("Удалить эксперимент?"), e.title, tr("Удалить")):
            self.services.repo.delete_experiment(e.id)
            self._list()

    # --- Производительность ---
    def _benchmarks(self) -> None:
        clear(self.bench)
        self.bench.addWidget(
            label(
                tr("Измерения относятся к этому компьютеру. Во время измерения закройте тяжёлые программы."),
                "muted",
                wrap_text=True,
            )
        )
        self.bench.addLayout(
            hbox(
                button(tr("Измерить ядро"), self.bench_core, role="primary", ico="timer"),
                button(tr("Измерить полный путь на видео"), self._bench_video, ico="film"),
                None,
            )
        )
        rows = self.services.repo.benchmarks()
        if not rows:
            self.bench.addWidget(EmptyState("timer", tr("Измерений пока нет")))
            return
        table = DataTable(
            [tr(h) for h in ("Дата", "Сценарий", "Показатель", "Медиана", "Среднее", "p95", "Мин.", "Макс.", "n")],
            stretch=1,
        )
        table.set_rows(
            [
                [
                    date_text(b.created_at),
                    b.scenario,
                    k,
                    num(s.median),
                    num(s.mean),
                    num(s.p95),
                    num(s.minimum),
                    num(s.maximum),
                    str(s.n),
                ]
                for b in rows
                for k, s in b.metrics.items()
            ]
        )
        table.fit_height(14)
        self.bench.addWidget(table)

    def _save_benchmark(self, b: BenchmarkResult) -> None:
        self.services.repo.save_benchmark(b)
        self._benchmarks()

    def bench_core(self) -> None:
        self._wait(
            self.bench,
            tr("Измеряю ядро"),
            lambda task: benchmark_core(cancelled=task.is_cancelled),
            self._save_benchmark,
        )

    def _bench_video(self) -> None:
        variant = self.services.settings.current.model.variant
        if self.services.models.state(variant) is not ModelState.READY:
            self.toast("warning", tr("Модель распознавания не загружена."))
            return
        path, _f = QFileDialog.getOpenFileName(
            self, tr("Выбрать файл"), "", f"{tr('Видео')} ({' '.join('*' + s for s in VIDEO_SUFFIXES)})"
        )
        if path:
            models = self.services.models
            self._wait(
                self.bench,
                tr("Измеряю полный путь"),
                lambda task: benchmark_pipeline(models, Path(path), variant, cancelled=task.is_cancelled),
                self._save_benchmark,
            )
