"""Live Training: свободная тренировка и выполнение программы."""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import replace
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QProgressBar, QStackedWidget, QVBoxLayout, QWidget

from ai_coach.application.session import AnalysisSession
from ai_coach.domain.enums import DataOrigin, ExerciseKind, ObservationStatus, PhaseName, RepStatus
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import ExerciseSession, WorkoutExercise, WorkoutPlan
from ai_coach.exercises.definition import ExerciseDefinition
from ai_coach.exercises.engine import phase_label
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.feedback.catalog import TEMPLATES, event_title
from ai_coach.synthetic.scenarios import SCENARIOS
from ai_coach.ui.components.basic import (
    Card,
    ConfirmationDialog,
    Grid,
    Notice,
    StateView,
    StatusIndicator,
    button,
    clear,
    combo,
    hbox,
    label,
    scroll,
    select,
    set_role,
    vbox,
    wrap,
)
from ai_coach.ui.components.feedback import FeedbackPanel
from ai_coach.ui.components.video import ExerciseIllustration, VideoViewport
from ai_coach.ui.i18n import camera_name, duration_text, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.history import LOW_USABLE, session_metrics
from ai_coach.ui.theme import px
from ai_coach.ui.voice import Voice
from ai_coach.ui.workers import LiveUpdate, LiveWorker
from ai_coach.vision.detectors import SyntheticPoseDetector, create_detector
from ai_coach.vision.models import ModelState
from ai_coach.vision.sources import CameraSource, FrameSource, SyntheticPoseSource
from ai_coach.workouts.runner import Stage, WorkoutRunner

AUTO = "auto"
DEMO = "demo"
MIN_SAVE_S = 1.0
AUTO_FINISH_S = 3.0
MAX_SERIES_FRAMES = 36_000
"""Двадцать минут одного подхода при 30 кадрах в секунду, около 200 МБ памяти."""


