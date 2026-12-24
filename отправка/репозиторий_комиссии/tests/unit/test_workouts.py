"""Программы и конечный автомат тренировки. Время передаётся явно."""

import pytest

from ai_coach.domain.errors import AICoachError, AnalysisError
from ai_coach.domain.models import WorkoutExercise, WorkoutPlan
from ai_coach.workouts.plans import BUILTIN_PLANS, total_sets, validate_plan
from ai_coach.workouts.runner import Stage, WorkoutRunner


def plan(*items):
    return WorkoutPlan(title="Тест", exercises=list(items))


SQUAT2 = WorkoutExercise(exercise_id="squat", sets=2, reps=5, rest_seconds=10)
PLANK = WorkoutExercise(exercise_id="plank", sets=1, reps=None, hold_seconds=20, rest_seconds=0)


def to_active(r, now):
    r.begin_check()
    r.observe(now, True)
    r.observe(now + 1.1, True)
    assert r.stage is Stage.COUNTDOWN
    assert r.tick(now + 1.1 + r.countdown_s)
    assert r.stage is Stage.ACTIVE
    return now + 1.1 + r.countdown_s


def test_builtin_plans_are_valid():
    assert len(BUILTIN_PLANS) >= 3
    for p in BUILTIN_PLANS:
        validate_plan(p)
        assert total_sets(p) > 0


def test_plan_with_wrong_target_or_exercise():
    with pytest.raises(AICoachError):
        validate_plan(plan(WorkoutExercise(exercise_id="plank", reps=10)))
    with pytest.raises(AICoachError):
        validate_plan(plan(WorkoutExercise(exercise_id="unknown", reps=10)))


def test_whole_workout():
    r = WorkoutRunner(plan(SQUAT2, PLANK), countdown_s=3)
    t = to_active(r, 0.0)
    assert not r.target_reached(4, 0) and r.target_reached(5, 0)
    r.complete_set(t)
    assert r.stage is Stage.REST and r.remaining(t + 4) == pytest.approx(6)
    assert not r.tick(t + 9)
    assert r.tick(t + 10)
    assert r.stage is Stage.PREPARE and r.position.set_index == 2
    t = to_active(r, 100.0)
    r.complete_set(t)
    r.skip_rest()
    assert r.position.item.exercise_id == "plank"
    t = to_active(r, 200.0)
    assert not r.target_reached(99, 19.9) and r.target_reached(0, 20)
    r.complete_set(t)
    assert r.done and r.record.completed and r.record.completed_sets == r.record.planned_sets == 3


def test_check_needs_continuous_observation():
    r = WorkoutRunner(plan(SQUAT2))
    r.begin_check()
    r.observe(0, True)
    r.observe(0.9, False)
    r.observe(1.5, True)
    r.observe(2.0, True)
    assert r.stage is Stage.CHECK
    r.observe(2.6, True)
    assert r.stage is Stage.COUNTDOWN


def test_pause_freezes_countdown():
    r = WorkoutRunner(plan(SQUAT2), countdown_s=5)
    r.skip_check(0)
    r.pause(2)
    assert not r.tick(100) and r.remaining(100) == pytest.approx(3)
    r.resume(100)
    assert not r.tick(102.9)
    assert r.tick(103)


def test_abort_keeps_partial_result():
    r = WorkoutRunner(plan(SQUAT2), countdown_s=0)
    r.skip_check(0)
    r.tick(0)
    r.complete_set(1)
    r.abort()
    assert r.stage is Stage.ABORTED and not r.record.completed and r.record.completed_sets == 1
    r.abort()  # повтор безопасен


def test_forbidden_transition():
    r = WorkoutRunner(plan(SQUAT2))
    with pytest.raises(AnalysisError):
        r.complete_set(0)
    with pytest.raises(AnalysisError):
        r.skip_rest()


def test_every_stage_has_label():
    assert all(s.label for s in Stage)
