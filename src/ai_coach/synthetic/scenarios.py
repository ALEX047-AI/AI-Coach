"""Воспроизводимые синтетические сценарии с известным ожидаемым результатом.

Сценарий — это расписание параметра движения (угол, высота…), из которого кинематическая модель строит
позы. Все случайные величины берутся из генератора с фиксированным seed.

Синтетика проверяет математику, автоматы и правила. Она не доказывает качество анализа реальных
движений и в приложении всегда помечена как синтетическая.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace

import numpy as np

from ai_coach.domain.enums import Side
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.landmarks import LM, is_right
from ai_coach.domain.models import GroundTruthAnnotation, GroundTruthInterval
from ai_coach.domain.motion import Landmark, PoseFrame
from ai_coach.synthetic import body
from ai_coach.synthetic.body import Arm, Joints, Leg

GENERATOR_VERSION = "1.0"
FRAME_W, FRAME_H = 960, 720
SCALE = 0.72
GROUND = 0.92


@dataclass(frozen=True, slots=True)
class Move:
    """Одно движение: до какого значения и за какое время. ``second`` — значение второй стороны."""

    peak: float
    down: float = 0.9
    hold: float = 0.25
    up: float = 0.9
    pause: float = 0.5
    side: Side = Side.BOTH
    second: float | None = None
    shift: float = 0.0
    """Запаздывание второй части составного движения, секунды."""
    aux: float = 0.0
    """Дополнительное отклонение (наклон корпуса, смещение таза), сопровождающее движение."""
    back: float | None = None
    """Неполный возврат: значение, до которого дошёл человек вместо исходного."""


@dataclass(frozen=True, slots=True)
class Expected:
    completed: int
    incomplete: int = 0
    interrupted: int = 0
    events: frozenset[str] = frozenset()
    """Коды отклонений, которые обязаны появиться. Любые другие отклонения — ошибка."""


@dataclass(frozen=True)
class Scenario:
    id: str
    exercise_id: str
    title: str
    description: str
    moves: tuple[Move, ...]
    expected: Expected
    seed: int = 20261222
    fps: float = 30.0
    fps_jitter: float = 0.0
    noise: float = 0.0
    """СКО шума координат в долях высоты кадра."""
    lost: tuple[tuple[float, float], ...] = ()
    """Интервалы, когда человек не распознан."""
    hidden: tuple[tuple[float, float, tuple[str, ...]], ...] = ()
    """Интервалы низкой видимости суставов: (начало, конец, имена суставов)."""
    skip: tuple[tuple[float, float], ...] = ()
    """Интервалы без кадров вообще (разрыв записи)."""
    lead: float = 0.8
    tail: float = 0.8
    view: str = "native"
    tags: tuple[str, ...] = field(default=())
    generator_version: str = GENERATOR_VERSION

    @property
    def duration(self) -> float:
        return self.lead + self.tail + sum(m.down + m.hold + m.up + m.pause for m in self.moves)


def _smooth(u: float) -> float:
    u = min(1.0, max(0.0, u))
    return 0.5 - 0.5 * math.cos(math.pi * u)


@dataclass(frozen=True, slots=True)
class _State:
    """Значения в момент t: первая и вторая стороны (или части) движения, вспомогательное отклонение."""

    first: float
    second: float
    aux: float


def _sample(sc: Scenario, rest: float, t: float) -> _State:
    clock = sc.lead
    base = rest
    for m in sc.moves:
        end = clock + m.down + m.hold + m.up + m.pause
        after = rest if m.back is None else m.back

        def curve(tt: float, peak: float, m: Move = m, start: float = clock, b: float = base, a: float = after):  # type: ignore[no-untyped-def]
            x = tt - start
            if x <= m.down:
                return b + (peak - b) * _smooth(x / m.down)
            x -= m.down
            if x <= m.hold:
                return peak
            x -= m.hold
            return peak + (a - peak) * _smooth(x / m.up)

        if t < end or m is sc.moves[-1]:
            second_peak = m.peak if m.second is None else m.second
            a = curve(t, m.peak)
            b = curve(t - m.shift, second_peak)
            span = m.peak - rest
            ratio = 0.0 if abs(span) < 1e-9 else (a - rest) / span
            if m.side is Side.LEFT:
                b = rest
            elif m.side is Side.RIGHT:
                a, b = rest, a
            return _State(a, b, m.aux * min(1.0, max(0.0, ratio)))
        clock, base = end, after
    return _State(rest, rest, 0.0)


# --- Построение позы по состоянию ---------------------------------------------------------------

PoseBuilder = Callable[[_State], Joints]


def _squat(s: _State) -> Joints:
    depth = (178 - s.first) / 90
    leg = Leg(s.first)
    return body.side_view(
        torso=3 + 30 * depth + s.aux,
        left=leg,
        right=leg,
        arm_left=Arm(8 + 50 * depth),
        arm_right=Arm(8 + 50 * depth),
    )


def _push_up(s: _State) -> Joints:
    return body.prone_view(elbow=s.first, hip_offset=s.aux)


def _lunge(s: _State) -> Joints:
    """first — угол колена левой (передней) ноги; если движется second, впереди правая."""
    lead_left = s.first <= s.second
    knee = min(s.first, s.second)
    k = (178 - knee) / 90
    front = Leg(knee, 180 - 88 * k)
    rear = Leg(178 - 75 * k, 180 + 12 * k)
    leg_drop = (body.THIGH + body.SHANK) - 0.245 * k * 0.95
    hip = (0.0, -body.ANKLE_HEIGHT - leg_drop)
    left, right = (front, rear) if lead_left else (rear, front)
    return body.side_view(torso=4 + s.aux, left=left, right=right, hip=hip)


def _plank(s: _State) -> Joints:
    return body.prone_view(elbow=168.0, hip_offset=s.first)


def _lateral(s: _State) -> Joints:
    return body.front_view(arm_left=Arm(s.first), arm_right=Arm(s.second))


def _curl(s: _State) -> Joints:
    return body.side_view(arm_left=Arm(8 + s.aux, s.first), arm_right=Arm(8 + s.aux, s.second))


def _overhead(s: _State) -> Joints:
    return body.front_view(arm_left=Arm(s.first), arm_right=Arm(s.second))


def _bend(s: _State) -> Joints:
    leg = Leg(176 - s.aux)
    return body.side_view(torso=s.first, left=leg, right=leg, arm_left=Arm(30), arm_right=Arm(30))


def _knee_raise(s: _State) -> Joints:
    return body.front_view(lift_left=s.first, lift_right=s.second)


def _jack(s: _State) -> Joints:
    """first — раскрытие рук 0..1, second — раскрытие ног 0..1."""
    arm = Arm(10 + 155 * s.first)
    return body.front_view(arm_left=arm, arm_right=arm, stance=0.075 + 0.26 * s.second)


def _bridge(s: _State) -> Joints:
    return body.supine_view(hip_angle=s.first)


def _calf(s: _State) -> Joints:
    leg = Leg(178, None, s.first)
    return body.side_view(left=leg, right=leg)


@dataclass(frozen=True, slots=True)
class _Kind:
    rest: float
    build: PoseBuilder
    far_visibility: float
    """Видимость дальней стороны тела (1.0 — ракурс без дальней стороны)."""


KINDS: dict[str, _Kind] = {
    "squat": _Kind(178, _squat, 0.55),
    "push_up": _Kind(170, _push_up, 0.55),
    "lunge": _Kind(178, _lunge, 0.75),
    "plank": _Kind(0.0, _plank, 0.55),
    "lateral_raise": _Kind(10, _lateral, 1.0),
    "biceps_curl": _Kind(170, _curl, 0.8),
    "overhead_raise": _Kind(10, _overhead, 1.0),
    "torso_bend": _Kind(4, _bend, 0.55),
    "knee_raise": _Kind(0.0, _knee_raise, 1.0),
    "jumping_jack": _Kind(0.0, _jack, 1.0),
    "glute_bridge": _Kind(120, _bridge, 0.55),
    "calf_raise": _Kind(4, _calf, 0.55),
}


# --- Каталог ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Values:
    """Опорные значения упражнения для построения сценариев."""

    good: float
    shallow: float
    """Засчитывается, но меньше рекомендуемого."""
    incomplete: float
    """Не достигает порога засчитывания."""
    shallow_code: str
    tempo: tuple[float, float, float, float] = (0.9, 0.25, 0.9, 0.5)
    alternate: bool = False


VALUES: dict[str, _Values] = {
    "squat": _Values(88, 108, 132, "SQUAT_SHALLOW"),
    "push_up": _Values(82, 100, 125, "PUSHUP_SHALLOW"),
    "lunge": _Values(92, 113, 134, "LUNGE_SHALLOW", (1.0, 0.3, 1.0, 0.6), True),
    "lateral_raise": _Values(88, 70, 48, "LATERAL_LOW"),
    "biceps_curl": _Values(45, 68, 100, "CURL_SHORT"),
    "overhead_raise": _Values(168, 140, 100, "OVERHEAD_LOW", (1.0, 0.25, 1.0, 0.5)),
    "torso_bend": _Values(72, 52, 35, "BEND_SHALLOW", (1.1, 0.3, 1.1, 0.6)),
    "knee_raise": _Values(1.0, 0.82, 0.52, "KNEE_LOW", (0.4, 0.12, 0.4, 0.3), True),
    "jumping_jack": _Values(1.0, 0.8, 0.5, "JACK_SMALL", (0.4, 0.12, 0.4, 0.25)),
    "glute_bridge": _Values(174, 163, 148, "BRIDGE_LOW"),
    "calf_raise": _Values(38, 27, 20.5, "CALF_LOW", (0.6, 0.3, 0.6, 0.4)),
}


def _moves(ex: str, peak: float, n: int) -> tuple[Move, ...]:
    v = VALUES[ex]
    down, hold, up, pause = v.tempo
    out = []
    for i in range(n):
        side = Side.BOTH
        if v.alternate:
            side = Side.LEFT if i % 2 == 0 else Side.RIGHT
        out.append(Move(peak, down, hold, up, pause, side))
    return tuple(out)


def _rep_scenarios(ex: str) -> list[Scenario]:
    v = VALUES[ex]
    down, hold, up, pause = v.tempo
    cycle = down + hold + up + pause
    lead = 0.8
    good5 = _moves(ex, v.good, 5)
    if cycle < 2:  # быстрым упражнениям нужна пауза, чтобы после потери вернуться в исходное положение
        spaced = tuple(replace(m, pause=1.0) for m in good5)
        cycle += 1.0 - pause
    else:
        spaced = good5
    mid2 = lead + cycle + down + hold / 2  # середина второго повторения

    def sc(suffix: str, title: str, text: str, moves: tuple[Move, ...], exp: Expected, **kw: object) -> Scenario:
        return Scenario(f"{ex}.{suffix}", ex, title, text, moves, exp, **kw)  # type: ignore[arg-type]

    shallow = frozenset({v.shallow_code})
    inc = frozenset({"REP_INCOMPLETE"})
    primary = {
        "lateral_raise": ("elbow",),
        "biceps_curl": ("elbow", "wrist"),
        "overhead_raise": ("wrist",),
        "push_up": ("elbow", "wrist"),
        "calf_raise": ("heel", "foot_index"),
        "jumping_jack": ("wrist", "ankle"),
        "torso_bend": ("shoulder",),
        "glute_bridge": ("hip",),
    }.get(ex, ("knee",))
    mixed = (good5[0], _moves(ex, v.incomplete, 2)[1], *_moves(ex, v.good, 4)[2:4])
    # Чередование сторон сохраняется: незавершённое движение в нём не участвует.
    if v.alternate:
        mixed = (
            Move(v.good, down, hold, up, pause, Side.LEFT),
            Move(v.incomplete, down, hold, up, pause, Side.RIGHT),
            Move(v.good, down, hold, up, pause, Side.RIGHT),
            Move(v.good, down, hold, up, pause, Side.LEFT),
        )
    return [
        sc("single", "Одно повторение", "Одно завершённое движение.", _moves(ex, v.good, 1), Expected(1)),
        sc("normal", "Пять повторений", "Пять завершённых движений в ровном темпе.", good5, Expected(5)),
        sc(
            "shallow",
            "Недостаточная амплитуда",
            "Движения засчитываются, но не доходят до рекомендуемого значения.",
            _moves(ex, v.shallow, 3),
            Expected(3, events=shallow),
        ),
        sc(
            "incomplete",
            "Незавершённое движение",
            "Второе движение не доходит до порога засчитывания.",
            mixed,
            Expected(3, 1, events=inc),
        ),
        sc(
            "lost",
            "Потеря ключевых точек",
            "Во втором повторении рабочие суставы не видны полторы секунды.",
            spaced,
            Expected(4, interrupted=1),
            hidden=((mid2, mid2 + 1.5, primary),) if v.tempo[0] > 0.5 else ((mid2, mid2 + 0.8, primary),),
        ),
        sc(
            "noise",
            "Шум координат",
            "Пять повторений с гауссовым шумом координат.",
            good5,
            Expected(5),
            noise=0.0015 if ex == "calf_raise" else 0.003,
        ),
        sc(
            "low_fps",
            "Переменная частота кадров",
            "Пять повторений при 15 кадрах в секунду с неравномерным шагом.",
            good5,
            Expected(5),
            fps=15.0,
            fps_jitter=0.25,
        ),
        sc(
            "gap",
            "Разрыв записи",
            "Во втором повторении пропала одна секунда записи.",
            spaced,
            Expected(4, interrupted=1),
            skip=((mid2 - 0.1, mid2 + 0.9),),
        ),
        sc(
            "still",
            "Нет движения",
            "Человек стоит (лежит) в исходном положении; считать нечего.",
            (Move(KINDS[ex].rest, 1.5, 1.0, 1.5, 0.5),),
            Expected(0),
            noise=0.0015 if ex == "calf_raise" else 0.003,
        ),
    ]


def _border(ex: str, over: float, under: float) -> list[Scenario]:
    """Пограничные значения: чуть дальше и чуть ближе порога засчитывания."""
    v = VALUES[ex]
    return [
        Scenario(
            f"{ex}.border_over",
            ex,
            "Чуть дальше порога",
            "Движение немного переходит порог засчитывания.",
            tuple(Move(over, m.down, 0.35, m.up, m.pause, m.side) for m in _moves(ex, over, 2)),
            Expected(2, events=frozenset({v.shallow_code})),
        ),
        Scenario(
            f"{ex}.border_under",
            ex,
            "Чуть ближе порога",
            "Движение немного не доходит до порога засчитывания.",
            tuple(Move(under, m.down, 0.35, m.up, m.pause, m.side) for m in _moves(ex, under, 2)),
            Expected(0, 2, events=frozenset({"REP_INCOMPLETE"})),
        ),
    ]


def _special() -> list[Scenario]:
    ev = frozenset
    left, right = Side.LEFT, Side.RIGHT
    return [
        Scenario(
            "squat.torso_lean",
            "squat",
            "Сильный наклон корпуса",
            "Приседания с наклоном корпуса больше заданного.",
            tuple(Move(88, aux=35) for _ in range(3)),
            Expected(3, events=ev({"SQUAT_TORSO_LEAN"})),
        ),
        Scenario(
            "squat.fast_up",
            "squat",
            "Быстрый подъём",
            "Подъём короче заданного времени.",
            tuple(Move(88, up=0.38, pause=0.8) for _ in range(3)),
            Expected(3, events=ev({"SQUAT_FAST_UP"})),
        ),
        Scenario(
            "squat.no_return",
            "squat",
            "Неполное выпрямление",
            "После первого приседания человек не выпрямился и снова опустился.",
            (Move(88, back=148, pause=0.0), Move(88), Move(88)),
            Expected(2, 1, events=ev({"REP_NO_RETURN"})),
        ),
        Scenario(
            "push_up.hip_sag",
            "push_up",
            "Провисание таза",
            "Таз опускается ниже линии плечо—голеностоп.",
            tuple(Move(82, aux=-0.11) for _ in range(3)),
            Expected(3, events=ev({"PUSHUP_HIP_SAG"})),
        ),
        Scenario(
            "push_up.hip_high",
            "push_up",
            "Высоко поднятый таз",
            "Таз выше линии плечо—голеностоп.",
            tuple(Move(82, aux=0.18) for _ in range(3)),
            Expected(3, events=ev({"PUSHUP_HIP_HIGH"})),
        ),
        Scenario(
            "lunge.torso_lean",
            "lunge",
            "Наклон корпуса в выпаде",
            "Корпус наклонён сильнее заданного.",
            (Move(92, 1.0, 0.3, 1.0, 0.6, left, aux=42), Move(92, 1.0, 0.3, 1.0, 0.6, right, aux=42)),
            Expected(2, events=ev({"LUNGE_TORSO_LEAN"})),
        ),
        Scenario(
            "plank.hold",
            "plank",
            "Удержание 12 секунд",
            "Ровная планка без отклонений.",
            (Move(0.0, 0.1, 10.2, 0.1, 0.0),),
            Expected(1),
        ),
        Scenario(
            "plank.noise",
            "plank",
            "Удержание с шумом",
            "Ровная планка с шумом координат.",
            (Move(0.0, 0.1, 10.2, 0.1, 0.0),),
            Expected(1),
            noise=0.003,
        ),
        Scenario(
            "plank.sag",
            "plank",
            "Провисание таза",
            "Таз опускается ниже допуска, но удержание продолжается.",
            (Move(-0.10, 1.0, 6.0, 1.0, 2.0),),
            Expected(1, events=ev({"PLANK_HIP_SAG"})),
        ),
        Scenario(
            "plank.high",
            "plank",
            "Поднятый таз",
            "Таз выше допуска, но удержание продолжается.",
            (Move(0.13, 1.0, 6.0, 1.0, 2.0),),
            Expected(1, events=ev({"PLANK_HIP_HIGH"})),
        ),
        Scenario(
            "plank.broken",
            "plank",
            "Прерванное удержание",
            "Через несколько секунд таз поднят высоко, затем планка принята снова.",
            (Move(0.0, 0.1, 5.0, 0.1, 0.0), Move(0.32, 0.6, 2.0, 0.6, 5.0)),
            Expected(2, events=ev()),
        ),
        Scenario(
            "plank.short",
            "plank",
            "Слишком короткое удержание",
            "Удержание короче минимального интервала.",
            (Move(0.0, 0.1, 0.8, 0.1, 0.0), Move(0.32, 0.5, 2.0, 0.1, 0.0, back=0.32)),
            Expected(0, 1, events=ev({"HOLD_SHORT"})),
            tail=0.0,
        ),
        Scenario(
            "plank.lost",
            "plank",
            "Потеря наблюдения в планке",
            "Человек пропадает из кадра на две секунды.",
            (Move(0.0, 0.1, 12.0, 0.1, 0.0),),
            Expected(1, interrupted=1),
            lost=((5.0, 7.0),),
        ),
        Scenario(
            "plank.standing",
            "plank",
            "Человек стоит",
            "Прямое тело стоя не должно приниматься за планку.",
            (Move(178, 1.0, 5.0, 1.0, 0.5),),
            Expected(0),
            view="squat",
        ),
        Scenario(
            "lateral_raise.asymmetry",
            "lateral_raise",
            "Асимметрия",
            "Правая рука поднимается заметно ниже левой.",
            tuple(Move(98, second=72) for _ in range(3)),
            Expected(3, events=ev({"LATERAL_ASYMMETRY"})),
        ),
        Scenario(
            "overhead_raise.asymmetry",
            "overhead_raise",
            "Асимметрия",
            "Левая рука поднимается ниже правой.",
            tuple(Move(142, 1.0, 0.25, 1.0, 0.5, second=176) for _ in range(3)),
            Expected(3, events=ev({"OVERHEAD_ASYMMETRY"})),
        ),
        Scenario(
            "biceps_curl.alternating",
            "biceps_curl",
            "Поочерёдное сгибание",
            "Левая и правая рука работают по очереди: шесть повторений.",
            tuple(Move(45, side=left if i % 2 == 0 else right) for i in range(6)),
            Expected(6),
        ),
        Scenario(
            "biceps_curl.one_arm",
            "biceps_curl",
            "Одна рука",
            "Работает только левая рука.",
            tuple(Move(45, side=left) for _ in range(4)),
            Expected(4),
        ),
        Scenario(
            "biceps_curl.elbow_drift",
            "biceps_curl",
            "Локоть уходит вперёд",
            "Плечо отводится от корпуса во время сгибания.",
            tuple(Move(45, aux=45) for _ in range(3)),
            Expected(3, events=ev({"CURL_ELBOW_DRIFT"})),
        ),
        Scenario(
            "torso_bend.knees",
            "torso_bend",
            "Согнутые колени",
            "Во время наклона колени заметно сгибаются.",
            tuple(Move(72, 1.1, 0.3, 1.1, 0.6, aux=55) for _ in range(3)),
            Expected(3, events=ev({"BEND_KNEES"})),
        ),
        Scenario(
            "knee_raise.same_leg",
            "knee_raise",
            "Нет чередования",
            "Все подъёмы выполнены одной ногой.",
            tuple(Move(1.0, 0.4, 0.12, 0.4, 0.3, left) for _ in range(4)),
            Expected(4, events=ev({"KNEE_NO_ALTERNATION"})),
        ),
        Scenario(
            "jumping_jack.desync",
            "jumping_jack",
            "Рассогласование",
            "Ноги запаздывают относительно рук.",
            tuple(Move(1.0, 0.5, 0.6, 0.5, 0.7, shift=0.35) for _ in range(3)),
            Expected(3, events=ev({"JACK_DESYNC"})),
        ),
        Scenario(
            "jumping_jack.arms_only",
            "jumping_jack",
            "Только руки",
            "Ноги неподвижны: движение не должно засчитываться.",
            tuple(Move(1.0, 0.4, 0.12, 0.4, 0.3, second=0.0) for _ in range(4)),
            Expected(0, 0),
        ),
        Scenario(
            "squat.occluded_partial",
            "squat",
            "Кратковременное перекрытие",
            "Колено не видно 0,3 секунды: повторение не должно потеряться.",
            tuple(Move(88) for _ in range(3)),
            Expected(3),
            hidden=((2.2, 2.5, ("knee",)),),
        ),
    ]


_BORDERS: dict[str, tuple[float, float]] = {
    "squat": (111, 119),
    "push_up": (101.5, 109),
    "lunge": (116, 124),
    "lateral_raise": (66, 58),
    "biceps_curl": (71, 79),
    "overhead_raise": (139, 126),
    "torso_bend": (48, 42),
    "knee_raise": (0.77, 0.69),
    "jumping_jack": (0.79, 0.6),
    "glute_bridge": (161, 155),
    "calf_raise": (26, 22),
}


def _build_catalog() -> dict[str, Scenario]:
    out: dict[str, Scenario] = {}
    for ex in VALUES:
        for s in (*_rep_scenarios(ex), *_border(ex, *_BORDERS[ex])):
            out[s.id] = s
    for s in _special():
        out[s.id] = s
    return out


SCENARIOS: dict[str, Scenario] = _build_catalog()


def get_scenario(scenario_id: str) -> Scenario:
    try:
        return SCENARIOS[scenario_id]
    except KeyError:
        raise ConfigurationError(
            f"неизвестный сценарий: {scenario_id}", user_message=f"Сценарий «{scenario_id}» не найден."
        ) from None


def scenarios_for(exercise_id: str) -> list[Scenario]:
    return [s for s in SCENARIOS.values() if s.exercise_id == exercise_id]


# --- Генерация кадров ---------------------------------------------------------------------------


def _place(joints: Joints, anchor: str) -> Joints:
    """Перенос фигуры в кадр: стопы на линии пола, по горизонтали — по центру габарита покоя."""
    aspect = FRAME_W / FRAME_H
    shift = {"side": 0.5, "front": 0.5, "prone": 0.72, "supine": 0.3}[anchor]
    return {p: (shift + x * SCALE / aspect, GROUND + y * SCALE) for p, (x, y) in joints.items()}


_ANCHOR = {"push_up": "prone", "plank": "prone", "glute_bridge": "supine"}


def pose_at(sc: Scenario, t: float) -> Joints:
    """Идеальная поза (без шума) в нормализованных координатах кадра."""
    source = sc.exercise_id if sc.view == "native" else sc.view
    kind = KINDS[source]
    state = _sample(sc, kind.rest, t)
    return _place(kind.build(state), _ANCHOR.get(source, "side"))


def frame_times(sc: Scenario) -> list[float]:
    rng = np.random.default_rng(sc.seed)
    times: list[float] = []
    t, step = 0.0, 1.0 / sc.fps
    while t <= sc.duration:
        if not any(a <= t < b for a, b in sc.skip):
            times.append(round(t, 6))
        t += step * (1.0 + (rng.uniform(-sc.fps_jitter, sc.fps_jitter) if sc.fps_jitter else 0.0))
    return times


def generate(sc: Scenario) -> Iterator[PoseFrame]:
    """Последовательность PoseFrame. Одинаковый сценарий всегда даёт одинаковые числа."""
    rng = np.random.default_rng(sc.seed + 1)
    source = sc.exercise_id if sc.view == "native" else sc.view
    far = KINDS[source].far_visibility
    for t in frame_times(sc):
        if any(a <= t < b for a, b in sc.lost):
            yield PoseFrame(t, {}, FRAME_W, FRAME_H, "synthetic")
            continue
        dim = {name.upper() for a, b, names in sc.hidden if a <= t < b for name in names}
        landmarks: dict[LM, Landmark] = {}
        for point, (x, y) in pose_at(sc, t).items():
            nx, ny = rng.normal(0.0, sc.noise, 2) if sc.noise else (0.0, 0.0)
            vis = 0.95 * (far if is_right(point) else 1.0)
            if any(point.name.endswith(f"_{name}") for name in dim):
                vis = 0.15
            landmarks[point] = Landmark(x + nx * FRAME_H / FRAME_W, y + ny, None, vis, 0.99)
        yield PoseFrame(t, landmarks, FRAME_W, FRAME_H, "synthetic")


def ground_truth(sc: Scenario) -> GroundTruthAnnotation:
    """Эталон сценария известен по построению; автор разметки — генератор, а не человек."""
    intervals: list[GroundTruthInterval] = []
    clock = sc.lead
    if sc.exercise_id != "plank":
        incomplete_edge = sc.expected.incomplete > 0
        for i, m in enumerate(sc.moves, 1):
            end = clock + m.down + m.hold + m.up
            if m.peak != KINDS[sc.exercise_id].rest and not incomplete_edge:
                intervals.append(GroundTruthInterval(kind="repetition", label=str(i), start=clock, end=end))
            clock = end + m.pause
    return GroundTruthAnnotation(
        source_id=f"synthetic:{sc.id}",
        source_label=sc.title,
        exercise_id=sc.exercise_id,
        annotator=f"генератор сценариев {sc.generator_version}",
        repetition_count=sc.expected.completed,
        intervals=intervals if sc.expected.interrupted == 0 else [],
        comment="Эталон построен программно по параметрам синтетического сценария.",
    )