class LiveScreen(Screen):
    title = "Живая тренировка"
    subtitle = "Камера считает повторения и подсказывает по ходу движения. Видео не покидает компьютер."
    scrollable = False

    def build(self) -> None:
        self.worker: LiveWorker | None = None
        self.runner: WorkoutRunner | None = None
        self.free = True
        """Свободная тренировка: одно упражнение без цели, подход завершает пользователь."""
        self.plan: WorkoutPlan | None = None
        self.session: AnalysisSession | None = None
        self.results: list[ExerciseSession] = []
        self.auto = False
        self.voice = Voice(self)
        self._saved_workout = False

        self.view = VideoViewport()
        self.panel = vbox(spacing=12)
        side = wrap(self.panel)
        self.side_area = scroll(side)
        self.side_area.setFixedWidth(px(316))
        self.preview = QWidget()
        self.preview.setObjectName("card")
        self.preview.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.preview.setLayout(vbox(spacing=10, margins=24))
        self.main = QStackedWidget()
        self.preview_area = scroll(self.preview)
        self.main.addWidget(self.preview_area)
        self.main.addWidget(self.view)
        self.result = vbox(spacing=16)
        self.result_area = scroll(wrap(self.result))
        self.main.addWidget(self.result_area)
        row = hbox(self.main, self.side_area, spacing=18)
        row.setStretch(0, 1)
        self.body.addLayout(row, 1)

        self.clock = QTimer(self)
        self.clock.setInterval(100)
        self.clock.timeout.connect(self._tick)
        self._show_setup()

    # --- Состояние «настройка» ---
    def enter(self, plan: WorkoutPlan | None = None, exercise_id: str | None = None, **_: Any) -> None:
        if self.worker is not None:
            return
        self.plan = plan
        self._show_setup(exercise_id)

    def _show_setup(self, exercise_id: str | None = None) -> None:
        clear(self.panel)
        clear(self.result)
        s = self.services.settings.current
        self.view.set_frame(None)
        self.view.set_text(message="", big="", badge="")
        self.main.setCurrentWidget(self.preview_area)
        self.exercise_box: Any = None
        if self.plan is not None:
            card = Card(title=self.plan.title)
            for item in self.plan.exercises:
                card.add(label(f"{tr(get_exercise(item.exercise_id).name)}: {_target_text(item)}", "muted"))
            self.panel.addWidget(card)
        else:
            items = [(tr(e.name), e.id) for e in EXERCISES.values()]
            items.append((tr("Определить автоматически"), AUTO))
            self.exercise_box = combo(items, exercise_id or "squat", name=tr("Упражнение"))
            self.exercise_box.currentIndexChanged.connect(lambda _i: self._describe())
            self.panel.addWidget(label(tr("Упражнение"), "muted"))
            self.panel.addWidget(self.exercise_box)
            self.hint = label("", "muted", wrap_text=True)
            self.panel.addWidget(self.hint)
        self.source_box = combo(
            [
                (camera_name(s.camera_index), s.camera_index),
                (tr("Демонстрация без камеры"), DEMO),
            ],
            s.camera_index,
            name=tr("Источник"),
        )
        self.panel.addWidget(label(tr("Источник"), "muted"))
        self.panel.addWidget(self.source_box)
        self.record_box = QCheckBox(tr("Записывать видео на этот компьютер"))
        self.record_box.setVisible(s.allow_video_recording)
        self.panel.addWidget(self.record_box)
        self.start_button = button(tr("Начать"), self.start, role="primary", ico="play")
        self.panel.addWidget(self.start_button)
        self.panel.addWidget(
            label(
                tr("Отступите так, чтобы тело помещалось в кадр целиком. При боли прекратите упражнение."),
                "muted",
                wrap_text=True,
            )
        )
        self.panel.addSpacing(px(8))
        self.demo_button = button(tr("Показать демонстрацию"), self.show_demo, ico="film")
        self.panel.addWidget(self.demo_button)
        self.panel.addWidget(
            label(
                tr("Демонстрация показывает схематичную фигуру. Её результаты помечаются как синтетические."),
                "small",
                wrap_text=True,
            )
        )
        self.panel.addStretch(1)
        self._describe()

    def _describe(self) -> None:
        if self.exercise_box is None:
            assert self.plan is not None
            self._show_preview(self.plan.exercises[0].exercise_id)
            return
        ex = self.exercise_box.currentData()
        if ex == AUTO:
            self.hint.setText(tr("Сделайте два-три повторения. Приложение предложит упражнение, вы подтвердите."))
            self._show_preview(None)
        else:
            self._show_preview(ex)
            self.hint.setText(f"{tr('Ракурс')}: {tr(get_exercise(ex).recommended_view.label)}")

    def _show_preview(self, exercise_id: str | None) -> None:
        """До включения камеры место кадра занимает схема движения и подготовка."""
        box = self.preview.layout()
        assert isinstance(box, QVBoxLayout)
        clear(box)
        if exercise_id is None:
            box.addStretch(1)
            box.addWidget(StateView("search", tr("Упражнение определится по движению"), self.hint.text()))
            box.addStretch(1)
        else:
            ex = get_exercise(exercise_id)
            box.addWidget(label(tr(ex.name), "h2"))
            box.addWidget(ExerciseIllustration(ex.id, animated=True, height=None), 1)
            for i, text in enumerate(ex.preparation, 1):
                box.addWidget(label(f"{i}. {tr(text)}", wrap_text=True))

    # --- Запуск ---
    def start(self) -> None:
        demo = self.source_box.currentData() == DEMO
        chosen = None if self.exercise_box is None else self.exercise_box.currentData()
        self.auto = chosen == AUTO
        self.results, self._saved_workout = [], False
        self.demo = demo
        s = self.services.settings.current
        if not self.auto:
            self._prepare_runner(self.plan or _single_plan(str(chosen)), free=self.plan is None)
        if not demo and self.services.models.state(s.model.variant) is not ModelState.READY:
            self._show_problem(
                AICoachError(
                    "модель не загружена",
                    code="AIC-MDL-MISSING",
                    user_message="Модель распознавания не загружена.",
                    action="Загрузите её в настройках или выберите демонстрацию.",
                )
            )
            return
        self._open_worker()

    def _prepare_runner(self, plan: WorkoutPlan, *, free: bool) -> None:
        self.free = free
        self._gone_since: float | None = None
        self.runner = WorkoutRunner(
            plan,
            countdown_s=self.services.settings.current.countdown_seconds,
            profile_id=self.services.settings.current.active_profile_id,
        )

    def _source(self) -> FrameSource:
        s = self.services.settings.current
        if not self.demo:
            return CameraSource(s.camera_index, s.camera_width, s.camera_height, mirror=s.camera_mirror)
        ex = "squat" if self.runner is None else self.runner.position.item.exercise_id
        scenario = SCENARIOS["plank.hold" if ex == "plank" else f"{ex}.normal"]
        return SyntheticPoseSource(scenario, realtime=True, loops=200)

    def _open_worker(self) -> None:
        s = self.services.settings.current
        config = s.model.model_copy()
        models = self.services.models
        demo = self.demo
        recording = None
        if not demo and s.allow_video_recording and self.record_box.isChecked():
            recording = self.services.paths.recordings / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.mp4"
        self.worker = LiveWorker(
            self._source(),
            SyntheticPoseDetector if demo else lambda: create_detector(models, config),
            replace(self.services.analysis_options(), keep_samples=False, max_series_frames=MAX_SERIES_FRAMES),
            recording=recording,
            parent=self,
        )
        self.worker.watch(self._definition())
        self.worker.updated.connect(self._on_update, Qt.ConnectionType.QueuedConnection)
        self.worker.failed.connect(self._on_failed)
        self.worker.ended.connect(self._on_ended)
        self.worker.start()
        self.main.setCurrentWidget(self.view)
        self.view.set_text(message=tr("Включаю камеру и загружаю модель…") if not demo else "")
        self.clock.start()
        if self.runner is not None:
            self._show_run()
        else:
            self._show_auto()

    def _definition(self) -> ExerciseDefinition | None:
        return None if self.runner is None else get_exercise(self.runner.position.item.exercise_id)

    # --- Автоопределение ---
    def _show_auto(self) -> None:
        clear(self.panel)
        self.auto_status = StatusIndicator("info", tr("Сделайте два-три повторения."))
        self.auto_choices = vbox(spacing=8)
        self.panel.addWidget(Card(self.auto_status, self.auto_choices, title=tr("Определение упражнения")))
        self.panel.addWidget(
            label(
                tr("Это проверка по признакам движения, а не нейросеть. Окончательный выбор за вами."),
                "small",
                wrap_text=True,
            )
        )
        self.panel.addWidget(button(tr("Остановить"), self.cancel, ico="stop"))
        self.panel.addStretch(1)
        self._auto_shown: tuple[str, ...] = ()

    def _update_auto(self, u: LiveUpdate) -> None:
        d = u.detection
        if d is None:
            return
        self.auto_status.set("ok" if d.best else "info", tr(d.reason))
        shown = tuple(c.exercise_id for c in d.candidates)
        if shown == self._auto_shown:
            return
        self._auto_shown = shown
        clear(self.auto_choices)
        for i, c in enumerate(d.candidates):
            text = f"{tr(EXERCISES[c.exercise_id].name)} ({c.confidence:.0%})"
            self.auto_choices.addWidget(
                button(
                    text, lambda ex=c.exercise_id: self._confirm_auto(ex), role="primary" if i == 0 and d.best else ""
                )
            )

    def _confirm_auto(self, exercise_id: str) -> None:
        self.auto = False
        self._prepare_runner(_single_plan(exercise_id), free=True)
        if self.worker is not None:
            self.worker.watch(get_exercise(exercise_id))
        self._show_run()

    # --- Выполнение ---
    def _show_run(self) -> None:
        clear(self.panel)
        assert self.runner is not None
        self.stage_label = label("", "h2", wrap_text=True)
        self.target_label = label("", "muted", wrap_text=True)
        self.counter = label("0", "counter")
        self.counter.setAccessibleName(tr("Счётчик"))
        self.phase = label("", "h3")
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.bar.setAccessibleName(tr("Ход повторения"))
        self.extra = label("", "muted", wrap_text=True)
        self.quality = StatusIndicator("idle", tr("Ожидание кадра"))
        self.feedback = FeedbackPanel()
        self.main_button = button(tr("Я готов"), self._main_action, role="primary")
        self.pause_button = button(tr("Пауза"), self._toggle_pause, ico="pause")
        self.stop_button = button(tr("Завершить"), self.finish, ico="stop")
        self.tech = label("", "small", wrap_text=True)
        self.panel.addWidget(
            Card(self.stage_label, self.target_label, self.counter, self.phase, self.bar, self.extra)
        )
        self.panel.addWidget(self.main_button)
        self.panel.addLayout(hbox(self.pause_button, self.stop_button))
        self.panel.addWidget(Card(self.quality, title=tr("Наблюдение")))
        self.panel.addWidget(Card(self.feedback, title=tr("Подсказки")))
        self.panel.addWidget(self.tech)
        self.panel.addStretch(1)
        self._refresh_stage()

    def _refresh_stage(self) -> None:
        r = self.runner
        if r is None:
            return
        item = r.position.item
        ex = get_exercise(item.exercise_id)
        self.stage_label.setText(tr("Пауза") if r.paused else tr(r.stage.label))
        if self.free:
            target = tr(ex.name)
        else:
            target = f"{tr(ex.name)}: {tr('подход')} {r.position.set_index}/{item.sets}, {_target_text(item)}"
        if r.stage is Stage.REST and r.next_position is not None:
            nxt = get_exercise(r.next_position.item.exercise_id)
            target = f"{tr('Дальше')}: {tr(nxt.name)}"
        self.target_label.setText(target)
        actions = {
            Stage.PREPARE: tr("Я готов"),
            Stage.CHECK: tr("Начать без проверки"),
            Stage.ACTIVE: tr("Завершить подход"),
            Stage.REST: tr("Пропустить отдых"),
        }
        self.main_button.setVisible(r.stage in actions and not (self.free and r.stage is Stage.ACTIVE))
        self.main_button.setText(actions.get(r.stage, ""))
        self.pause_button.setText(tr("Продолжить") if r.paused else tr("Пауза"))
        self.pause_button.setEnabled(r.stage in (Stage.ACTIVE, Stage.REST, Stage.COUNTDOWN))
        self.counter.setVisible(r.stage in (Stage.ACTIVE, Stage.REST))
        for w in (self.phase, self.bar):
            w.setVisible(r.stage is Stage.ACTIVE)
        if r.stage is Stage.PREPARE:
            self.view.set_text(message=tr("Займите место и нажмите «Я готов»."), big="")
        elif r.stage is Stage.CHECK:
            self.view.set_text(message=tr("Встаньте в кадр целиком. Подход начнётся сам."), big="")
        elif r.stage is Stage.ACTIVE:
            self.view.set_text(message=tr("Пауза") if r.paused else "", big="")
        if r.stage is Stage.ACTIVE:
            set_role(self.counter, "counter")
        elif r.stage is Stage.REST:
            set_role(self.counter, "countdown")

    def _main_action(self) -> None:
        r = self.runner
        if r is None:
            return
        now = time.perf_counter()
        if r.stage is Stage.PREPARE:
            r.begin_check()
        elif r.stage is Stage.CHECK:
            r.skip_check(now)
        elif r.stage is Stage.ACTIVE:
            self._complete_set()
        elif r.stage is Stage.REST:
            r.skip_rest()
            self._next_exercise()
        self._refresh_stage()

    def _toggle_pause(self) -> None:
        r = self.runner
        if r is None:
            return
        now = time.perf_counter()
        if r.paused:
            r.resume(now)
        else:
            r.pause(now)
        if self.worker is not None:
            self.worker.pause_session(r.paused)
        self._refresh_stage()

    def _tick(self) -> None:
        r = self.runner
        if r is None:
            return
        now = time.perf_counter()
        before = r.stage
        r.tick(now)
        if r.stage is not before:
            if r.stage is Stage.ACTIVE:
                self._begin_set()
            elif before is Stage.REST:
                self._next_exercise()
            self._refresh_stage()
        left = r.remaining(now)
        if r.stage is Stage.COUNTDOWN and left is not None:
            self.view.set_text(big=str(max(1, int(left + 0.999))), message="")
        elif r.stage is Stage.REST and left is not None:
            self.counter.setText(duration_text(left + 0.5))
            self.view.set_text(message=f"{tr('Отдых')}: {duration_text(left + 0.5)}")

    def _begin_set(self) -> None:
        ex = self._definition()
        if self.worker is None or ex is None:
            return
        self.feedback.reset()
        self.counter.setText("0")
        self.extra.setText("")
        self.session = self.worker.start_session(ex, self.services.exercise_config(ex))

    def _next_exercise(self) -> None:
        """После отдыха: проверка положения для следующего подхода. Демонстрация меняет фигуру."""
        ex = self._definition()
        if self.worker is None or ex is None:
            return
        if self.demo:
            self._close_worker()
            self._open_worker()
        else:
            self.worker.watch(ex)

    def _on_update(self) -> None:
        if self.worker is None:
            return
        u = self.worker.take()
        if u is None:
            return
        self.view.show_skeleton = self.view.show_points = self.services.settings.current.show_skeleton
        self.view.min_confidence = self.services.settings.current.min_landmark_confidence
        self.view.set_frame(u.image, u.pose)
        if self.demo:
            self.view.set_text(badge=tr("Синтетические данные"))
        elif self.worker.recording is not None:
            self.view.set_text(badge=tr("Идёт запись видео"))
        if self.auto:
            self.view.set_text(message="")
            self._update_auto(u)
            return
        r = self.runner
        if r is None:
            return
        ok = u.quality.status is ObservationStatus.OK
        detail = f" {u.quality.detail}" if u.quality.detail else ""
        self.quality.set("ok" if ok else "warning", tr(u.quality.status.label) + detail)
        self._show_rates(u)
        if r.stage is Stage.PREPARE and self.free:
            # Кадр уже идёт: подходить к клавиатуре незачем, проверка положения начинается сама.
            r.begin_check()
            self._refresh_stage()
        if r.stage is Stage.CHECK:
            r.observe(time.perf_counter(), u.quality.usable)
            if r.stage is not Stage.CHECK:
                self._refresh_stage()
            return
        if r.stage is Stage.ACTIVE and u.frame is not None and not r.paused:
            self._show_progress(u)
            if self.runner is r and self._left_frame(u):
                self.toast("info", tr("Вы вышли из кадра, подход завершён."))
                self.finish()

    def _left_frame(self, u: LiveUpdate) -> bool:
        """Свободный подход завершается сам, когда после движения человек ушёл из кадра."""
        f, now = u.frame, time.perf_counter()
        moved = f is not None and (f.completed > 0 or f.hold_seconds > 0)
        if not self.free or self.demo or not moved or u.quality.status is not ObservationStatus.NO_PERSON:
            self._gone_since = None
            return False
        if self._gone_since is None:
            self._gone_since = now
        return now - self._gone_since >= AUTO_FINISH_S

    def _show_rates(self, u: LiveUpdate) -> None:
        def num(v: float | None, unit: str) -> str:
            return "—" if v is None else f"{v:.0f} {unit}"

        self.tech.setText(
            f"{tr('Камера')}: {num(u.capture_fps, tr('кадр/с'))} · {tr('анализ')}: {num(u.process_fps, tr('кадр/с'))} · "
            f"{tr('задержка')}: {num(u.latency_ms, tr('мс'))}"
        )

    def _show_progress(self, u: LiveUpdate) -> None:
        f, r = u.frame, self.runner
        assert f is not None and r is not None
        ex = get_exercise(r.position.item.exercise_id)
        hold = ex.kind is ExerciseKind.HOLD
        self.counter.setText(duration_text(f.hold_seconds) if hold else str(f.completed))
        active = [p for p in f.phases.values() if p in (PhaseName.OUTBOUND, PhaseName.PEAK, PhaseName.INBOUND)]
        phase = active[0] if active else next(iter(f.phases.values()))
        self.phase.setText(tr(phase_label(phase, ex.id)))
        self.bar.setValue(round((f.progress or 0) * 100))
        self.bar.setVisible(not hold)
        if f.incomplete:
            self.extra.setText(f"{tr('Не завершено')}: {f.incomplete}")
        for m in u.messages:
            self.feedback.push(m)
            if self.services.settings.current.voice_enabled:
                self.voice.say(tr(m.title))
        if (
            self.services.settings.current.voice_enabled
            and not u.messages
            and any(x.status is RepStatus.COMPLETE for x in u.new_reps)
            and not hold
        ):
            self.voice.say(str(f.completed))
        if not self.free and r.target_reached(f.completed, f.hold_seconds):
            self._complete_set()

    # --- Завершение ---
    def _collect(self) -> None:
        """Сохраняет подход, если в нём было наблюдение."""
        if self.worker is None or self.runner is None:
            return
        session = self.worker.end_session()
        self.session = None
        if session is None or session.duration < MIN_SAVE_S:
            return
        r = self.runner
        record = session.to_record(
            origin=DataOrigin.SYNTHETIC if self.demo else DataOrigin.CAMERA,
            detector=self.worker.detector_name,
            model_id=self.worker.model_id,
            source_label=tr("Демонстрация")
            if self.demo
            else camera_name(self.services.settings.current.camera_index),
            profile_id=self.services.settings.current.active_profile_id,
            video_path=str(self.worker.recording) if self.worker.recording else None,
        )
        if not self.free:
            self._save_workout()
            record.workout_session_id = r.record.id
            record.set_index = r.position.set_index
        try:
            self.services.save_result(record, session.poses or None)
            self.results.append(record)
        except AICoachError as exc:
            self.show_error(exc)

    def _save_workout(self) -> None:
        assert self.runner is not None
        self.services.repo.save_workout_session(self.runner.record)
        self._saved_workout = True

    def _complete_set(self) -> None:
        r = self.runner
        assert r is not None
        self._collect()
        r.complete_set(time.perf_counter())
        if r.done:
            self._finished()
        else:
            if r.stage is Stage.PREPARE:
                self._next_exercise()
            self._refresh_stage()

    def finish(self) -> None:
        """Досрочное завершение. Выполненная часть подхода сохраняется."""
        r = self.runner
        if r is None:
            self.cancel()
            return
        if r.stage is Stage.ACTIVE:
            self._collect()
            if self.free:
                r.complete_set(time.perf_counter())
        if not r.done:
            r.abort()
        self._finished()

    def _finished(self) -> None:
        r = self.runner
        assert r is not None
        if self._saved_workout:
            self.services.repo.save_workout_session(r.record)
        self._close_worker()
        self._show_result()

    def cancel(self) -> None:
        self._close_worker()
        self.runner, self.auto = None, False
        self._show_setup()

    def _show_result(self) -> None:
        clear(self.panel)
        clear(self.result)
        r = self.runner
        assert r is not None
        self.view.set_text(message="", big="", badge="")
        self.view.set_frame(None)
        if not self.results:
            self.result.addWidget(
                StateView("info", tr("Сохранять нечего"), tr("Подход не начался или длился меньше секунды."))
            )
        elif self.free:
            self._show_set(self.results[-1])
        else:
            self._show_plan_result(r)
        self.result.addStretch(1)
        self.main.setCurrentWidget(self.result_area)
        if self.demo and self.results:
            self.panel.addWidget(
                Notice("info", tr("Это демонстрация. В общую статистику синтетические данные не входят."))
            )
        repeat = tr("Повторить подход") if self.free else tr("Повторить программу")
        self.panel.addWidget(button(repeat, self._repeat, role="primary", ico="refresh"))
        if self.free and self.results:
            sid = self.results[-1].id
            self.panel.addWidget(button(tr("Открыть отчёт"), lambda: self.go("report", session_id=sid), ico="chart"))
            self.panel.addWidget(
                button(tr("Спросить помощника"), lambda: self.go("coach", session_id=sid), ico="chat")
            )
        self.panel.addWidget(button(tr("Новая тренировка"), self._again))
        self.panel.addStretch(1)
        self.runner = None

    def _show_set(self, rec: ExerciseSession) -> None:
        """Итог подхода: показатели и то, на что стоит обратить внимание."""
        ex = get_exercise(rec.exercise_id)
        self.result.addWidget(label(f"{tr('Подход завершён')}: {tr(ex.name)}", "h2", wrap_text=True))
        self.result.addWidget(Grid(session_metrics(rec), min_width=150, max_columns=3))
        share = rec.usable_share
        if share is not None and share < LOW_USABLE:
            self.result.addWidget(
                Notice(
                    "warning",
                    f"{tr('Вас было хорошо видно только в части кадров')}: {share:.0%}.",
                    detail=tr("Счёт мог пропустить движения. Проверьте свет, расстояние и ракурс камеры."),
                )
            )
        counts = Counter(e.code for e in rec.events if e.category == "deviation").most_common(3)
        card = Card(title=tr("На что обратить внимание"))
        for code, n in counts:
            card.add(label(f"{tr(event_title(code))}: {n}", wrap_text=True))
            if code in TEMPLATES:
                card.add(label(tr(TEMPLATES[code].text), "muted", wrap_text=True))
        if not counts:
            card.add(
                label(tr("По проверяемым признакам отклонений не замечено."), "muted", wrap_text=True)
                if rec.reps
                else label(tr("Повторений не найдено."), "muted")
            )
        self.result.addWidget(card)

    def _show_plan_result(self, r: WorkoutRunner) -> None:
        self.result.addWidget(label(tr(r.stage.label), "h2"))
        self.result.addWidget(
            label(f"{tr('Подходов выполнено')}: {r.record.completed_sets}/{r.record.planned_sets}", "muted")
        )
        card = Card()
        for rec in self.results:
            open_report = button(
                tr("Открыть отчёт"), lambda sid=rec.id: self.go("report", session_id=sid), role="link"
            )
            name = label(tr(get_exercise(rec.exercise_id).name))
            card.add(hbox(name, None, label(_result_text(rec), "h3"), open_report, spacing=16))
        self.result.addWidget(card)

    def _repeat(self) -> None:
        """Тот же подход или программа с тем же источником, без повторной настройки."""
        demo, plan = self.demo, self.plan
        last = self.results[-1].exercise_id if self.results else None
        self.plan = plan
        self._show_setup(last)
        if demo:
            select(self.source_box, DEMO)
        self.start()

    def _again(self) -> None:
        self.plan = None
        self._show_setup(self.results[-1].exercise_id if self.results else None)

    # --- Ошибки и остановка ---
    def _on_failed(self, error: AICoachError) -> None:
        self._collect()
        was_running = self.runner is not None or self.auto
        self._close_worker()
        if was_running:
            self._show_problem(error)

    def _on_ended(self) -> None:
        """Источник закончился сам (например, демонстрация)."""
        if self.worker is not None and self.sender() is self.worker and self.runner is not None:
            self.finish()

    def _show_problem(self, error: AICoachError) -> None:
        clear(self.panel)
        self.view.set_text(message=tr(error.user_message), big="")
        self.panel.addWidget(
            Notice("error", tr(error.user_message), detail=f"{tr(error.action)} {tr('Код')}: {error.code}")
        )
        if self.results:
            self.panel.addWidget(Notice("info", tr("Выполненная часть подхода сохранена в истории.")))
        if error.code.startswith("AIC-MDL"):
            self.panel.addWidget(
                button(tr("Открыть модели"), lambda: self.go("settings", section="models"), role="primary")
            )
        else:
            self.panel.addWidget(button(tr("Переподключить"), self._reconnect, role="primary", ico="refresh"))
        self.panel.addWidget(button(tr("Показать демонстрацию"), self.show_demo, ico="play"))
        self.panel.addWidget(button(tr("Назад"), self.cancel))
        self.panel.addStretch(1)

    def _reconnect(self) -> None:
        """Камера открывается заново. Подход начинается с подготовки: прерванное движение не досчитывается."""
        if self.runner is not None and self.runner.stage is not Stage.PREPARE:
            self.runner.go_to(self.runner.position)
        self._open_worker()

    def show_demo(self) -> None:
        chosen = None if self.exercise_box is None else self.exercise_box.currentData()
        self._close_worker()
        self.runner, self.auto = None, False
        self._show_setup(None if chosen == AUTO else chosen)
        select(self.source_box, DEMO)
        self.start()

    def _close_worker(self) -> None:
        self.clock.stop()
        worker, self.worker = self.worker, None
        if worker is None:
            return
        worker.updated.disconnect(self._on_update)
        worker.stop()
        if not worker.wait(8000):
            self.toast("warning", tr("Камера отвечает медленно, закрытие продолжится в фоне."))
        worker.finished.connect(worker.deleteLater)

    def leave(self) -> bool:
        if self.worker is None or self.runner is None:
            self._close_worker()
            return True
        if self.runner.stage is Stage.ACTIVE and not ConfirmationDialog.ask(
            self,
            tr("Завершить тренировку?"),
            tr("Выполненная часть подхода сохранится в истории."),
            tr("Завершить"),
            danger=False,
        ):
            return False
        self.finish()
        return True

    def shutdown(self) -> None:
        if self.worker is not None and self.runner is not None:
            self.finish()
        self._close_worker()
        self.voice.stop()
        super().shutdown()


def _single_plan(exercise_id: str) -> WorkoutPlan:
    hold = get_exercise(exercise_id).kind is ExerciseKind.HOLD
    item = WorkoutExercise(
        exercise_id=exercise_id,
        sets=1,
        reps=None if hold else 200,
        hold_seconds=1800 if hold else None,
        rest_seconds=0,
    )
    return WorkoutPlan(title=get_exercise(exercise_id).name, exercises=[item])


def _target_text(item: WorkoutExercise) -> str:
    if item.hold_seconds is not None:
        return f"{item.hold_seconds} {tr('с')}"
    return f"{item.reps} {tr('повт.')}"


def _result_text(rec: ExerciseSession) -> str:
    ex = get_exercise(rec.exercise_id)
    if ex.kind is ExerciseKind.HOLD:
        return duration_text(sum(x.duration for x in rec.reps))
    return f"{rec.completed_reps} {tr('повт.')}"
