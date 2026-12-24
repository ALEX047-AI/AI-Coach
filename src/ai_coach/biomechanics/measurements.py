"""Расчёт именованных измерений по позе.

Имена: ``<измерение>_left`` / ``<измерение>_right`` — по сторонам, ``<измерение>`` — по лучше видимой
стороне, ``_mean`` / ``_min`` / ``_asym`` — агрегаты двух сторон (только если доступны обе стороны,
кроме ``_min``, где при закрытой второй стороне берётся видимая).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from ai_coach.biomechanics import geometry as g
from ai_coach.domain.enums import Side, Unit, Validity
from ai_coach.domain.landmarks import LM
from ai_coach.domain.motion import JointMeasurement, MotionSample, PoseFrame

Points = dict[str, g.Point | None]


@dataclass(frozen=True, slots=True)
class SideSpec:
    """Измерение одной стороны тела: какие точки нужны и как из них получить значение."""

    name: str
    label: str
    unit: Unit
    joints: tuple[str, ...]
    compute: Callable[[Points], float | None]


def _foot_pitch(p: Points) -> float | None:
    """Наклон стопы: угол отрезка пятка→носок к горизонту; положительный, когда пятка выше носка."""
    heel, toe = p["heel"], p["foot_index"]
    if heel is None or toe is None or not (g.is_finite_point(heel) and g.is_finite_point(toe)):
        return None
    dx, dy = abs(toe[0] - heel[0]), toe[1] - heel[1]
    if math.hypot(dx, dy) < g.EPS:
        return None
    return math.degrees(math.atan2(dy, dx))


def _heel_lift(p: Points) -> float | None:
    """Высота пятки над носком в долях длины голени."""
    heel, toe = p["heel"], p["foot_index"]
    if heel is None or toe is None:
        return None
    return g.relative(toe[1] - heel[1], g.distance(p["knee"], p["ankle"]))


def _knee_lift(p: Points) -> float | None:
    """Высота колена относительно таза в долях длины корпуса: стоя ≈ −0,8, колено на уровне таза = 0."""
    hip, knee = p["hip"], p["knee"]
    if hip is None or knee is None:
        return None
    return g.relative(hip[1] - knee[1], g.distance(p["shoulder"], hip))


def _hip_offset(p: Points) -> float | None:
    """Смещение таза от прямой плечо—голеностоп в долях её длины; положительное — таз выше прямой."""
    s, h, a = p["shoulder"], p["hip"], p["ankle"]
    if s is None or h is None or a is None:
        return None
    line = g.vector(s, a)
    length = g.norm(line)
    if length < g.EPS or not math.isfinite(length):
        return None
    offset = g.cross(line, g.vector(s, h)) / length
    # Знак приводится к направлению «вверх на экране» независимо от того, куда смотрит человек.
    return -offset / length if line[0] > 0 else offset / length


SIDE_SPECS: tuple[SideSpec, ...] = (
    SideSpec(
        "knee",
        "Угол колена",
        Unit.DEGREE,
        ("hip", "knee", "ankle"),
        lambda p: g.angle_at(p["hip"], p["knee"], p["ankle"]),
    ),
    SideSpec(
        "hip",
        "Угол тазобедренного сустава",
        Unit.DEGREE,
        ("shoulder", "hip", "knee"),
        lambda p: g.angle_at(p["shoulder"], p["hip"], p["knee"]),
    ),
    SideSpec(
        "elbow",
        "Угол локтя",
        Unit.DEGREE,
        ("shoulder", "elbow", "wrist"),
        lambda p: g.angle_at(p["shoulder"], p["elbow"], p["wrist"]),
    ),
    SideSpec(
        "upper_arm",
        "Угол плечо—корпус",
        Unit.DEGREE,
        ("hip", "shoulder", "elbow"),
        lambda p: g.angle_at(p["hip"], p["shoulder"], p["elbow"]),
    ),
    SideSpec(
        "arm",
        "Подъём руки",
        Unit.DEGREE,
        ("hip", "shoulder", "wrist"),
        lambda p: g.angle_at(p["hip"], p["shoulder"], p["wrist"]),
    ),
    SideSpec(
        "body_line",
        "Линия плечо—таз—голеностоп",
        Unit.DEGREE,
        ("shoulder", "hip", "ankle"),
        lambda p: g.angle_at(p["shoulder"], p["hip"], p["ankle"]),
    ),
    SideSpec("hip_offset", "Смещение таза от прямой", Unit.RATIO, ("shoulder", "hip", "ankle"), _hip_offset),
    SideSpec("foot_pitch", "Наклон стопы", Unit.DEGREE, ("heel", "foot_index"), _foot_pitch),
    SideSpec("heel_lift", "Высота пятки", Unit.RATIO, ("knee", "ankle", "heel", "foot_index"), _heel_lift),
    SideSpec("knee_lift", "Высота колена", Unit.RATIO, ("shoulder", "hip", "knee"), _knee_lift),
)

_SPEC_BY_NAME = {s.name: s for s in SIDE_SPECS}
_GLOBAL_LABELS = {
    "torso_inclination": "Наклон корпуса",
    "stance": "Ширина постановки стоп",
    "view_ratio": "Отношение ширины плеч к корпусу",
}
_SUFFIX_LABELS = {
    "left": "левая сторона",
    "right": "правая сторона",
    "mean": "среднее",
    "min": "меньший из двух",
    "max": "больший из двух",
    "asym": "разница сторон",
}


def measurement_label(name: str) -> str:
    """Русское название измерения по имени."""
    if name in _GLOBAL_LABELS:
        return _GLOBAL_LABELS[name]
    if name in _SPEC_BY_NAME:
        return _SPEC_BY_NAME[name].label
    base, _, suffix = name.rpartition("_")
    if base in _SPEC_BY_NAME and suffix in _SUFFIX_LABELS:
        return f"{_SPEC_BY_NAME[base].label}: {_SUFFIX_LABELS[suffix]}"
    return name


def measurement_unit(name: str) -> Unit:
    if name in ("stance", "view_ratio"):
        return Unit.RATIO
    base = name if name in _SPEC_BY_NAME else name.rpartition("_")[0]
    spec = _SPEC_BY_NAME.get(base)
    return spec.unit if spec else Unit.DEGREE


class MeasurementEngine:
    """Преобразует :class:`PoseFrame` в :class:`MotionSample`.

    Состояние одно: выбранная сторона. Она меняется с гистерезисом, чтобы измерение не прыгало
    между левой и правой ногой при близкой видимости.
    """

    SIDE_SWITCH_MARGIN = 0.12
    SIDE_SMOOTHING = 0.2

    def __init__(self, *, min_confidence: float = 0.5) -> None:
        self.min_confidence = min_confidence
        self._side: Side | None = None
        self._scores = {Side.LEFT: 0.0, Side.RIGHT: 0.0}

    @property
    def side(self) -> Side:
        return self._side or Side.NONE

    def reset(self) -> None:
        self._side = None
        self._scores = {Side.LEFT: 0.0, Side.RIGHT: 0.0}

    def _update_side(self, frame: PoseFrame) -> None:
        joints = ("SHOULDER", "ELBOW", "HIP", "KNEE", "ANKLE")
        for side in (Side.LEFT, Side.RIGHT):
            total = 0.0
            for joint in joints:
                lm = frame.landmarks.get(LM[f"{side.name}_{joint}"])
                total += lm.confidence if lm is not None else 0.0
            score = total / len(joints)
            if self._side is None:
                self._scores[side] = score
            else:
                self._scores[side] += self.SIDE_SMOOTHING * (score - self._scores[side])
        left, right = self._scores[Side.LEFT], self._scores[Side.RIGHT]
        if self._side is None:
            self._side = Side.LEFT if left >= right else Side.RIGHT
        elif self._side is Side.LEFT and right > left + self.SIDE_SWITCH_MARGIN:
            self._side = Side.RIGHT
        elif self._side is Side.RIGHT and left > right + self.SIDE_SWITCH_MARGIN:
            self._side = Side.LEFT

    def measure(self, frame: PoseFrame) -> MotionSample:
        t, src = frame.media_time, frame.source
        values: dict[str, JointMeasurement] = {}
        if not frame.has_person:
            return MotionSample(t, values)
        self._update_side(frame)
        pts: dict[LM, g.Point] = {}
        conf: dict[LM, float] = {}
        for point, lm in frame.landmarks.items():
            iso = g.to_isotropic(lm.x, lm.y, frame.aspect)
            if g.is_finite_point(iso):
                pts[point] = iso
                conf[point] = lm.confidence

        def build(name: str, unit: Unit, needed: list[LM], value: float | None, side: Side) -> None:
            confidence = min((conf.get(p, 0.0) for p in needed), default=0.0)
            if value is None or not math.isfinite(value) or any(p not in pts for p in needed):
                values[name] = JointMeasurement(name, None, unit, t, Validity.UNAVAILABLE, 0.0, src, side)
                return
            validity = Validity.VALID if confidence >= self.min_confidence else Validity.LOW_CONFIDENCE
            values[name] = JointMeasurement(name, value, unit, t, validity, confidence, src, side)

        for spec in SIDE_SPECS:
            for side in (Side.LEFT, Side.RIGHT):
                needed = [LM[f"{side.name}_{j.upper()}"] for j in spec.joints]
                local: Points = {j: pts.get(p) for j, p in zip(spec.joints, needed, strict=True)}
                build(f"{spec.name}_{side.value}", spec.unit, needed, spec.compute(local), side)
            self._aggregate(spec, values, t, src)

        self._global(pts, build)
        return MotionSample(t, values)

    def _aggregate(self, spec: SideSpec, values: dict[str, JointMeasurement], t: float, src: str) -> None:
        left, right = values[f"{spec.name}_left"], values[f"{spec.name}_right"]
        best = left if self._side is Side.LEFT else right
        values[spec.name] = JointMeasurement(
            spec.name, best.value, spec.unit, t, best.validity, best.confidence, src, best.side
        )
        both = [m for m in (left, right) if m.usable and m.value is not None]
        present = [m.value for m in both if m.value is not None]
        conf = min((m.confidence for m in both), default=0.0)

        def put(suffix: str, value: float | None, side: Side) -> None:
            name = f"{spec.name}_{suffix}"
            validity = Validity.VALID if value is not None else Validity.UNAVAILABLE
            values[name] = JointMeasurement(
                name, value, spec.unit, t, validity, conf if value is not None else 0.0, src, side
            )

        pair = len(present) == 2
        put("mean", sum(present) / 2 if pair else None, Side.BOTH)
        put("asym", abs(present[0] - present[1]) if pair else None, Side.BOTH)
        lowest = min(both, key=lambda m: m.value or 0.0, default=None)
        put("min", lowest.value if lowest else None, lowest.side if lowest else Side.NONE)
        highest = max(both, key=lambda m: m.value or 0.0, default=None)
        put("max", highest.value if highest else None, highest.side if highest else Side.NONE)

    @staticmethod
    def _global(pts: dict[LM, g.Point], build: Callable[[str, Unit, list[LM], float | None, Side], None]) -> None:
        ls, rs = pts.get(LM.LEFT_SHOULDER), pts.get(LM.RIGHT_SHOULDER)
        lh, rh = pts.get(LM.LEFT_HIP), pts.get(LM.RIGHT_HIP)
        la, ra = pts.get(LM.LEFT_ANKLE), pts.get(LM.RIGHT_ANKLE)
        torso_points = [LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER, LM.LEFT_HIP, LM.RIGHT_HIP]
        shoulders, hips = g.midpoint(ls, rs), g.midpoint(lh, rh)
        torso = g.distance(shoulders, hips)
        build(
            "torso_inclination",
            Unit.DEGREE,
            torso_points,
            g.inclination_from_vertical(hips, shoulders),
            Side.NONE,
        )
        build("view_ratio", Unit.RATIO, torso_points, g.relative(g.distance(ls, rs), torso), Side.NONE)
        build(
            "stance",
            Unit.RATIO,
            [*torso_points, LM.LEFT_ANKLE, LM.RIGHT_ANKLE],
            g.relative(g.distance(la, ra), torso),
            Side.BOTH,
        )
