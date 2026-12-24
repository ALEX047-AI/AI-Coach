"""Геометрия: известные углы, инвариантность, вырожденные случаи."""

import math

import pytest

from ai_coach.biomechanics import geometry as g

NAN = float("nan")


@pytest.mark.parametrize(
    ("c", "expected"),
    [((1, 0), 0), ((1, 1), 45), ((0, 1), 90), ((-1, 1), 135), ((-1, 0), 180), ((0, -1), 90)],
)
def test_angle_at_known_values(c, expected):
    assert g.angle_at((1, 0), (0, 0), c) == pytest.approx(expected, abs=1e-9)


def test_angle_is_precise_near_straight_line():
    # arccos теряет точность вблизи 180°, atan2 — нет.
    small = 1e-6
    assert 180 - g.angle_at((1, 0), (0, 0), (-1, small)) == pytest.approx(math.degrees(small), rel=1e-6)


@pytest.mark.parametrize("degrees", range(0, 360, 30))
@pytest.mark.parametrize("scale", [0.01, 1, 500])
def test_angle_does_not_depend_on_rotation_scale_and_shift(degrees, scale):
    r = math.radians(degrees)

    def move(p):
        x, y = p[0] * scale, p[1] * scale
        return (x * math.cos(r) - y * math.sin(r) + 7, x * math.sin(r) + y * math.cos(r) - 3)

    a, b, c = (3.0, 1.0), (0.0, 0.0), (-1.0, 2.0)
    assert g.angle_at(move(a), move(b), move(c)) == pytest.approx(g.angle_at(a, b, c), abs=1e-6)


def test_isotropic_conversion_restores_right_angle():
    """На широком кадре прямой угол в нормализованных координатах выглядит не прямым."""
    aspect = 16 / 9
    pixels = [(400, 0), (0, 0), (400, 400)]
    norm = [(x / 1600, y / 900) for x, y in pixels]
    iso = [g.to_isotropic(x, y, aspect) for x, y in norm]
    assert g.angle_at(*iso) == pytest.approx(45)
    assert g.angle_at(*norm) != pytest.approx(45, abs=5)


@pytest.mark.parametrize("bad", [None, (NAN, 0.0), (float("inf"), 0.0)])
def test_invalid_points_give_none(bad):
    ok = (1.0, 1.0)
    assert g.angle_at(bad, ok, (2.0, 0.0)) is None
    assert g.angle_at(ok, bad, (2.0, 0.0)) is None
    assert g.distance(bad, ok) is None
    assert g.midpoint(ok, bad) is None
    assert g.inclination_from_vertical(bad, ok) is None


def test_degenerate_vectors_give_none():
    assert g.angle_at((1, 1), (1, 1), (2, 2)) is None
    assert g.normalize((0.0, 0.0)) is None
    assert g.signed_angle((0, 0), (1, 0)) is None
    assert g.project((1, 1), (0, 0)) is None
    assert g.relative(1.0, 0.0) is None
    assert g.relative(None, 1.0) is None
    assert g.relative(NAN, 1.0) is None
    assert g.asymmetry(None, 1.0) is None


def test_vector_helpers():
    assert g.inclination_from_vertical((0, 1), (0, 0)) == pytest.approx(0)
    assert g.inclination_from_vertical((0, 1), (1, 1)) == pytest.approx(90)
    assert g.signed_angle((1, 0), (0, 1)) == pytest.approx(90)
    assert g.signed_angle((0, 1), (1, 0)) == pytest.approx(-90)
    assert g.project((3, 4), (2, 0)) == pytest.approx(3)
    assert g.distance((0, 0), (3, 4)) == 5
    assert g.midpoint((0, 0), (2, 4)) == (1, 2)
    assert g.relative(3.0, 2.0) == 1.5
    assert g.asymmetry(10.0, 7.0) == 3
    assert g.to_pixels(0.5, 0.5, 200, 100) == (100, 50)
