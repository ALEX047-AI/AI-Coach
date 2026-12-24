"""Встроенные демонстрационные программы и проверка планов."""

from __future__ import annotations

from ai_coach.domain.enums import ExerciseKind
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.models import PlanOrigin, WorkoutExercise, WorkoutPlan
from ai_coach.exercises.library import get_exercise

_NOTE = "Общий пример, а не персональная или медицинская рекомендация."


def _x(ex: str, sets: int, reps: int | None = None, hold: int | None = None, rest: int = 45) -> WorkoutExercise:
    return WorkoutExercise(exercise_id=ex, sets=sets, reps=reps, hold_seconds=hold, rest_seconds=rest)


BUILTIN_PLANS: tuple[WorkoutPlan, ...] = (
    WorkoutPlan(
        id="builtin-intro",
        title="Знакомство с AI-Coach",
        description=f"Короткая программа, чтобы проверить камеру и посмотреть на работу анализа. {_NOTE}",
        origin=PlanOrigin.BUILTIN,
        exercises=[
            _x("squat", 1, 5, rest=20),
            _x("lateral_raise", 1, 5, rest=20),
            _x("biceps_curl", 1, 5, rest=0),
        ],
    ),
    WorkoutPlan(
        id="builtin-full-body",
        title="Всё тело без оборудования",
        description=f"Чередование упражнений на ноги, руки и корпус. {_NOTE}",
        origin=PlanOrigin.BUILTIN,
        exercises=[
            _x("squat", 3, 10),
            _x("push_up", 3, 8, rest=60),
            _x("lunge", 2, 10),
            _x("plank", 2, hold=30),
            _x("glute_bridge", 2, 12, rest=30),
        ],
    ),
    WorkoutPlan(
        id="builtin-cardio",
        title="Короткое кардио",
        description=f"Быстрые упражнения с небольшими паузами. {_NOTE}",
        origin=PlanOrigin.BUILTIN,
        exercises=[
            _x("jumping_jack", 3, 20, rest=30),
            _x("knee_raise", 3, 20, rest=30),
            _x("squat", 2, 12, rest=30),
        ],
    ),
    WorkoutPlan(
        id="builtin-mobility",
        title="Подвижность в перерыве",
        description=f"Спокойные движения для перерыва в сидячей работе. {_NOTE}",
        origin=PlanOrigin.BUILTIN,
        exercises=[
            _x("overhead_raise", 2, 10, rest=20),
            _x("torso_bend", 2, 8, rest=20),
            _x("calf_raise", 2, 12, rest=20),
        ],
    ),
)


def validate_plan(plan: WorkoutPlan) -> WorkoutPlan:
    """Проверка, которую не покрывает схема: упражнения существуют, цель подходит их виду."""
    for i, item in enumerate(plan.exercises, 1):
        ex = get_exercise(item.exercise_id)
        hold = ex.kind is ExerciseKind.HOLD
        if hold != (item.hold_seconds is not None):
            expected = "время удержания" if hold else "число повторений"
            raise ConfigurationError(
                f"упражнение {i} ({ex.id}): неверный тип цели",
                user_message=f"Для упражнения «{ex.name}» укажите {expected}.",
            )
    return plan


def total_sets(plan: WorkoutPlan) -> int:
    return sum(e.sets for e in plan.exercises)
