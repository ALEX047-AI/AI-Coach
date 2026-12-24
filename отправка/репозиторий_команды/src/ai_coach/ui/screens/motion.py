"""Motion Studio: импорт записи, анализ, покадровый просмотр, сравнение повторений, разметка."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QInputDialog,
    QListWidget,
    QMenu,
    QSlider,
    QTabWidget,
    QWidget,
)

from ai_coach.application.analysis import AnalysisResult, analyze_source
from ai_coach.application.comparison import compare_reps
from ai_coach.application.export import export_session
from ai_coach.biomechanics.measurements import MeasurementEngine, measurement_label, measurement_unit
from ai_coach.biomechanics.timeseries import derivative, find_extrema
from ai_coach.domain.enums import RepStatus
from ai_coach.domain.errors import AICoachError, OperationCancelled, VideoSourceError
from ai_coach.domain.models import ExerciseSession, GroundTruthAnnotation, GroundTruthInterval
from ai_coach.domain.motion import Image, PoseFrame
from ai_coach.exercises.autodetect import DetectionResult, ExerciseClassifier
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.feedback.catalog import event_title
from ai_coach.infrastructure.fileio import atomic_write, read_json, safe_filename, sha256_file
from ai_coach.research.experiments import annotation_to_dict, parse_annotation
from ai_coach.synthetic.scenarios import SCENARIOS
from ai_coach.ui.components.basic import (
    DataTable,
    EmptyState,
    ErrorState,
    LoadingState,
    Notice,
    button,
    clear,
    combo,
    hbox,
    icon_button,
    label,
    scroll,
    select,
    vbox,
    wrap,
)
from ai_coach.ui.components.charts import ChartPanel, Mark, Timeline
from ai_coach.ui.components.video import VideoViewport
from ai_coach.ui.i18n import tr
from ai_coach.ui.icons import icon
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.history import REP_HEADERS, comparison_chart, comparison_text, rep_row
from ai_coach.ui.theme import px, tokens
from ai_coach.ui.workers import FrameReader, Task
from ai_coach.vision.detectors import PoseDetector, SyntheticPoseDetector, create_detector, movenet_available
from ai_coach.vision.models import MODELS, ModelState
from ai_coach.vision.pose_io import load_poses
from ai_coach.vision.sources import (
    IMAGE_SUFFIXES,
    VIDEO_SUFFIXES,
    FrameSource,
    ImageSource,
    ReplaySource,
    SyntheticPoseSource,
    VideoFileSource,
    read_image,
    render_pose,
)

SPEEDS = (0.25, 0.5, 1.0, 1.5, 2.0)


class MotionScreen(Screen):
    title = "Разбор видео"
    subtitle = "Покадровый анализ записи, сравнение повторений и ручная разметка."

    def build(self) -> None:
        self.setAcceptDrops(True)
        self.path: Path | None = None
        self.scenario_id: str | None = None
        self.result: AnalysisResult | None = None
        self.record: ExerciseSession | None = None
        self.saved = False
        self.poses: list[PoseFrame] = []
        self.reader: FrameReader | None = None
        self.still: Image | None = None
        self.source_id = ""
        self.marks: list[GroundTruthInterval] = []
        self.index = 0
        self.task: Task | None = None
        self.player = QTimer(self)
        self.player.timeout.connect(self._advance)
        self._exercise = "squat"
        self._show_empty()
        for key, fn in (
            ("Space", self.toggle_play),
            (",", lambda: self.step(-1)),
            (".", lambda: self.step(1)),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)

    def enter(self, exercise_id: str | None = None, **_: Any) -> None:
        if exercise_id:
            self._exercise = exercise_id
            if self.path is not None or self.scenario_id is not None:
                select(self.exercise_box, exercise_id)

    def leave(self) -> bool:
        self.pause()
        return True

    def shutdown(self) -> None:
        self.pause()
        self._close_reader()
        super().shutdown()

    # --- Выбор источника ---
    def _show_empty(self) -> None:
        self.reset()
        self.add(
            EmptyState(
                "film",
                tr("Откройте запись упражнения"),
                tr(
                    "Видео MP4, MOV, AVI, MKV, WEBM, фотография или запись поз JSON. Файл можно перетащить в окно. Он остаётся на вашем компьютере."
                ),
                button(tr("Выбрать файл"), self.choose, role="primary", ico="folder"),
                button(tr("Открыть пример"), self._example_menu, ico="play"),
            )
        )

    def _example_menu(self) -> None:
        menu = QMenu(self)
        for sid, text in (
            ("squat.normal", tr("Приседания без замечаний")),
            ("squat.shallow", tr("Приседания с малой глубиной")),
            ("push_up.normal", tr("Отжимания без замечаний")),
            ("biceps_curl.normal", tr("Сгибание рук")),
            ("plank.hold", tr("Планка")),
        ):
            if sid in SCENARIOS:
                menu.addAction(text).triggered.connect(lambda _c=False, s=sid: self.open_example(s))
        sender = self.sender()
        anchor = sender if isinstance(sender, QWidget) else self
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))

    def choose(self) -> None:
        patterns = " ".join(f"*{s}" for s in (*VIDEO_SUFFIXES, *IMAGE_SUFFIXES, ".json", ".json.gz"))
        path, _f = QFileDialog.getOpenFileName(
            self, tr("Выбрать файл"), "", f"{tr('Видео, фото, позы')} ({patterns})"
        )
        if path:
            self.open_file(Path(path))

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent) -> None:
        self.open_file(Path(e.mimeData().urls()[0].toLocalFile()))

    def open_example(self, scenario_id: str) -> None:
        self._forget()
        self.scenario_id = scenario_id
        self._exercise = SCENARIOS[scenario_id].exercise_id
        self._show_ready(tr("Пример: синтетическая запись"))

    def open_file(self, path: Path) -> None:
        self._forget()
        try:
            self._factory(path)  # проверка расширения и размера до показа настроек
        except AICoachError as exc:
            self._show_error(exc)
            return
        self.path = path
        self._show_ready(path.name)

    def _forget(self) -> None:
        self.pause()
        if self.task is not None:
            self.task.cancel()
        self._close_reader()
        self.path, self.scenario_id, self.result, self.record = None, None, None, None
        self.poses, self.still, self.marks, self.index, self.saved = [], None, [], 0, False

    @staticmethod
    def _factory(path: Path) -> Callable[[], FrameSource]:
        name = path.name.lower()
        if name.endswith((".json", ".json.gz")):
            if not path.is_file():
                raise VideoSourceError("файл не найден", user_message="Файл не найден.")
            return lambda: ReplaySource(load_poses(path)[0], path.name, render=False)
        if path.suffix.lower() in IMAGE_SUFFIXES:
            image = ImageSource(path)
            return lambda: image
        video = VideoFileSource(path)
        return lambda: video

    @property
    def has_pixels(self) -> bool:
        """Есть ли исходное изображение, а не только запись поз."""
        return self.path is not None and not self.path.name.lower().endswith((".json", ".json.gz"))

    # --- Настройка анализа ---
    def _toolbar(self, name: str) -> None:
        self.exercise_box = combo(
            [(tr(e.name), e.id) for e in EXERCISES.values()], self._exercise, name=tr("Упражнение")
        )
        self.exercise_box.currentIndexChanged.connect(self._remember)
        self.model_box = combo(
            [
                (spec.title.replace("MediaPipe Pose Landmarker", "MediaPipe"), spec.id)
                for spec in self._ready_models()
            ],
            self.services.settings.current.model.variant,
            name=tr("Модель"),
        )
        self.model_box.setVisible(self.has_pixels)
        self.add(
            hbox(
                label(name, "h3"),
                None,
                button(tr("Другой файл"), self.choose, ico="folder"),
                spacing=8,
            ),
            hbox(
                self.exercise_box,
                self.model_box,
                button(tr("Анализировать"), self.analyze, role="primary", ico="pulse"),
                button(tr("Определить упражнение"), self.detect, ico="search"),
                None,
                spacing=8,
            ),
        )

    def _remember(self) -> None:
        self._exercise = self.exercise_box.currentData()

    def _ready_models(self) -> list[Any]:
        return [
            m
            for m in MODELS.values()
            if self.services.models.state(m.id) is ModelState.READY
            and (m.detector != "movenet" or movenet_available())
        ]

    def _show_ready(self, name: str) -> None:
        self.reset()
        self._name = name
        self._toolbar(name)
        self.slot = vbox(spacing=12)
        self.add(self.slot)
        self.view = VideoViewport()
        self.view.setMinimumHeight(px(420))
        self.view.set_text(message=tr("Выберите упражнение и нажмите «Анализировать»."))
        self.slot.addWidget(self.view)
        if self.has_pixels and not self._ready_models():
            self.slot.addWidget(
                Notice(
                    "warning",
                    tr("Модель распознавания не загружена."),
                    tr("Загрузить"),
                    lambda: self.go("settings", section="models"),
                )
            )
        try:
            self._open_pixels()
        except AICoachError as exc:
            self._show_error(exc)

    def _open_pixels(self) -> None:
        if not self.has_pixels or self.path is None:
            return
        if self.path.suffix.lower() in IMAGE_SUFFIXES:
            self.still = read_image(self.path)
            self.view.set_frame(self.still)
            return
        self.reader = FrameReader(self.path, self)
        self.reader.ready.connect(self._on_image)
        self.reader.failed.connect(self._show_error)
        self.reader.start()
        self.reader.request(0)

    def _close_reader(self) -> None:
        if self.reader is not None:
            reader, self.reader = self.reader, None
            reader.ready.disconnect(self._on_image)
            reader.stop()

    def _show_error(self, error: AICoachError) -> None:
        self._close_reader()
        self.reset()
        self.add(ErrorState(error, button(tr("Выбрать другой файл"), self.choose, role="primary", ico="folder")))
        self.path, self.scenario_id = None, None

    # --- Анализ ---
    def _pipeline(self) -> tuple[Callable[[], FrameSource], Callable[[], PoseDetector]]:
        if self.scenario_id is not None:
            scenario = SCENARIOS[self.scenario_id]
            return lambda: SyntheticPoseSource(scenario, render=False), SyntheticPoseDetector
        assert self.path is not None
        source = self._factory(self.path)
        if not self.has_pixels:
            return source, SyntheticPoseDetector
        variant = self.model_box.currentData()
        config = self.services.settings.current.model
        if variant:
            kind = "movenet" if variant.startswith("movenet") else "mediapipe"
            config = config.model_copy(update={"variant": variant, "detector": kind})
        models = self.services.models
        return source, lambda: create_detector(models, config)

    def analyze(self) -> None:
        if self.task is not None:
            return
        self.pause()
        definition = get_exercise(self.exercise_box.currentData())
        config = self.services.exercise_config(definition)
        options = self.services.analysis_options()
        profile = self.services.settings.current.active_profile_id
        make_source, make_detector = self._pipeline()
        path = self.path

        def work(task: Task) -> tuple[AnalysisResult, str]:
            source_id = f"synthetic:{self.scenario_id}" if path is None else f"sha256:{sha256_file(path)}"
            detector = make_detector()
            try:
                result = analyze_source(
                    make_source(),
                    detector,
                    definition,
                    config=config,
                    options=options,
                    progress=lambda n, total: task.report(tr("Анализ кадров"), n / total if total else None),
                    cancelled=task.is_cancelled,
                    profile_id=profile,
                    video_path=str(path) if path else None,
                )
            finally:
                detector.close()
            return result, source_id

        self._wait(tr("Анализ кадров"), work, self._on_analyzed)

    def _wait(self, text: str, work: Callable[[Task], Any], done: Callable[[Any], None]) -> None:
        self._close_reader()
        self.reset()
        loading = LoadingState(text, self._cancel_task)
        loading.setMinimumHeight(px(320))
        self.add(loading)

        def finish(result: Any) -> None:
            self.task = None
            done(result)

        def fail(error: AICoachError) -> None:
            self.task = None
            self._show_error(error)

        def cancelled() -> None:
            self.task = None
            if self.path is not None or self.scenario_id is not None:
                self._show_ready(self._name)
                self.toast("info", tr("Анализ отменён."))

        self.task = self.run_task(work, done=finish, failed=fail, cancelled=cancelled, progress=loading.progress)

    def _cancel_task(self) -> None:
        if self.task is not None:
            self.task.cancel()

    def detect(self) -> None:
        if self.task is not None:
            return
        make_source, make_detector = self._pipeline()
        conf = self.services.settings.current.min_landmark_confidence

        def work(task: Task) -> DetectionResult:
            classifier, measure = ExerciseClassifier(), MeasurementEngine(min_confidence=conf)
            best: DetectionResult | None = None
            detector = make_detector()
            try:
                with make_source() as source:
                    for frame in source:
                        if task.is_cancelled():
                            raise OperationCancelled("определение отменено")
                        classifier.push(measure.measure(detector.detect(frame)))
                        if frame.index % 15 == 0:
                            task.report(tr("Определяю упражнение"))
                            r = classifier.result()
                            if r.best and (
                                best is None or r.candidates[0].confidence > best.candidates[0].confidence
                            ):
                                best = r
            finally:
                detector.close()
            return best or classifier.result()

        self._wait(tr("Определяю упражнение"), work, self._on_detected)

    def _on_detected(self, d: DetectionResult) -> None:
        if d.best:
            self._exercise = d.best
        self._show_ready(self._name)
        if d.best:
            text = f"{tr('Похоже на')}: {tr(EXERCISES[d.best].name)} ({d.candidates[0].confidence:.0%}). {tr('Проверьте выбор и запустите анализ.')}"
            self.slot.insertWidget(0, Notice("info", text))
        else:
            self.slot.insertWidget(0, Notice("warning", f"{tr('Упражнение не определено.')} {tr(d.reason)}"))

    # --- Результат ---
    def _on_analyzed(self, payload: tuple[AnalysisResult, str]) -> None:
        result, self.source_id = payload
        self.result, self.record, self.saved = result, result.record, False
        self.poses = result.session.poses
        self.marks = []
        stored = self.services.repo.annotations(self.source_id)
        same = [a for a in stored if a.exercise_id == result.record.exercise_id]
        self.annotation = same[0] if same else None
        if self.annotation:
            self.marks = list(self.annotation.intervals)
        self.index = 0
        self._show_result()

    def _show_result(self) -> None:
        assert self.result is not None and self.record is not None
        self.reset()
        self._toolbar(self._name)
        rec, ex = self.record, get_exercise(self.record.exercise_id)
        if not rec.origin.is_real:
            self.add(Notice("info", tr("Это синтетические данные или запись поз: показана схематичная фигура.")))
        elif (rec.usable_share or 0) < 0.5:
            self.add(
                Notice(
                    "warning",
                    tr(
                        "Больше половины кадров непригодны для анализа. Результату нельзя доверять: проверьте ракурс и видимость тела."
                    ),
                )
            )
        self.view = VideoViewport()
        self.view.setMinimumHeight(px(400))
        self.view.min_confidence = self.services.settings.current.min_landmark_confidence
        self.view.show_angles = [ex.primary]
        left = vbox(self.view, self._controls(), spacing=8)
        self.tabs = QTabWidget()
        self.tabs.setFixedWidth(px(420))
        self.tabs.addTab(self._tab_summary(), tr("Итог"))
        self.tabs.addTab(self._tab_view(), tr("Вид"))
        self.tabs.addTab(self._tab_compare(), tr("Сравнение"))
        self.tabs.addTab(self._tab_marks(), tr("Разметка"))
        row = hbox(left, self.tabs, spacing=16)
        row.setStretch(0, 1)
        self.add(row)
        self.timeline = Timeline([tr("Повторения"), tr("События"), tr("Разметка")])
        self.timeline.seek.connect(self.seek_time)
        self.add(self.timeline)
        self._refresh_timeline()
        self.chart_slot = vbox(spacing=0)
        self.chart_box = combo(
            [(tr(measurement_label(n)), n) for n in ex.measurements], ex.primary, name=tr("Измерение")
        )
        self.chart_box.currentIndexChanged.connect(lambda _i: self._draw_chart())
        self.chart_mode = combo(
            [(tr("Значение и экстремумы"), "value"), (tr("Скорость изменения"), "speed")],
            "value",
            name=tr("Что показать на графике"),
        )
        self.chart_mode.currentIndexChanged.connect(lambda _i: self._draw_chart())
        self.add(
            hbox(
                label(tr("График измерения"), "h3"),
                None,
                self.chart_box,
                self.chart_mode,
                button(tr("Сохранить PNG"), self._save_chart, ico="download"),
            ),
            self.chart_slot,
        )
        self._draw_chart()
        table = DataTable([tr(h) for h in REP_HEADERS], stretch=1)
        table.set_rows([rep_row(r) for r in rec.reps])
        table.fit_height()
        table.activatedRow.connect(lambda i: self.seek_time(rec.reps[i].started_at))
        if rec.reps:
            self.add(label(tr("Повторения"), "h2"), table)
        self.add(None)
        try:
            self._open_pixels()
        except AICoachError as exc:
            self._show_error(exc)
            return
        self.seek_index(0)

    def _controls(self) -> QWidget:
        self.play_button = icon_button("play", tr("Воспроизвести или остановить (пробел)"), self.toggle_play)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, max(0, len(self.poses) - 1))
        self.slider.setAccessibleName(tr("Положение в записи"))
        self.slider.valueChanged.connect(self._on_slider)
        self.speed = combo([(f"{s:g}×", s) for s in SPEEDS], 1.0, name=tr("Скорость"))
        self.speed.currentIndexChanged.connect(lambda _i: self._retime())
        self.time_label = label("", "muted")
        self.time_label.setMinimumWidth(px(190))
        row = hbox(
            icon_button("prev_frame", tr("Предыдущий кадр (,)"), lambda: self.step(-1)),
            self.play_button,
            icon_button("next_frame", tr("Следующий кадр (.)"), lambda: self.step(1)),
            self.slider,
            self.time_label,
            self.speed,
            spacing=6,
        )
        row.setStretch(3, 1)
        return wrap(row)

    def _tab_summary(self) -> QWidget:
        assert self.record is not None
        rec = self.record
        box = vbox(spacing=10, margins=(4, 12, 4, 4))
        ex = get_exercise(rec.exercise_id)
        hold = sum(r.duration for r in rec.reps if r.rest_value is None)
        main = f"{hold:.1f} {tr('с')}" if ex.primary and hold else str(rec.completed_reps)
        box.addWidget(label(tr("Удержание") if hold else tr("Завершённые повторения"), "muted"))
        box.addWidget(label(main, "metric"))
        if rec.incomplete_reps:
            box.addWidget(label(f"{tr('Не завершено')}: {rec.incomplete_reps}", "muted"))
        share = "—" if rec.usable_share is None else f"{rec.usable_share:.0%}"
        box.addWidget(label(f"{tr('Пригодные кадры')}: {share} {tr('из')} {rec.frames_total}", "muted"))
        box.addWidget(label(tr("События"), "h3"))
        events = QListWidget()
        events.setAccessibleName(tr("События"))
        for e in rec.events:
            events.addItem(f"{e.media_time:.1f} {tr('с')}  {tr(event_title(e.code))}")
        if not rec.events:
            box.addWidget(label(tr("Отклонений не найдено."), "muted"))
        else:
            events.itemClicked.connect(lambda _i: self.seek_time(rec.events[events.currentRow()].media_time))
            events.itemActivated.connect(lambda _i: self.seek_time(rec.events[events.currentRow()].media_time))
            box.addWidget(events, 1)
        self.save_button = button(tr("Сохранить в историю"), self.save, role="primary", ico="check")
        self.save_button.setEnabled(not self.saved)
        self.format_box = combo(
            [("HTML", "html"), ("JSON", "json"), (tr("CSV: повторения"), "csv"), (tr("CSV: измерения"), "series")],
            name=tr("Формат"),
        )
        box.addWidget(self.save_button)
        box.addLayout(hbox(self.format_box, button(tr("Экспортировать"), self.export, ico="download"), None))
        if not rec.events:
            box.addStretch(1)
        return wrap(box)

    def _tab_view(self) -> QWidget:
        assert self.record is not None
        box = vbox(spacing=8, margins=(4, 12, 4, 4))
        for text, attr in ((tr("Скелет"), "show_skeleton"), (tr("Точки"), "show_points")):
            c = QCheckBox(text)
            c.setChecked(True)
            c.toggled.connect(lambda on, a=attr: self._toggle_view(a, on))
            box.addWidget(c)
        box.addWidget(label(tr("Подписи на кадре"), "h3"))
        ex = get_exercise(self.record.exercise_id)
        for name in dict.fromkeys((ex.primary, *ex.measurements)):
            c = QCheckBox(tr(measurement_label(name)))
            c.setChecked(name == ex.primary)
            c.toggled.connect(lambda on, n=name: self._toggle_angle(n, on))
            box.addWidget(c)
        box.addWidget(
            label(
                tr("Левая сторона показана сплошной голубой линией, правая — штриховой жёлтой."),
                "small",
                wrap_text=True,
            )
        )
        box.addStretch(1)
        return scroll(wrap(box))

    def _toggle_view(self, attr: str, on: bool) -> None:
        setattr(self.view, attr, on)
        self.view.update()

    def _toggle_angle(self, name: str, on: bool) -> None:
        names = [n for n in self.view.show_angles if n != name]
        self.view.show_angles = [*names, name] if on else names
        self.view.update()

    def _tab_compare(self) -> QWidget:
        assert self.record is not None
        box = vbox(spacing=8, margins=(4, 12, 4, 4))
        self.rated = [
            r for r in self.record.reps if r.status == "complete" and r.rest_value is not None and r.peak_time
        ]
        if len(self.rated) < 2:
            box.addWidget(
                label(tr("Для сравнения нужно не меньше двух завершённых повторений."), "muted", wrap_text=True)
            )
        else:
            items = [(f"{tr('Повторение')} {r.index}", i) for i, r in enumerate(self.rated)]
            self.first = combo(items, 0, name=tr("Первое повторение"))
            self.second = combo(items, len(items) - 1, name=tr("Второе повторение"))
            for c in (self.first, self.second):
                c.currentIndexChanged.connect(lambda _i: self._compare())
            box.addLayout(hbox(self.first, self.second, None))
            self.compare_slot = vbox(spacing=8)
            box.addLayout(self.compare_slot)
            self._compare()
        box.addStretch(1)
        return wrap(box)

    def _compare(self) -> None:
        assert self.record is not None and self.result is not None
        clear(self.compare_slot)
        a, b = self.rated[self.first.currentData()], self.rated[self.second.currentData()]
        try:
            c = compare_reps(self.result.session.samples, a, b, get_exercise(self.record.exercise_id).primary)
        except AICoachError as exc:
            self.compare_slot.addWidget(Notice("info", tr(exc.user_message)))
            return
        self.compare_slot.addWidget(comparison_chart(c, a.index, b.index))
        self.compare_slot.addWidget(comparison_text(c))

    # --- Разметка ---
    def _tab_marks(self) -> QWidget:
        box = vbox(spacing=8, margins=(4, 12, 4, 4))
        box.addWidget(
            label(
                tr("Отметьте границы вручную. Разметка нужна, чтобы посчитать точность в «Исследованиях»."),
                "muted",
                wrap_text=True,
            )
        )
        self.mark_kind = combo(
            [
                (tr("Повторение"), "repetition"),
                (tr("Участок упражнения"), "exercise"),
                (tr("Событие"), "event"),
                (tr("Фаза"), "phase"),
            ],
            name=tr("Вид метки"),
        )
        self.mark_start: float | None = None
        self.start_button = button(tr("Начало здесь"), self._mark_begin, ico="flag")
        self.end_button = button(tr("Конец здесь"), self._mark_end, ico="flag")
        self.end_button.setEnabled(False)
        box.addWidget(self.mark_kind)
        box.addLayout(hbox(self.start_button, self.end_button, None))
        self.mark_list = QListWidget()
        self.mark_list.setAccessibleName(tr("Метки"))
        self.mark_list.itemActivated.connect(lambda _i: self.seek_time(self.marks[self.mark_list.currentRow()].start))
        box.addWidget(self.mark_list, 1)
        box.addLayout(
            hbox(
                icon_button("edit", tr("Комментарий к метке"), self._mark_comment),
                icon_button("trash", tr("Удалить метку"), self._mark_delete),
                None,
                icon_button("folder", tr("Загрузить разметку"), self._marks_import),
                icon_button("download", tr("Экспортировать разметку"), self._marks_export),
            )
        )
        box.addWidget(button(tr("Сохранить разметку"), self._marks_save, role="primary"))
        self._refresh_marks()
        return wrap(box)

    @property
    def now(self) -> float:
        return self.poses[self.index].media_time if self.poses else 0.0

    def _mark_begin(self) -> None:
        self.mark_start = self.now
        self.end_button.setEnabled(True)
        self.start_button.setText(f"{tr('Начало')}: {self.now:.2f} {tr('с')}")

    def _mark_end(self) -> None:
        if self.mark_start is None:
            return
        start, end = sorted((self.mark_start, self.now))
        kind = self.mark_kind.currentData()
        n = sum(m.kind == kind for m in self.marks) + 1
        self.marks.append(GroundTruthInterval(kind=kind, label=str(n), start=start, end=end))
        self.marks.sort(key=lambda m: m.start)
        self.mark_start = None
        self.end_button.setEnabled(False)
        self.start_button.setText(tr("Начало здесь"))
        self._refresh_marks()
        self._refresh_timeline()

    def _mark_comment(self) -> None:
        i = self.mark_list.currentRow()
        if i < 0:
            return
        text, ok = QInputDialog.getText(
            self, tr("Комментарий"), tr("Комментарий к метке"), text=self.marks[i].comment
        )
        if ok:
            self.marks[i] = self.marks[i].model_copy(update={"comment": text[:500]})
            self._refresh_marks()

    def _mark_delete(self) -> None:
        i = self.mark_list.currentRow()
        if i >= 0:
            del self.marks[i]
            self._refresh_marks()
            self._refresh_timeline()

    def _refresh_marks(self) -> None:
        names = {
            "repetition": tr("Повторение"),
            "exercise": tr("Участок упражнения"),
            "event": tr("Событие"),
            "phase": tr("Фаза"),
        }
        self.mark_list.clear()
        for m in self.marks:
            tail = f"  {m.comment}" if m.comment else ""
            self.mark_list.addItem(f"{names[m.kind]} {m.label}: {m.start:.2f}–{m.end:.2f} {tr('с')}{tail}")

    def _annotation(self) -> GroundTruthAnnotation | None:
        assert self.record is not None
        old = self.annotation
        author, ok = QInputDialog.getText(
            self, tr("Автор разметки"), tr("Кто выполнил разметку"), text=old.annotator if old else ""
        )
        if not ok or not author.strip():
            return None
        reps = sum(m.kind == "repetition" for m in self.marks)
        data: dict[str, Any] = {"id": old.id} if old else {}
        return GroundTruthAnnotation(
            **data,
            source_id=self.source_id,
            source_label=self._name[:300],
            exercise_id=self.record.exercise_id,
            annotator=author.strip()[:120],
            repetition_count=reps or None,
            intervals=self.marks,
        )

    def _marks_save(self) -> None:
        a = self._annotation()
        if a is not None:
            self.services.repo.save_annotation(a)
            self.annotation = a
            self.toast("ok", tr("Разметка сохранена."))

    def _marks_export(self) -> None:
        a = self._annotation()
        if a is None:
            return
        name = safe_filename(f"{Path(self._name).stem}_markup") + ".json"
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Экспортировать разметку"), str(self.services.paths.exports / name), "*.json"
        )
        if path:
            try:
                atomic_write(Path(path), json.dumps(annotation_to_dict(a), ensure_ascii=False, indent=2))
            except AICoachError as exc:
                self.show_error(exc)
                return
            self.toast("ok", f"{tr('Файл сохранён')}: {Path(path).name}")

    def _marks_import(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, tr("Загрузить разметку"), "", "*.json")
        if not path:
            return
        try:
            a = parse_annotation(read_json(Path(path), max_bytes=10_000_000))
        except AICoachError as exc:
            self.show_error(exc)
            return
        self.annotation, self.marks = a, list(a.intervals)
        self._refresh_marks()
        self._refresh_timeline()

    # --- Шкала и график ---
    def _refresh_timeline(self) -> None:
        assert self.record is not None
        t, rec = tokens(), self.record
        marks = []
        for r in rec.reps:
            done = r.status == "complete"
            text = f"{tr('Повторение')} {r.index}: {tr(RepStatus(r.status).label)}, {r.started_at:.1f}–{r.ended_at:.1f} {tr('с')}"
            marks.append(Mark(0, r.started_at, r.ended_at, text, t.accent if done else t.muted, hatched=not done))
        for e in rec.events:
            marks.append(
                Mark(1, e.media_time, None, f"{e.media_time:.1f} {tr('с')}: {tr(event_title(e.code))}", t.warning)
            )
        for m in self.marks:
            marks.append(
                Mark(2, m.start, m.end, f"{m.label} {m.comment}".strip(), t.sport, hatched=m.kind == "exercise")
            )
        self.timeline.set_data(self.poses[-1].media_time if self.poses else 1.0, marks)

    def _draw_chart(self) -> None:
        assert self.result is not None and self.record is not None
        clear(self.chart_slot)
        name = self.chart_box.currentData()
        unit = measurement_unit(name).label
        text = tr(measurement_label(name))
        samples = self.result.session.samples
        times, values = [s.media_time for s in samples], [s.get(name) for s in samples]
        if self.chart_mode.currentData() == "speed":
            self.chart = ChartPanel("", tr("Время, с"), f"{text}, {unit}/{tr('с')}")
            self.chart.line(times, derivative(times, values))
        else:
            self.chart = ChartPanel("", tr("Время, с"), f"{text}{', ' + unit if unit else ''}")
            self.chart.line(times, values)
            known = [v for v in values if v is not None]
            swing = max(known) - min(known) if known else 0.0
            if swing > 0:  # порог 30 % размаха отделяет движения от дрожания точек
                self.chart.dots([(e.time, e.value) for e in find_extrema(times, values, prominence=0.3 * swing)])
        for r in self.record.reps:
            if r.status == "complete":
                self.chart.region(r.started_at, r.ended_at)
        self.chart.clicked.connect(self.seek_time)
        self.chart.set_cursor(self.now)
        self.chart_slot.addWidget(self.chart)

    def _save_chart(self) -> None:
        name = safe_filename(f"{Path(self._name).stem}_{self.chart_box.currentData()}") + ".png"
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Сохранить PNG"), str(self.services.paths.exports / name), "*.png"
        )
        if path:
            if self.chart.image().save(path, "PNG"):
                self.toast("ok", f"{tr('Файл сохранён')}: {Path(path).name}")
            else:
                self.toast("error", tr("Не удалось сохранить файл."))

    # --- Плеер ---
    def _fps(self) -> float:
        info = self.result.info if self.result else None
        return info.fps if info and info.fps else 30.0

    def _retime(self) -> None:
        if self.player.isActive():
            self.play()

    def play(self) -> None:
        if not self.poses or self.result is None:
            return
        self._skip = 1
        interval = 1000.0 / (self._fps() * self.speed.currentData())
        while interval * self._skip < 25:  # чаще 40 раз в секунду экран не обновляется, кадры пропускаются
            self._skip += 1
        self.player.start(round(interval * self._skip))
        self.play_button.setIcon(icon("pause"))

    def pause(self) -> None:
        if self.player.isActive():
            self.player.stop()
            self.play_button.setIcon(icon("play"))

    def toggle_play(self) -> None:
        if self.result is None:
            return
        if self.player.isActive():
            self.pause()
        else:
            if self.index >= len(self.poses) - 1:
                self.seek_index(0)
            self.play()

    def _advance(self) -> None:
        if self.index + self._skip >= len(self.poses):
            self.seek_index(len(self.poses) - 1)
            self.pause()
            return
        self.seek_index(self.index + self._skip)

    def step(self, delta: int) -> None:
        if self.result is not None:
            self.pause()
            self.seek_index(self.index + delta)

    def seek_time(self, t: float) -> None:
        if not self.poses:
            return
        times = np.fromiter((p.media_time for p in self.poses), float, len(self.poses))
        self.seek_index(int(np.argmin(np.abs(times - t))))

    def _on_slider(self, value: int) -> None:
        if value != self.index:
            self.seek_index(value)

    def seek_index(self, index: int) -> None:
        if not self.poses or self.result is None:
            return
        self.index = max(0, min(len(self.poses) - 1, index))
        pose, sample = self.poses[self.index], self.result.session.samples[self.index]
        self.slider.blockSignals(True)
        self.slider.setValue(self.index)
        self.slider.blockSignals(False)
        self.time_label.setText(f"{pose.media_time:.2f} {tr('с')} · {tr('кадр')} {self.index + 1}/{len(self.poses)}")
        self.timeline.set_position(pose.media_time)
        self.chart.set_cursor(pose.media_time)
        if self.reader is not None:
            self.reader.request(self.index)
        elif self.still is not None:
            self.view.set_frame(self.still, pose, sample)
        else:
            blank = PoseFrame(pose.media_time, {}, pose.width, pose.height, pose.source)
            w = min(960, pose.width)
            self.view.set_frame(render_pose(blank, w, round(w * pose.height / pose.width)), pose, sample)

    def _on_image(self, index: int, image: Image) -> None:
        """Скелет рисуется для того кадра, который действительно пришёл, а не для последнего запроса."""
        if self.result is None:
            self.view.set_frame(image)
        elif index < len(self.poses):
            self.view.set_frame(image, self.poses[index], self.result.session.samples[index])

    # --- Сохранение ---
    def save(self) -> None:
        if self.record is None or self.result is None or self.saved:
            return
        try:
            self.services.save_result(self.record, self.poses)
            if self.has_pixels and self.path is not None and self.result.info is not None:
                i = self.result.info
                self.services.repo.save_video_metadata(
                    self.source_id.removeprefix("sha256:"),
                    i.label,
                    i.width,
                    i.height,
                    i.fps,
                    i.frame_count,
                    i.duration,
                    i.codec,
                )
        except AICoachError as exc:
            self.show_error(exc)
            return
        self.saved = True
        self.save_button.setEnabled(False)
        self.save_button.setText(tr("Сохранено"))
        self.toast("ok", tr("Результат сохранён в истории."))

    def export(self) -> None:
        if self.record is None or self.result is None:
            return
        fmt = self.format_box.currentData()
        ext = "csv" if fmt == "series" else fmt
        name = safe_filename(f"{Path(self._name).stem}_{self.record.exercise_id}")
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Экспортировать"), str(self.services.paths.exports / f"{name}.{ext}"), f"*.{ext}"
        )
        if not path:
            return
        try:
            export_session(self.record, Path(path), fmt, self.result.session.samples)
        except AICoachError as exc:
            self.show_error(exc)
            return
        self.toast("ok", f"{tr('Файл сохранён')}: {Path(path).name}")
