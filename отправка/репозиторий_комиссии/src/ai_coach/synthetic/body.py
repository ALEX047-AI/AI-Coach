"""Плоская кинематическая модель тела для синтетических последовательностей.

Единица длины — рост человека. Модель выдаёт 33 точки BlazePose. Это упрощённая фигура для проверки
математики и автоматов, а не имитация реального человека и не замена реальных записей.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from ai_coach.biomechanics.geometry import Point
from ai_coach.domain.landmarks import LM

SHANK, THIGH, TORSO, UPPER_ARM, FOREARM = 0.245, 0.245, 0.29, 0.165, 0.15
HEAD, FOOT, HEEL_BACK, ANKLE_HEIGHT = 0.12, 0.11, 0.035, 0.04
SHOULDER_HALF, HIP_HALF = 0.105, 0.055
DEPTH = 0.012
"""Сдвиг дальней стороны при боковом ракурсе."""

Joints = dict[LM, Point]


def _polar(origin: Point, angle_deg: float, length: float) -> Point:
    """Точка на расстоянии ``length``; угол от вертикали вверх, положительный — вперёд (вправо)."""
    a = math.radians(angle_deg)
    return (origin[0] + length * math.sin(a), origin[1] - length * math.cos(a))


@dataclass(slots=True)
class Leg:
    knee: float = 178.0
    """Угол в колене, градусы."""
    thigh: float | None = None
    """Направление бедра от таза: 180 — вниз, 90 — вперёд. None — бедро строится от стопы."""
    foot_pitch: float = 4.0


@dataclass(slots=True)
class Arm:
    raise_deg: float = 8.0
    """Угол плечо—корпус: 0 — вдоль корпуса, 180 — вверх."""
    elbow: float = 172.0


def _foot(joints: Joints, side: str, ankle: Point, pitch: float, facing: float = 1.0) -> None:
    """Стопа: носок на опоре, пятка поднята на угол ``pitch``."""
    a = math.radians(pitch)
    toe = (ankle[0] + facing * (FOOT - HEEL_BACK) * math.cos(a), ankle[1] + ANKLE_HEIGHT)
    toe = (toe[0], toe[1] + (FOOT - HEEL_BACK) * math.sin(a))
    heel = (toe[0] - facing * FOOT * math.cos(a), toe[1] - FOOT * math.sin(a))
    joints[LM[f"{side}_HEEL"]] = heel
    joints[LM[f"{side}_FOOT_INDEX"]] = toe


def _head(joints: Joints, neck: Point, tilt: float, *, front: bool) -> None:
    head = _polar(neck, tilt, HEAD * 0.75)
    spread = 0.028 if front else 0.004
    shift = 0.0 if front else 0.035
    joints[LM.NOSE] = (head[0] + shift, head[1] + 0.012)
    for name, dx, dy in (
        ("EYE_INNER", 0.35, -0.01),
        ("EYE", 0.6, -0.01),
        ("EYE_OUTER", 0.85, -0.01),
        ("EAR", 1.3, 0.0),
    ):
        joints[LM[f"LEFT_{name}"]] = (head[0] + spread * dx + shift * 0.4, head[1] + dy)
        joints[LM[f"RIGHT_{name}"]] = (head[0] - spread * dx + shift * 0.4, head[1] + dy)
    joints[LM.MOUTH_LEFT] = (head[0] + spread * 0.4 + shift * 0.8, head[1] + 0.03)
    joints[LM.MOUTH_RIGHT] = (head[0] - spread * 0.4 + shift * 0.8, head[1] + 0.03)


def _hand(joints: Joints, side: str, wrist: Point, direction: float) -> None:
    for name, spread in (("PINKY", -12), ("INDEX", 4), ("THUMB", 24)):
        joints[LM[f"{side}_{name}"]] = _polar(wrist, direction + spread, 0.045)


def side_view(
    *,
    torso: float = 3.0,
    left: Leg | None = None,
    right: Leg | None = None,
    arm_left: Arm | None = None,
    arm_right: Arm | None = None,
    hip: Point | None = None,
) -> Joints:
    """Человек стоит лицом вправо. Опорная нога строится от стопы вверх, если таз не задан."""
    left, right = left or Leg(), right or Leg()
    arm_left, arm_right = arm_left or Arm(), arm_right or Arm()
    joints: Joints = {}
    if hip is None:
        support = left if left.thigh is None else right
        # Голень и бедро делят сгиб колена так, чтобы таз оставался над стопой.
        bend = 180.0 - support.knee
        shank_dir = bend * THIGH / (THIGH + SHANK)
        ankle = (0.0, -ANKLE_HEIGHT - 0.075 * math.sin(math.radians(support.foot_pitch)))
        knee = _polar(ankle, shank_dir, SHANK)
        hip = _polar(knee, shank_dir - bend, THIGH)
    for side, leg, depth in (("LEFT", left, 0.0), ("RIGHT", right, -DEPTH)):
        h = (hip[0] + depth, hip[1] + depth * 0.3)
        joints[LM[f"{side}_HIP"]] = h
        if leg.thigh is None:
            bend = 180.0 - leg.knee
            thigh_dir = 180.0 + bend * SHANK / (THIGH + SHANK) - bend
        else:
            thigh_dir = leg.thigh
        knee = _polar(h, thigh_dir, THIGH)
        ankle = _polar(knee, thigh_dir + (180.0 - leg.knee), SHANK)
        joints[LM[f"{side}_KNEE"]] = knee
        joints[LM[f"{side}_ANKLE"]] = ankle
        _foot(joints, side, ankle, leg.foot_pitch)
    neck = _polar(hip, torso, TORSO)
    for side, arm, depth in (("LEFT", arm_left, 0.0), ("RIGHT", arm_right, -DEPTH)):
        shoulder = (neck[0] + depth, neck[1] + depth * 0.3)
        upper = torso + 180.0 - arm.raise_deg
        elbow = _polar(shoulder, upper, UPPER_ARM)
        fore = upper - (180.0 - arm.elbow)
        wrist = _polar(elbow, fore, FOREARM)
        joints[LM[f"{side}_SHOULDER"]] = shoulder
        joints[LM[f"{side}_ELBOW"]] = elbow
        joints[LM[f"{side}_WRIST"]] = wrist
        _hand(joints, side, wrist, fore)
    _head(joints, neck, torso, front=False)
    return joints


def front_view(
    *,
    arm_left: Arm | None = None,
    arm_right: Arm | None = None,
    stance: float = 0.10,
    lift_left: float = 0.0,
    lift_right: float = 0.0,
) -> Joints:
    """Человек стоит лицом к камере. Левая сторона тела — справа на изображении.

    ``stance`` — расстояние между голеностопами; ``lift_*`` — подъём колена, 0..1 (1 — до таза).
    """
    arm_left, arm_right = arm_left or Arm(), arm_right or Arm()
    joints: Joints = {}
    leg_len = THIGH + SHANK
    dx = stance / 2 - HIP_HALF
    hip_y = -ANKLE_HEIGHT - math.sqrt(max(leg_len**2 - dx**2, 1e-6)) * 0.998
    for side, sign, lift, arm in (("LEFT", 1.0, lift_left, arm_left), ("RIGHT", -1.0, lift_right, arm_right)):
        h = (sign * HIP_HALF, hip_y)
        joints[LM[f"{side}_HIP"]] = h
        lean = math.degrees(math.asin(max(-1.0, min(1.0, dx / leg_len))))
        knee = _polar(h, 180.0 - sign * lean, THIGH)
        knee = (knee[0], h[1] + (knee[1] - h[1]) * (1.0 - lift))
        ankle = (_polar(knee, 180.0 - sign * lean, SHANK)[0], knee[1] + SHANK * math.cos(math.radians(lean)))
        joints[LM[f"{side}_KNEE"]] = knee
        joints[LM[f"{side}_ANKLE"]] = ankle
        joints[LM[f"{side}_HEEL"]] = (ankle[0], ankle[1] + ANKLE_HEIGHT * 0.7)
        joints[LM[f"{side}_FOOT_INDEX"]] = (ankle[0] + sign * 0.02, ankle[1] + ANKLE_HEIGHT)
        shoulder = (sign * SHOULDER_HALF, hip_y - TORSO)
        torso_dir = math.degrees(math.atan2(h[0] - shoulder[0], shoulder[1] - h[1]))
        upper = torso_dir - sign * arm.raise_deg
        elbow = _polar(shoulder, upper, UPPER_ARM)
        fore = upper - sign * (180.0 - arm.elbow)
        wrist = _polar(elbow, fore, FOREARM)
        joints[LM[f"{side}_SHOULDER"]] = shoulder
        joints[LM[f"{side}_ELBOW"]] = elbow
        joints[LM[f"{side}_WRIST"]] = wrist
        _hand(joints, side, wrist, fore)
    _head(joints, (0.0, hip_y - TORSO), 0.0, front=True)
    return joints


def _two_link(root: Point, end: Point, a: float, b: float, side: float) -> Point:
    """Средний сустав цепочки из двух звеньев между ``root`` и ``end`` (закон косинусов)."""
    dx, dy = end[0] - root[0], end[1] - root[1]
    d = min(max(math.hypot(dx, dy), abs(a - b) + 1e-6), a + b - 1e-6)
    along = (a * a - b * b + d * d) / (2 * d)
    h = math.sqrt(max(a * a - along * along, 0.0)) * side
    ux, uy = dx / d, dy / d
    return (root[0] + ux * along - uy * h, root[1] + uy * along + ux * h)


def prone_view(*, elbow: float = 170.0, hip_offset: float = 0.0) -> Joints:
    """Упор лёжа, голова справа. Кисти под плечами, стопы на полу.

    ``hip_offset`` — смещение таза от прямой плечо—голеностоп в долях её длины, вверх положительное.
    """
    joints: Joints = {}
    reach = math.sqrt(UPPER_ARM**2 + FOREARM**2 - 2 * UPPER_ARM * FOREARM * math.cos(math.radians(elbow)))
    wrist = (0.0, -0.01)
    shoulder = (0.0, wrist[1] - reach)
    leg = THIGH + SHANK
    length = TORSO + leg
    ankle_y = -0.06
    ankle = (-math.sqrt(length**2 - (ankle_y - shoulder[1]) ** 2), ankle_y)
    ux, uy = (ankle[0] - shoulder[0]) / length, (ankle[1] - shoulder[1]) / length
    off = hip_offset * length
    base = (shoulder[0] + ux * TORSO, shoulder[1] + uy * TORSO)
    hip = (base[0] - uy * off, base[1] + ux * off)
    knee = ((hip[0] + ankle[0]) / 2, (hip[1] + ankle[1]) / 2)
    mid = _two_link(shoulder, wrist, UPPER_ARM, FOREARM, 1.0)
    for side, depth in (("LEFT", 0.0), ("RIGHT", -DEPTH)):
        for name, p in (
            ("SHOULDER", shoulder),
            ("ELBOW", mid),
            ("WRIST", wrist),
            ("HIP", hip),
            ("KNEE", knee),
            ("ANKLE", ankle),
        ):
            joints[LM[f"{side}_{name}"]] = (p[0] + depth, p[1] + depth * 0.5)
        joints[LM[f"{side}_HEEL"]] = (ankle[0] - 0.03 + depth, ankle[1] - 0.015)
        joints[LM[f"{side}_FOOT_INDEX"]] = (ankle[0] + 0.005 + depth, ankle[1] + 0.055)
        _hand(joints, side, (wrist[0] + depth, wrist[1]), 90.0)
    _head(joints, shoulder, 80.0, front=False)
    return joints


def supine_view(*, hip_angle: float = 125.0) -> Joints:
    """Лёжа на спине, колени согнуты, голова слева. Угол плечо—таз—колено задаётся явно."""
    joints: Joints = {}
    shoulder = (0.0, -0.04)
    foot = (TORSO + 0.17, -ANKLE_HEIGHT)
    lo, hi = -5.0, 75.0

    def solve(lift: float) -> tuple[Point, Point, float]:
        a = math.radians(lift)
        hip = (shoulder[0] + TORSO * math.cos(a), shoulder[1] - TORSO * math.sin(a))
        knee = _two_link(hip, foot, THIGH, SHANK, -1.0)
        u = (shoulder[0] - hip[0], shoulder[1] - hip[1])
        v = (knee[0] - hip[0], knee[1] - hip[1])
        # Угол со знаком: за 180° он продолжает расти, поэтому поиск остаётся однозначным.
        ang = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])) % 360
        return hip, knee, ang

    # Подъём таза монотонно раскрывает угол; ищем нужный угол делением отрезка.
    for _ in range(40):
        mid = (lo + hi) / 2
        if solve(mid)[2] < hip_angle:
            lo = mid
        else:
            hi = mid
    hip, knee, _ = solve((lo + hi) / 2)
    for side, depth in (("LEFT", 0.0), ("RIGHT", DEPTH)):
        for name, p in (
            ("SHOULDER", shoulder),
            ("HIP", hip),
            ("KNEE", knee),
            ("ANKLE", foot),
            ("ELBOW", (shoulder[0] + 0.15, -0.015)),
            ("WRIST", (shoulder[0] + 0.29, -0.012)),
        ):
            joints[LM[f"{side}_{name}"]] = (p[0] + depth, p[1] - depth * 0.3)
        joints[LM[f"{side}_HEEL"]] = (foot[0] - 0.02 + depth, foot[1] + 0.03)
        joints[LM[f"{side}_FOOT_INDEX"]] = (foot[0] + 0.08 + depth, foot[1] + 0.035)
        _hand(joints, side, (shoulder[0] + 0.29 + depth, -0.012), 90.0)
    _head(joints, shoulder, -85.0, front=False)
    return joints
