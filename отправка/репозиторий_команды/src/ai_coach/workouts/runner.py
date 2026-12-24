"""Выполнение программы тренировки.

Автомат без Qt и без потоков: время передаётся снаружи, поэтому сценарии проверяются без ожидания.

    PREPARE → CHECK → COUNTDOWN → ACTIVE → REST → PREPARE … → FINISHED
    Из любого состояния: pause/resume и abort → ABORTED (частичный результат сохраняется)
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from ai_coach.domain.errors import AnalysisError
from ai_coach.domain.models import WorkoutExercise, WorkoutPlan, WorkoutSession, utc_now
from ai_coach.workouts.plans import total_sets, validate_plan


class Stage(StrEnum):
    PREPARE = "prepare"
    CHECK = "check"
    COUNTDOWN = "countdown"
    ACTIVE = "active"
    REST = "rest"
    FINISHED = "finished"
    ABORTED = "aborted"

    @property
    def label(self) -> str:
        return {
            "prepare": "Подготовка",
            "check": "Проверка камеры",
            "countdown": "Обратный отсчёт",
            "active": "Выполнение",
            "rest": "Отдых",
            "finished": "Тренировка завершена",
            "aborted": "Тренировка остановлена",
        }[self.value]


@dataclass(frozen=True, slots=True)
class SetPosition:
    exercise_index: int
    set_index: int
    item: WorkoutExercise


class WorkoutRunner:
    CHECK_OK_S = 1.0
    """Сколько секунд подряд наблюдение должно быть пригодным, чтобы начать отсчёт."""

    def __init__(self, plan: WorkoutPlan, *, countdown_s: int = 3, profile_id: str | None = None) -> None:
        self.plan = validate_plan(plan)
        self.countdown_s = countdown_s
        self._positions = [
            SetPosition(i, s, item) for i, item in enumerate(plan.exercises) for s in range(1, item.sets + 1)
        ]
        self._at = 0
        self.stage = Stage.PREPARE
        self.paused = False
        self._until: float | None = None
        self._remaining: float | None = None
        self._ok_since: float | None = None
        self.record = WorkoutSession(
            plan_id=plan.id, plan_title=plan.title, profile_id=profile_id, planned_sets=total_sets(plan)
        )

    @property
    def position(self) -> SetPosition:
        return self._positions[min(self._at, len(self._positions) - 1)]

    def go_to(self, position: SetPosition) -> None:
        """Возврат к подходу после сбоя источника. Подход начинается с подготовки."""
        self._at = self._positions.index(position)
        self.stage, self.paused, self._until, self._ok_since = Stage.PREPARE, False, None, None

    @property
    def next_position(self) -> SetPosition | None:
        return self._positions[self._at + 1] if self._at + 1 < len(self._positions) else None

    @property
    def done(self) -> bool:
        return self.stage in (Stage.FINISHED, Stage.ABORTED)

    def _expect(self, *stages: Stage) -> None:
        if self.stage not in stages:
            raise AnalysisError(f"недопустимый переход из {self.stage}")

    def begin_check(self) -> None:
        """Пользователь готов: проверяется, что его видно."""
        self._expect(Stage.PREPARE)
        self.stage, self._ok_since = Stage.CHECK, None

    def skip_check(self, now: float) -> None:
        self._expect(Stage.PREPARE, Stage.CHECK)
        self._start_countdown(now)

    def observe(self, now: float, usable: bool) -> None:
        """Состояние наблюдения на этапе проверки камеры."""
        if self.stage is not Stage.CHECK or self.paused:
            return
        if not usable:
            self._ok_since = None
        elif self._ok_since is None:
            self._ok_since = now
        elif now - self._ok_since >= self.CHECK_OK_S:
            self._start_countdown(now)

    def _start_countdown(self, now: float) -> None:
        self.stage, self._until = Stage.COUNTDOWN, now + self.countdown_s

    def remaining(self, now: float) -> float | None:
        """Секунды до конца отсчёта или отдыха."""
        if self.paused:
            return self._remaining
        return None if self._until is None else max(0.0, self._until - now)

    def tick(self, now: float) -> bool:
        """Продвигает таймеры. True, если этап сменился."""
        if self.paused or self._until is None or now < self._until:
            return False
        self._until = None
        if self.stage is Stage.COUNTDOWN:
            self.stage = Stage.ACTIVE
            return True
        if self.stage is Stage.REST:
            self._advance()
            return True
        return False

    def target_reached(self, reps: int, hold_s: float) -> bool:
        item = self.position.item
        if item.hold_seconds is not None:
            return hold_s >= item.hold_seconds
        return item.reps is not None and reps >= item.reps

    def complete_set(self, now: float) -> None:
        """Подход завершён: отдых, следующий подход или конец тренировки."""
        self._expect(Stage.ACTIVE)
        self.paused = False
        self.record.completed_sets += 1
        if self.next_position is None:
            self._finish(Stage.FINISHED)
        elif self.position.item.rest_seconds > 0:
            self.stage, self._until = Stage.REST, now + self.position.item.rest_seconds
        else:
            self._advance()

    def skip_rest(self) -> None:
        self._expect(Stage.REST)
        self.paused, self._until = False, None
        self._advance()

    def _advance(self) -> None:
        self._at += 1
        self.stage = Stage.PREPARE

    def pause(self, now: float) -> None:
        if self.paused or self.done:
            return
        self._remaining = None if self._until is None else max(0.0, self._until - now)
        self.paused = True

    def resume(self, now: float) -> None:
        if not self.paused:
            return
        self.paused, self._ok_since = False, None
        if self._remaining is not None:
            self._until = now + self._remaining
        self._remaining = None

    def abort(self) -> None:
        if not self.done:
            self._finish(Stage.ABORTED)

    def _finish(self, stage: Stage) -> None:
        self.stage, self._until, self.paused = stage, None, False
        self.record.ended_at = utc_now()
        self.record.completed = stage is Stage.FINISHED
