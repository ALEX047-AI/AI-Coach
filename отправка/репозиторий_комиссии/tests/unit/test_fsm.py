"""Конечные автоматы повторений и удержаний на прямых числовых сигналах."""

import pytest

from ai_coach.domain.enums import PhaseName, RepStatus
from ai_coach.domain.errors import ConfigurationError
from ai_coach.exercises.fsm import (
    CycleStateMachine,
    CycleThresholds,
    HoldStateMachine,
    HoldThresholds,
    Signal,
)

TH = CycleThresholds(rest=160, leave=150, count=110, peak_exit=117)
STEP = 1 / 30


def drive(fsm, points, *, t=0.0):
    """points: (значение | None, секунды). Между точками значение меняется линейно."""
    reps, prev = [], points[0][0]
    for value, seconds in points:
        n = max(1, round(seconds / STEP))
        for i in range(1, n + 1):
            t += STEP
            x = None if value is None or prev is None else prev + (value - prev) * i / n
            if value is not None and prev is None:
                x = value
            reps += fsm.update(t, None if x is None else Signal.single(x)).reps
        prev = value
    reps += fsm.finish(t).reps
    return reps


def statuses(reps):
    return [r.status for r in reps]


def test_full_cycle_is_counted_once():
    reps = drive(CycleStateMachine(TH), [(170, 0.5), (90, 1), (90, 0.4), (170, 1), (170, 0.5)])
    assert statuses(reps) == [RepStatus.COMPLETE]
    r = reps[0]
    assert r.peak_value == pytest.approx(90, abs=1)
    assert r.amplitude == pytest.approx(80, abs=2)
    assert r.outbound_s > 0.4 and r.inbound_s > 0.4
    assert r.started_at < r.peak_time < r.ended_at


def test_many_cycles():
    cycle = [(90, 0.8), (170, 0.8), (170, 0.3)]
    assert statuses(drive(CycleStateMachine(TH), [(170, 0.5), *cycle * 20])) == [RepStatus.COMPLETE] * 20


def test_movement_must_start_from_rest():
    """Человек уже внизу: первое распрямление повторением не считается."""
    assert drive(CycleStateMachine(TH), [(90, 1), (170, 1), (170, 0.5)]) == []


def test_jitter_around_threshold_does_not_multiply_reps():
    jitter = [(115, 0.1), (104, 0.1)] * 8
    reps = drive(CycleStateMachine(TH), [(170, 0.5), (100, 0.8), *jitter, (170, 0.8), (170, 0.4)])
    assert statuses(reps) == [RepStatus.COMPLETE]


def test_partial_movement_is_incomplete():
    reps = drive(CycleStateMachine(TH), [(170, 0.5), (125, 0.8), (170, 0.8), (170, 0.4)])
    assert statuses(reps) == [RepStatus.INCOMPLETE]


def test_small_sway_is_ignored():
    assert drive(CycleStateMachine(TH), [(170, 0.5), (146, 0.4), (170, 0.4), (170, 0.4)]) == []


def test_single_outlier_is_ignored():
    assert drive(CycleStateMachine(TH), [(170, 0.5), (60, STEP), (170, STEP), (170, 0.5)]) == []


def test_long_loss_interrupts_rep_and_short_does_not():
    long = drive(CycleStateMachine(TH), [(170, 0.5), (100, 0.7), (None, 1.2), (170, 0.8), (170, 0.4)])
    assert RepStatus.COMPLETE not in statuses(long)
    assert RepStatus.INTERRUPTED in statuses(long)
    short = drive(CycleStateMachine(TH), [(170, 0.5), (100, 0.7), (None, 0.2), (100, 0.2), (170, 0.8), (170, 0.4)])
    assert statuses(short) == [RepStatus.COMPLETE]


def test_time_going_backwards_does_not_break_machine():
    fsm = CycleStateMachine(TH)
    drive(fsm, [(170, 0.5), (90, 0.8)])
    fsm.reset()
    assert statuses(drive(fsm, [(170, 0.5), (90, 0.8), (170, 0.8), (170, 0.4)])) == [RepStatus.COMPLETE]


def test_growing_signal_works_too():
    th = CycleThresholds(rest=20, leave=30, count=70, peak_exit=63)
    reps = drive(CycleStateMachine(th), [(10, 0.5), (90, 0.8), (10, 0.8), (10, 0.4)])
    assert statuses(reps) == [RepStatus.COMPLETE]


@pytest.mark.parametrize(
    ("rest", "leave", "count", "peak_exit"),
    [(160, 170, 110, 117), (160, 150, 110, 105), (110, 110, 110, 110), (float("nan"), 150, 110, 117)],
)
def test_contradicting_thresholds_are_rejected(rest, leave, count, peak_exit):
    with pytest.raises(ConfigurationError):
        CycleThresholds(rest=rest, leave=leave, count=count, peak_exit=peak_exit)


def test_hold_counts_time_inside_range():
    fsm = HoldStateMachine(HoldThresholds(160, 200, min_hold_s=2))
    reps = drive(fsm, [(175, 0.1), (175, 5), (120, 0.2), (120, 1)])
    assert statuses(reps) == [RepStatus.COMPLETE]
    assert reps[0].peak_s == pytest.approx(5, abs=0.6)


def test_short_hold_is_incomplete_and_brief_exit_is_forgiven():
    th = HoldThresholds(160, 200, min_hold_s=3)
    assert statuses(drive(HoldStateMachine(th), [(175, 1.5), (120, 0.1), (120, 1)])) == [RepStatus.INCOMPLETE]
    long = drive(HoldStateMachine(th), [(175, 2), (150, 0.1), (175, 0.1), (175, 2)])
    assert statuses(long) == [RepStatus.COMPLETE]


def test_hold_range_must_be_valid():
    with pytest.raises(ConfigurationError):
        HoldThresholds(200, 160)


def test_progress_grows_towards_count():
    fsm = CycleStateMachine(TH)
    drive(fsm, [(170, 0.5)])
    values = [fsm.progress(Signal.single(v)) for v in (160, 135, 110)]
    assert values[0] == pytest.approx(0) and values[2] == pytest.approx(1)
    assert values[0] < values[1] < values[2]
    assert fsm.progress(None) is None
    assert PhaseName(fsm.update(10.0, Signal.single(170)).phase)
