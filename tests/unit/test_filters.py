"""Фильтры: сглаживание, время вместо номера кадра, пропуски и проверка параметров."""

import math
import random
import statistics

import pytest

from ai_coach.biomechanics.filters import (
    ExponentialFilter,
    MovingAverageFilter,
    OneEuroFilter,
    PoseFilter,
    make_filter,
    resolve_filter_params,
)
from ai_coach.domain.enums import FilterKind
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.landmarks import LM
from ai_coach.domain.motion import Landmark, PoseFrame


def pose(t, x, visibility=1.0):
    return PoseFrame(t, {LM.LEFT_KNEE: Landmark(x, 0.5, None, visibility)}, 100, 100, "test")


@pytest.mark.parametrize("kind", list(FilterKind))
def test_constant_signal_is_not_changed(kind):
    f = make_filter(kind)
    assert [f(i / 30, 0.4) for i in range(30)] == pytest.approx([0.4] * 30)


@pytest.mark.parametrize("kind", [k for k in FilterKind if k is not FilterKind.NONE])
def test_noise_is_reduced(kind):
    rng = random.Random(1)  # noqa: S311
    noise = [rng.gauss(0, 0.01) for _ in range(300)]
    f = make_filter(kind)
    out = [f(i / 30, v) for i, v in enumerate(noise)]
    assert statistics.pstdev(out[30:]) < 0.75 * statistics.pstdev(noise[30:])


def test_moving_average_uses_seconds_not_frames():
    f = MovingAverageFilter(window=0.1)
    f(0.0, 0.0)
    f(0.05, 0.0)
    assert f(1.0, 1.0) == 1.0  # после паузы старые значения не участвуют


def test_exponential_matches_formula():
    f = ExponentialFilter(tau=0.1)
    f(0.0, 0.0)
    assert f(0.1, 1.0) == pytest.approx(1 - math.exp(-1))
    assert f(0.1, 5.0) == pytest.approx(1 - math.exp(-1))  # повтор того же времени не меняет состояние


def test_one_euro_lags_less_on_fast_motion():
    def lag(beta):
        f = OneEuroFilter(min_cutoff=1.0, beta=beta)
        return max(abs(f(i / 30, i / 30) - i / 30) for i in range(60))

    assert lag(10.0) < lag(0.0)


def test_filter_reset():
    for f in (MovingAverageFilter(), ExponentialFilter(), OneEuroFilter()):
        f(0.0, 5.0)
        f.reset()
        assert f(1.0, 1.0) == 1.0


def test_pose_filter_restarts_after_gap_and_time_reset():
    f = PoseFilter(FilterKind.EXPONENTIAL, max_gap=0.5)
    f.apply(pose(0.0, 0.0))
    assert f.apply(pose(2.0, 1.0)).landmarks[LM.LEFT_KNEE].x == 1.0
    assert f.apply(pose(0.0, 0.2)).landmarks[LM.LEFT_KNEE].x == 0.2


def test_invisible_point_does_not_spoil_filter():
    f = PoseFilter(FilterKind.EXPONENTIAL)
    f.apply(pose(0.0, 0.5))
    outlier = f.apply(pose(0.03, 9.0, visibility=0.05))
    assert outlier.landmarks[LM.LEFT_KNEE].x == 9.0
    assert f.apply(pose(0.06, 0.5)).landmarks[LM.LEFT_KNEE].x == pytest.approx(0.5)


def test_empty_pose_passes_through():
    empty = PoseFrame(0.0, {}, 10, 10, "test")
    assert PoseFilter().apply(empty) is empty


@pytest.mark.parametrize("params", [{"beta": -1}, {"beta": float("nan")}, {"unknown": 1.0}, {"min_cutoff": 1000}])
def test_bad_parameters_are_rejected(params):
    with pytest.raises(ConfigurationError):
        resolve_filter_params(FilterKind.ONE_EURO, params)
