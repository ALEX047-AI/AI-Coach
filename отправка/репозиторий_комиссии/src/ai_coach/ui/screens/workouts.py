"""Workout Studio: список программ, редактор, запуск."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QLineEdit, QPlainTextEdit, QSpinBox

from ai_coach.domain.enums import ExerciseKind
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import PlanOrigin, WorkoutExercise, WorkoutPlan, new_id
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.ui.components.basic import (
    Card,
    ConfirmationDialog,
    Grid,
    Notice,
    button,
    clear,
    combo,
    hbox,
    icon_button,
    label,
    no_wheel,
    vbox,
)
from ai_coach.ui.i18n import date_text, plural, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px
from ai_coach.workouts.plans import BUILTIN_PLANS, total_sets, validate_plan

ORIGIN = {PlanOrigin.BUILTIN: "Встроенная", PlanOrigin.USER: "Ваша", PlanOrigin.AI: "Черновик помощника"}


def item_text(item: WorkoutExercise) -> str:
    target = f"{item.hold_seconds} {tr('с')}" if item.hold_seconds is not None else str(item.reps)
    return f"{tr(get_exercise(item.exercise_id).name)}: {item.sets} × {target}"


class WorkoutsScreen(Screen):
    title = "Программы тренировок"
    subtitle = "Готовые примеры и ваши программы: упражнения, подходы и отдых."

    def build(self) -> None:
        self.header.addWidget(
            button(tr("Создать программу"), lambda: self.go("plan_editor"), role="primary", ico="add"),
            0,
            Qt.AlignmentFlag.AlignTop,
        )

    def enter(self, **_: Any) -> None:
        self.reset()
        mine = self.services.repo.plans()
        self.add(label(tr("Мои программы"), "h2"))
        if mine:
            self.add(Grid([self._card(p) for p in mine], min_width=320, max_columns=3))
        else:
            self.add(
                label(
                    tr("Своих программ пока нет. Создайте новую или скопируйте встроенную."), "muted", wrap_text=True
                )
            )
        self.add(label(tr("Встроенные примеры"), "h2"))
        self.add(Grid([self._card(p) for p in BUILTIN_PLANS], min_width=320, max_columns=3))
        done = [w for w in self.services.repo.workout_sessions() if w.ended_at][:5]
        if done:
            card = Card(title=tr("Недавно выполненные"))
            for w in done:
                state = tr("завершена") if w.completed else tr("остановлена")
                card.add(
                    label(
                        f"{date_text(w.started_at)} · {w.plan_title}: {w.completed_sets}/{w.planned_sets}, {state}",
                        "muted",
                    )
                )
            self.add(card)
        self.add(None)

    def _card(self, p: WorkoutPlan) -> Card:
        builtin = p.origin is PlanOrigin.BUILTIN
        card = Card(label(tr(p.title) if builtin else p.title, "h3", wrap_text=True))
        sets = plural(total_sets(p), "подход", "подхода", "подходов")
        card.add(label(f"{tr(ORIGIN[p.origin])} · {sets}", "small"))
        if p.description:
            card.add(label(tr(p.description) if builtin else p.description, "muted", wrap_text=True))
        for item in p.exercises[:6]:
            card.add(label(item_text(item)))
        if len(p.exercises) > 6:
            card.add(label(f"{tr('и ещё')} {len(p.exercises) - 6}", "muted"))
        card.add(None)
        row = hbox(button(tr("Запустить"), lambda: self.go("live", plan=p), role="primary", ico="play"))
        if builtin:
            row.addWidget(button(tr("Копировать"), lambda: self.go("plan_editor", plan=_copy(p)), ico="copy"))
        else:
            row.addWidget(button(tr("Изменить"), lambda: self.go("plan_editor", plan=p), ico="edit"))
            row.addWidget(icon_button("trash", tr("Удалить программу"), lambda: self._delete(p)))
        row.addStretch(1)
        card.add(row)
        return card

    def _delete(self, p: WorkoutPlan) -> None:
        if ConfirmationDialog.ask(
            self,
            tr("Удалить программу?"),
            f"«{p.title}». {tr('Выполненные тренировки останутся в истории.')}",
            tr("Удалить"),
        ):
            self.services.repo.delete_plan(p.id)
            self.enter()
            self.toast("ok", tr("Программа удалена."))


def _copy(p: WorkoutPlan) -> WorkoutPlan:
    return WorkoutPlan(
        title=f"{tr(p.title)} ({tr('копия')})"[:80],
        description=tr(p.description),
        exercises=[e.model_copy() for e in p.exercises],
    )


class _Row(QFrame):
    """Строка редактора: упражнение, подходы, цель, отдых."""

    def __init__(self, item: WorkoutExercise) -> None:
        super().__init__()
        self.setObjectName("strip")
        self.exercise: QComboBox = combo(
            [(tr(e.name), e.id) for e in EXERCISES.values()], item.exercise_id, name=tr("Упражнение")
        )
        self.sets = self._spin(1, 20, item.sets, tr("Подходы"))
        self.target = self._spin(1, 1800, item.hold_seconds or item.reps or 10, tr("Цель"))
        self.rest = self._spin(0, 900, item.rest_seconds, tr("Отдых"), f" {tr('с')}")
        self.exercise.currentIndexChanged.connect(lambda _i: self._kind())
        self.tools = hbox(spacing=0)
        row = hbox(
            vbox(label(tr("Упражнение"), "small"), self.exercise, spacing=2),
            vbox(label(tr("Подходы"), "small"), self.sets, spacing=2),
            vbox(label(tr("Цель"), "small"), self.target, spacing=2),
            vbox(label(tr("Отдых"), "small"), self.rest, spacing=2),
            None,
            self.tools,
            spacing=8,
            margins=(10, 8, 6, 8),
        )
        self.exercise.setMinimumWidth(px(160))
        self.setLayout(row)
        self._kind()

    @staticmethod
    def _spin(lo: int, hi: int, value: int, name: str, suffix: str = "") -> QSpinBox:
        s = no_wheel(QSpinBox())
        s.setRange(lo, hi)
        s.setValue(value)
        s.setSuffix(suffix)
        s.setAccessibleName(name)
        s.setMinimumWidth(px(84))
        return s

    @property
    def hold(self) -> bool:
        return get_exercise(self.exercise.currentData()).kind is ExerciseKind.HOLD

    def _kind(self) -> None:
        self.target.setRange(5 if self.hold else 1, 1800 if self.hold else 200)
        self.target.setSuffix(f" {tr('с')}" if self.hold else f" {tr('повт.')}")

    def value(self) -> WorkoutExercise:
        return WorkoutExercise(
            exercise_id=self.exercise.currentData(),
            sets=self.sets.value(),
            reps=None if self.hold else self.target.value(),
            hold_seconds=self.target.value() if self.hold else None,
            rest_seconds=self.rest.value(),
        )


class PlanEditorScreen(Screen):
    title = "Программа"

    def enter(self, plan: WorkoutPlan | None = None, **_: Any) -> None:
        self.reset()
        self.plan = plan
        saved = plan is not None and any(p.id == plan.id for p in self.services.repo.plans())
        self.title_label.setText(tr("Изменение программы") if saved else tr("Новая программа"))
        if plan is not None and plan.origin is PlanOrigin.AI:
            self.add(
                Notice(
                    "info",
                    tr("Черновик предложен помощником. Проверьте его: сохраняется только то, что вы подтвердите."),
                )
            )
        self.name = QLineEdit(plan.title if plan else "")
        self.name.setMaxLength(80)
        self.name.setPlaceholderText(tr("Название программы"))
        self.name.setAccessibleName(tr("Название программы"))
        self.about = QPlainTextEdit(plan.description if plan else "")
        self.about.setPlaceholderText(tr("Описание, необязательно"))
        self.about.setAccessibleName(tr("Описание"))
        self.about.setFixedHeight(px(70))
        self.add(self.name, self.about)
        self.rows: list[_Row] = []
        self.list = vbox(spacing=8)
        self.add(label(tr("Упражнения"), "h2"), self.list)
        for item in plan.exercises if plan else [WorkoutExercise(exercise_id="squat")]:
            self._append(item)
        self.message = vbox(spacing=0)
        self.add(
            hbox(button(tr("Добавить упражнение"), self.add_row, ico="add"), None),
            self.message,
            hbox(
                button(tr("Сохранить"), self.save, role="primary", ico="check"),
                button(tr("Отменить"), lambda: self.go("workouts")),
                None,
            ),
            None,
        )
        self._original = self._state()

    def _state(self) -> object:
        return self.name.text(), self.about.toPlainText(), [r.value() for r in self.rows]

    def _append(self, item: WorkoutExercise) -> None:
        row = _Row(item)
        row.tools.addWidget(icon_button("up", tr("Выше"), lambda: self.move_row(row, -1)))
        row.tools.addWidget(icon_button("down", tr("Ниже"), lambda: self.move_row(row, 1)))
        row.tools.addWidget(icon_button("trash", tr("Убрать упражнение"), lambda: self.remove_row(row)))
        self.rows.append(row)
        self.list.addWidget(row)

    def add_row(self) -> None:
        if len(self.rows) < 30:
            self._append(WorkoutExercise(exercise_id="squat"))

    def move_row(self, row: _Row, step: int) -> None:
        i = self.rows.index(row)
        j = i + step
        if 0 <= j < len(self.rows):
            self.rows.insert(j, self.rows.pop(i))
            self.list.removeWidget(row)
            self.list.insertWidget(j, row)

    def remove_row(self, row: _Row) -> None:
        self.rows.remove(row)
        self.list.removeWidget(row)
        row.hide()
        row.deleteLater()

    def _problem(self, text: str) -> None:
        clear(self.message)
        self.message.addWidget(Notice("error", text))

    def save(self) -> None:
        if not self.name.text().strip():
            self._problem(tr("Введите название программы."))
            self.name.setFocus()
            return
        if not self.rows:
            self._problem(tr("Добавьте хотя бы одно упражнение."))
            return
        old = self.plan
        try:
            plan = WorkoutPlan(
                id=old.id if old else new_id(),
                title=self.name.text().strip(),
                description=self.about.toPlainText().strip()[:600],
                origin=PlanOrigin.USER,
                exercises=[r.value() for r in self.rows],
            )
            self.services.repo.save_plan(validate_plan(plan))
        except (AICoachError, ValueError) as exc:
            self._problem(
                tr(exc.user_message) if isinstance(exc, AICoachError) else tr("Проверьте значения в списке.")
            )
            return
        self._original = self._state()
        self.go("workouts")
        self.toast("ok", tr("Программа сохранена."))

    def leave(self) -> bool:
        if self._state() == self._original:
            return True
        return ConfirmationDialog.ask(
            self, tr("Выйти без сохранения?"), tr("Изменения программы будут потеряны."), tr("Выйти")
        )
