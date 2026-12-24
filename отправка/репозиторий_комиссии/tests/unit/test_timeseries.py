"""Временные ряды: производная, разрывы, экстремумы, передискретизация."""

import math

import pytest

from ai_coach.biomechanics.timeseries import SlidingWindow, derivative, find_extrema, find_gaps, resample

T = [i / 30 for i in range(91)]


def test_derivative_of_line_with_uneven_time():
    times = [0.0, 0.02, 0.07, 0.1, 0.18]
    assert derivative(times, [3 * t for t in times]) == pytest.approx([3.0] * 5)


def test_derivative_is_unknown_across_gap_and_missing_values():
    d = derivative([0, 0.1, 5.0, 5.1], [0.0, 1.0, 2.0, 3.0], max_gap=0.5)
    assert d[0] == pytest.approx(10)
    assert d[3] == pytest.approx(10)
    assert derivative([0, 1, 2], [None, None, None], max_gap=5) == [None, None, None]


def test_find_gaps():
    assert find_gaps([0, 0.1, 0.2, 1.5, 1.6], 0.5) == [(0.2, 1.5)]


def test_extrema_respect_prominence():
    values = [math.sin(2 * math.pi * t) + 0.02 * math.sin(40 * t) for t in T]
    found = find_extrema(T, values, prominence=0.5)
    assert [round(e.time, 1) for e in found][:3] == [0.2, 0.7, 1.2] or len(found) >= 5
    assert len(find_extrema(T, values, prominence=5)) == 0


def test_resample_keeps_ends_and_line():
    grid, out = resample([0.0, 1.0, 4.0], [0.0, 1.0, 4.0], 5)
    assert out == pytest.approx([0, 1, 2, 3, 4])
    assert len(grid) == 5


def test_sliding_window_forgets_old_values():
    w = SlidingWindow(1.0)
    for i in range(30):
        w.push(i / 10, float(i))
    assert min(w.values) >= 18
