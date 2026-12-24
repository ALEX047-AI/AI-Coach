"""Геометрия на плоскости кадра.

Функции не знают ни о детекторе, ни об интерфейсе. При некорректном входе (NaN, бесконечность,
нулевая длина вектора, отсутствующая точка) возвращается ``None``, а не ноль и не исключение.

Координаты: ось x вправо, ось y вниз. Перед расчётом углов нормализованные координаты приводятся
к одинаковому масштабу осей (:func:`to_isotropic`), иначе углы искажаются пропорциями кадра.
"""

from __future__ import annotations

import math

Point = tuple[float, float]
EPS = 1e-9


def is_finite_point(p: Point | None) -> bool:
    return p is not None and math.isfinite(p[0]) and math.isfinite(p[1])


def to_isotropic(x: float, y: float, aspect: float) -> Point:
    """Нормализованные координаты → единицы высоты кадра (одинаковый масштаб по x и y)."""
    return (x * aspect, y)


def to_pixels(x: float, y: float, width: int, height: int) -> Point:
    return (x * width, y * height)


def vector(a: Point, b: Point) -> Point:
    return (b[0] - a[0], b[1] - a[1])


def dot(u: Point, v: Point) -> float:
    return u[0] * v[0] + u[1] * v[1]


def cross(u: Point, v: Point) -> float:
    return u[0] * v[1] - u[1] * v[0]


def norm(u: Point) -> float:
    return math.hypot(u[0], u[1])


def normalize(u: Point) -> Point | None:
    n = norm(u)
    if not math.isfinite(n) or n < EPS:
        return None
    return (u[0] / n, u[1] / n)


def distance(a: Point | None, b: Point | None) -> float | None:
    if a is None or b is None or not (is_finite_point(a) and is_finite_point(b)):
        return None
    return norm(vector(a, b))


def midpoint(a: Point | None, b: Point | None) -> Point | None:
    if a is None or b is None or not (is_finite_point(a) and is_finite_point(b)):
        return None
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def angle_between(u: Point, v: Point) -> float | None:
    """Угол между векторами, 0..180°.

    Используется atan2(|u×v|, u·v): в отличие от arccos он точен вблизи 0° и 180°.
    """
    if normalize(u) is None or normalize(v) is None:
        return None
    return math.degrees(math.atan2(abs(cross(u, v)), dot(u, v)))


def angle_at(a: Point | None, vertex: Point | None, c: Point | None) -> float | None:
    """Угол при вершине ``vertex`` между лучами к ``a`` и ``c``, 0..180°."""
    if a is None or vertex is None or c is None:
        return None
    if not (is_finite_point(a) and is_finite_point(vertex) and is_finite_point(c)):
        return None
    return angle_between(vector(vertex, a), vector(vertex, c))


def signed_angle(u: Point, v: Point) -> float | None:
    """Ориентированный угол от ``u`` к ``v``, −180..180°. Положительный — по часовой стрелке на экране."""
    if normalize(u) is None or normalize(v) is None:
        return None
    return math.degrees(math.atan2(cross(u, v), dot(u, v)))


def inclination_from_vertical(lower: Point | None, upper: Point | None) -> float | None:
    """Отклонение отрезка ``lower→upper`` от вертикали: 0° — вертикально вверх, 90° — горизонтально."""
    if lower is None or upper is None or not (is_finite_point(lower) and is_finite_point(upper)):
        return None
    return angle_between(vector(lower, upper), (0.0, -1.0))


def project(u: Point, axis: Point) -> float | None:
    """Скалярная проекция вектора на ось."""
    unit = normalize(axis)
    if unit is None or not is_finite_point(u):
        return None
    return dot(u, unit)


def relative(value: float | None, reference: float | None) -> float | None:
    """Отношение длины к опорной длине тела; None, если опорная длина вырождена."""
    if value is None or reference is None or not math.isfinite(value) or not math.isfinite(reference):
        return None
    if abs(reference) < EPS:
        return None
    return value / reference


def asymmetry(left: float | None, right: float | None) -> float | None:
    """Модуль разности левого и правого измерений в исходных единицах."""
    if left is None or right is None or not (math.isfinite(left) and math.isfinite(right)):
        return None
    return abs(left - right)
