"""Библиотека из двенадцати упражнений.

Все пороги собраны в ``ParamSpec`` этого файла. Это инженерные параметры прототипа, а не
медицинские или спортивные нормативы; их можно менять в настройках и исследовательских профилях.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ai_coach.domain.enums import ExerciseKind, Side, Unit, ViewAngle
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.motion import MotionSample
from ai_coach.exercises.definition import (
    Channel,
    ExerciseDefinition,
    Params,
    ParamSpec,
    Requirement,
)
from ai_coach.exercises.fsm import (
    CycleStateMachine,
    CycleThresholds,
    HoldStateMachine,
    HoldThresholds,
    Signal,
)
from ai_coach.exercises.rules import (
    AlternationRule,
    AmplitudeRule,
    CoordinationRule,
    SustainedRangeRule,
    SymmetryRule,
    TempoRule,
)

SIDE_VIEWS = (ViewAngle.SIDE, ViewAngle.OBLIQUE)
FRONT_VIEWS = (ViewAngle.FRONT, ViewAngle.OBLIQUE)

COMMON_LIMITS = (
    "Углы измеряются в плоскости кадра: при повороте тела к камере они искажаются.",
    "Пороги — инженерные параметры прототипа, а не нормативы.",
)


def _timing(min_rep: float = 0.5) -> tuple[ParamSpec, ...]:
    return (
        ParamSpec("confirm_s", "Подтверждение смены фазы", 0.06, 0.0, 0.5, Unit.SECOND),
        ParamSpec("min_rep_s", "Минимальная длительность повторения", min_rep, 0.1, 5.0, Unit.SECOND),
        ParamSpec("lost_timeout", "Допустимая потеря наблюдения", 0.6, 0.1, 5.0, Unit.SECOND),
    )


def _cycle(
    rest: tuple[float, float, float],
    leave: tuple[float, float, float],
    count: tuple[float, float, float],
    peak_exit: tuple[float, float, float],
    unit: Unit = Unit.DEGREE,
) -> tuple[ParamSpec, ...]:
    return (
        ParamSpec("rest", "Исходное положение", *rest, unit),
        ParamSpec("leave", "Начало движения", *leave, unit),
        ParamSpec("count", "Порог засчитывания", *count, unit),
        ParamSpec("peak_exit", "Выход из крайней точки", *peak_exit, unit),
    )


def _cycle_machine(unit: Unit = Unit.DEGREE) -> Callable[[Params, str], CycleStateMachine]:
    def build(p: Params, channel: str) -> CycleStateMachine:
        return CycleStateMachine(
            CycleThresholds(
                rest=p["rest"],
                leave=p["leave"],
                count=p["count"],
                peak_exit=p["peak_exit"],
                confirm_s=p["confirm_s"],
                min_rep_s=p["min_rep_s"],
                lost_timeout=p["lost_timeout"],
            ),
            channel=channel,
            unit=unit,
        )

    return build


@dataclass(frozen=True, slots=True)
class MeasureSignal:
    """Сигнал — одно измерение; недостоверное измерение сигнала не даёт."""

    name: str

    def __call__(self, sample: MotionSample, _params: Params) -> Signal | None:
        m = sample.values.get(self.name)
        if m is None or not m.usable or m.value is None:
            return None
        return Signal.single(m.value, m.confidence, m.side)


def _single(name: str) -> tuple[Channel, ...]:
    return (Channel("main", MeasureSignal(name)),)


def _two_sided(name: str) -> tuple[Channel, ...]:
    return (
        Channel("left", MeasureSignal(f"{name}_left"), Side.LEFT),
        Channel("right", MeasureSignal(f"{name}_right"), Side.RIGHT),
    )


def _tempo(default: float = 0.4) -> tuple[ParamSpec, ...]:
    return (ParamSpec("min_inbound_s", "Минимальное время возврата", default, 0.0, 5.0, Unit.SECOND),)


SQUAT = ExerciseDefinition(
    id="squat",
    name="Приседания",
    category="Ноги",
    description="Сгибание ног до заданной глубины и возвращение в положение стоя.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "hip", "knee", "ankle")),
    parameters=(
        *_cycle((160, 140, 178), (150, 120, 175), (115, 60, 140), (122, 65, 150)),
        ParamSpec("target", "Рекомендуемая глубина (угол колена)", 100, 50, 130),
        ParamSpec("max_torso", "Наибольший наклон корпуса", 55, 20, 85),
        *_tempo(),
        *_timing(),
    ),
    channels=_single("knee"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("SQUAT_SHALLOW", "target", "Глубина меньше рекомендуемой"),
        SustainedRangeRule(
            "SQUAT_TORSO_LEAN",
            "torso_inclination",
            "Корпус наклонён сильнее заданного",
            max_param="max_torso",
        ),
        TempoRule("SQUAT_FAST_UP", "min_inbound_s", "Подъём быстрее заданного темпа"),
    ),
    measurements=("knee", "hip", "torso_inclination"),
    primary="knee",
    preparation=(
        "Поставьте камеру сбоку на уровне пояса, на расстоянии 2–3 метра.",
        "В кадр должны попадать плечи, таз, колени и стопы.",
        "Начните из положения стоя и задержитесь на полсекунды.",
    ),
    limitations=(*COMMON_LIMITS, "Дальняя от камеры нога закрыта, анализируется ближняя."),
)

PUSH_UP = ExerciseDefinition(
    id="push_up",
    name="Отжимания",
    category="Грудь и руки",
    description="Сгибание рук в упоре лёжа с контролем линии корпуса.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "elbow", "wrist", "hip", "ankle")),
    parameters=(
        *_cycle((150, 130, 175), (140, 115, 170), (105, 50, 130), (112, 55, 140)),
        ParamSpec("target", "Рекомендуемая глубина (угол локтя)", 95, 45, 125),
        ParamSpec("max_hip_drop", "Допустимое провисание таза", -0.07, -0.3, 0.0, Unit.RATIO),
        ParamSpec("max_hip_rise", "Допустимый подъём таза", 0.12, 0.0, 0.5, Unit.RATIO),
        *_tempo(),
        *_timing(),
    ),
    channels=_single("elbow"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("PUSHUP_SHALLOW", "target", "Амплитуда меньше рекомендуемой"),
        SustainedRangeRule(
            "PUSHUP_HIP_SAG",
            "hip_offset",
            "Таз ниже линии плечо—голеностоп",
            min_param="max_hip_drop",
            unit=Unit.RATIO,
        ),
        SustainedRangeRule(
            "PUSHUP_HIP_HIGH",
            "hip_offset",
            "Таз выше линии плечо—голеностоп",
            max_param="max_hip_rise",
            unit=Unit.RATIO,
        ),
        TempoRule("PUSHUP_FAST_UP", "min_inbound_s", "Подъём быстрее заданного темпа"),
    ),
    measurements=("elbow", "body_line", "hip_offset"),
    primary="elbow",
    preparation=(
        "Поставьте камеру сбоку невысоко над полом, на расстоянии 2–3 метра.",
        "Всё тело от головы до стоп должно быть в кадре.",
        "Начните из упора на прямых руках.",
    ),
    limitations=(*COMMON_LIMITS, "Изгиб поясницы по трём точкам не измеряется, виден только сдвиг таза."),
)


def _lead_leg(sample: MotionSample, _params: Params) -> Side:
    """Ведущая нога — у которой голень ближе к вертикали, а бедро ближе к горизонтали (стопа спереди).

    В боковом выпаде у задней ноги колено опущено к полу: ``knee_lift`` у неё меньше.
    """
    left, right = sample.get("knee_lift_left"), sample.get("knee_lift_right")
    if left is None or right is None or abs(left - right) < 0.08:
        return Side.NONE
    return Side.LEFT if left > right else Side.RIGHT


LUNGE = ExerciseDefinition(
    id="lunge",
    name="Выпады",
    category="Ноги",
    description="Шаг со сгибанием обеих ног и возвращение в исходное положение.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "hip", "knee", "ankle")),
    parameters=(
        *_cycle((158, 140, 178), (148, 120, 175), (120, 60, 140), (128, 65, 150)),
        ParamSpec("target", "Рекомендуемая глубина (угол колена)", 105, 50, 130),
        ParamSpec("max_torso", "Наибольший наклон корпуса", 35, 10, 80),
        *_tempo(),
        *_timing(0.6),
    ),
    channels=_single("knee_min"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("LUNGE_SHALLOW", "target", "Глубина меньше рекомендуемой"),
        SustainedRangeRule(
            "LUNGE_TORSO_LEAN",
            "torso_inclination",
            "Корпус наклонён сильнее заданного",
            max_param="max_torso",
        ),
        TempoRule("LUNGE_FAST_UP", "min_inbound_s", "Возврат быстрее заданного темпа"),
    ),
    measurements=("knee_left", "knee_right", "torso_inclination"),
    primary="knee_min",
    preparation=(
        "Поставьте камеру сбоку, чтобы весь шаг помещался в кадр.",
        "Встаньте прямо, стопы вместе.",
        "После каждого выпада возвращайтесь в положение стоя.",
    ),
    limitations=(
        *COMMON_LIMITS,
        "Ведущая нога определяется, только если видны оба колена.",
        "Положение колена относительно носка не оценивается как ошибка.",
    ),
    side_filter=_lead_leg,
)


def _plank_signal(sample: MotionSample, params: Params) -> Signal | None:
    """Линия корпуса; если тело не горизонтально, сигнал уходит в ноль: это не планка."""
    line, tilt = sample.values.get("body_line"), sample.get("torso_inclination")
    if line is None or not line.usable or line.value is None or tilt is None:
        return None
    if tilt < params["min_tilt"]:
        return Signal.single(0.0, line.confidence)
    return Signal.single(line.value, line.confidence)


def _plank_machine(p: Params, channel: str) -> HoldStateMachine:
    return HoldStateMachine(
        HoldThresholds(
            lower=p["break_angle"],
            upper=180.001,
            enter_s=p["enter_s"],
            exit_s=p["exit_s"],
            min_hold_s=p["min_hold_s"],
            lost_timeout=p["lost_timeout"],
        ),
        channel=channel,
    )


PLANK = ExerciseDefinition(
    id="plank",
    name="Планка",
    category="Корпус",
    description="Удержание корпуса на одной линии. Вместо повторений считаются интервалы удержания.",
    kind=ExerciseKind.HOLD,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "hip", "ankle")),
    parameters=(
        ParamSpec("break_angle", "Угол, при котором удержание прерывается", 145, 110, 170),
        ParamSpec("min_tilt", "Наименьший наклон корпуса от вертикали", 45, 30, 85),
        ParamSpec("max_hip_drop", "Допустимое провисание таза", -0.06, -0.3, 0.0, Unit.RATIO),
        ParamSpec("max_hip_rise", "Допустимый подъём таза", 0.10, 0.0, 0.5, Unit.RATIO),
        ParamSpec("enter_s", "Подтверждение начала", 0.5, 0.0, 3.0, Unit.SECOND),
        ParamSpec("exit_s", "Подтверждение прерывания", 0.5, 0.0, 3.0, Unit.SECOND),
        ParamSpec("min_hold_s", "Минимальный засчитанный интервал", 3.0, 0.5, 60.0, Unit.SECOND),
        ParamSpec("lost_timeout", "Допустимая потеря наблюдения", 1.0, 0.1, 5.0, Unit.SECOND),
    ),
    channels=(Channel("main", _plank_signal),),
    machine=_plank_machine,
    rules=(
        SustainedRangeRule(
            "PLANK_HIP_SAG",
            "hip_offset",
            "Таз ниже линии плечо—голеностоп",
            min_param="max_hip_drop",
            sustain_s=1.0,
            unit=Unit.RATIO,
        ),
        SustainedRangeRule(
            "PLANK_HIP_HIGH",
            "hip_offset",
            "Таз выше линии плечо—голеностоп",
            max_param="max_hip_rise",
            sustain_s=1.0,
            unit=Unit.RATIO,
        ),
    ),
    measurements=("body_line", "hip_offset", "torso_inclination"),
    primary="body_line",
    preparation=(
        "Поставьте камеру сбоку невысоко над полом.",
        "Всё тело от плеч до стоп должно быть в кадре.",
        "Примите положение планки: отсчёт начнётся через полсекунды.",
    ),
    limitations=(*COMMON_LIMITS, "Напряжение мышц и прогиб поясницы по видео не определяются."),
)

LATERAL_RAISE = ExerciseDefinition(
    id="lateral_raise",
    name="Подъёмы рук в стороны",
    category="Плечи",
    description="Подъём обеих рук через стороны до уровня плеч.",
    kind=ExerciseKind.REPETITION,
    views=FRONT_VIEWS,
    requirement=Requirement(("hip", "shoulder", "elbow", "wrist"), both=True),
    parameters=(
        *_cycle((28, 5, 45), (35, 10, 55), (62, 40, 100), (57, 30, 95)),
        ParamSpec("target", "Рекомендуемая высота", 78, 45, 110),
        ParamSpec("max_asymmetry", "Допустимая разница сторон", 15, 3, 60),
        *_tempo(),
        *_timing(),
    ),
    channels=_single("upper_arm_mean"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("LATERAL_LOW", "target", "Руки подняты ниже рекомендуемого"),
        SymmetryRule("LATERAL_ASYMMETRY", "upper_arm", "max_asymmetry", "Руки подняты на разную высоту"),
        TempoRule("LATERAL_FAST_DOWN", "min_inbound_s", "Опускание быстрее заданного темпа"),
    ),
    measurements=("upper_arm_left", "upper_arm_right", "upper_arm_asym"),
    primary="upper_arm_mean",
    preparation=(
        "Встаньте лицом к камере на расстоянии 2–3 метра.",
        "Поднятые руки должны полностью помещаться в кадр.",
        "Начните с опущенных рук.",
    ),
    limitations=(*COMMON_LIMITS, "Если руки уходят вперёд, подъём в кадре выглядит меньше."),
)

BICEPS_CURL = ExerciseDefinition(
    id="biceps_curl",
    name="Сгибание рук",
    category="Грудь и руки",
    description="Сгибание рук в локтях. Левая и правая рука анализируются отдельно.",
    kind=ExerciseKind.REPETITION,
    views=(ViewAngle.SIDE, ViewAngle.OBLIQUE, ViewAngle.FRONT),
    requirement=Requirement(("hip", "shoulder", "elbow", "wrist")),
    parameters=(
        *_cycle((145, 120, 175), (133, 105, 170), (75, 35, 100), (85, 40, 115)),
        ParamSpec("target", "Рекомендуемое сгибание (угол локтя)", 60, 25, 95),
        ParamSpec("max_upper_arm", "Наибольшее отведение локтя от корпуса", 35, 10, 90),
        *_tempo(),
        *_timing(),
    ),
    channels=_two_sided("elbow"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("CURL_SHORT", "target", "Сгибание меньше рекомендуемого"),
        SustainedRangeRule(
            "CURL_ELBOW_DRIFT", "upper_arm_max", "Локоть отходит от корпуса", max_param="max_upper_arm"
        ),
        TempoRule("CURL_FAST_DOWN", "min_inbound_s", "Опускание быстрее заданного темпа"),
    ),
    measurements=("elbow_left", "elbow_right", "upper_arm_max"),
    primary="elbow",
    preparation=(
        "Встаньте боком или вполоборота к камере, руки опущены.",
        "Локоть и кисть рабочей руки должны быть видны всё время.",
        "Руки можно сгибать вместе или по очереди.",
    ),
    limitations=(
        *COMMON_LIMITS,
        "При фронтальной съёмке движение направлено к камере и угол локтя занижается.",
        "Одновременное сгибание двух рук считается одним повторением.",
    ),
    merge_sides=True,
)

OVERHEAD_RAISE = ExerciseDefinition(
    id="overhead_raise",
    name="Подъёмы рук вверх",
    category="Плечи",
    description="Подъём обеих рук над головой и возвращение вниз.",
    kind=ExerciseKind.REPETITION,
    views=FRONT_VIEWS,
    requirement=Requirement(("hip", "shoulder", "elbow", "wrist"), both=True),
    parameters=(
        *_cycle((35, 10, 80), (48, 15, 95), (135, 90, 165), (125, 80, 160)),
        ParamSpec("target", "Рекомендуемая высота", 155, 100, 178),
        ParamSpec("max_asymmetry", "Допустимая разница сторон", 18, 3, 60),
        *_tempo(),
        *_timing(),
    ),
    channels=_single("arm_mean"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("OVERHEAD_LOW", "target", "Руки подняты ниже рекомендуемого"),
        SymmetryRule("OVERHEAD_ASYMMETRY", "arm", "max_asymmetry", "Руки подняты на разную высоту"),
        TempoRule("OVERHEAD_FAST_DOWN", "min_inbound_s", "Опускание быстрее заданного темпа"),
    ),
    measurements=("arm_left", "arm_right", "arm_asym"),
    primary="arm_mean",
    preparation=(
        "Встаньте лицом к камере так, чтобы над головой оставалось место для рук.",
        "Начните с опущенных рук.",
    ),
    limitations=(*COMMON_LIMITS, "Положение лопаток и поясницы не определяется."),
)

TORSO_BEND = ExerciseDefinition(
    id="torso_bend",
    name="Наклоны корпуса",
    category="Корпус",
    description="Наклон корпуса вперёд и возвращение в вертикальное положение.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "hip", "knee")),
    parameters=(
        *_cycle((15, 5, 30), (22, 8, 40), (45, 30, 90), (40, 25, 85)),
        ParamSpec("target", "Рекомендуемый наклон", 60, 35, 110),
        ParamSpec("min_knee", "Наименьший угол колена", 140, 90, 175),
        *_tempo(),
        *_timing(0.6),
    ),
    channels=_single("torso_inclination"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("BEND_SHALLOW", "target", "Наклон меньше рекомендуемого"),
        SustainedRangeRule("BEND_KNEES", "knee", "Колени согнуты сильнее заданного", min_param="min_knee"),
        TempoRule("BEND_FAST_UP", "min_inbound_s", "Подъём быстрее заданного темпа"),
    ),
    measurements=("torso_inclination", "hip", "knee"),
    primary="torso_inclination",
    preparation=(
        "Встаньте боком к камере, ноги прямые.",
        "В наклоне голова и плечи должны оставаться в кадре.",
    ),
    limitations=(*COMMON_LIMITS, "Форма спины по точкам плеч и таза не определяется."),
)

KNEE_RAISE = ExerciseDefinition(
    id="knee_raise",
    name="Подъёмы коленей",
    category="Кардио",
    description="Поочерёдный подъём коленей. Каждый подъём считается отдельным повторением.",
    kind=ExerciseKind.REPETITION,
    views=(ViewAngle.SIDE, ViewAngle.OBLIQUE, ViewAngle.FRONT),
    requirement=Requirement(("shoulder", "hip", "knee"), both=True),
    parameters=(
        *_cycle((-0.58, -0.8, -0.35), (-0.48, -0.7, -0.25), (-0.22, -0.45, 0.2), (-0.28, -0.5, 0.15), Unit.RATIO),
        ParamSpec("target", "Рекомендуемая высота колена", -0.08, -0.35, 0.4, Unit.RATIO),
        *_timing(0.25),
    ),
    channels=_two_sided("knee_lift"),
    machine=_cycle_machine(Unit.RATIO),
    rules=(
        AmplitudeRule("KNEE_LOW", "target", "Колено поднято ниже рекомендуемого", Unit.RATIO),
        AlternationRule("KNEE_NO_ALTERNATION", "Подряд поднята одна и та же нога"),
    ),
    measurements=("knee_lift_left", "knee_lift_right"),
    primary="knee_lift_max",
    preparation=(
        "Встаньте так, чтобы были видны таз и оба колена.",
        "Поднимайте колени по очереди, каждый раз ставя стопу на пол.",
    ),
    limitations=(
        *COMMON_LIMITS,
        "Высота колена измеряется в долях длины корпуса, а не в сантиметрах.",
    ),
)


def _jack_signal(sample: MotionSample, params: Params) -> Signal | None:
    """Составной сигнал, проценты: пик требует и рук, и ног; возврат тоже требует обоих."""
    arms, stance = sample.values.get("arm_mean"), sample.values.get("stance")
    if arms is None or stance is None or not (arms.usable and stance.usable):
        return None
    if arms.value is None or stance.value is None:
        return None
    a = (arms.value - params["arms_down"]) / (params["arms_up"] - params["arms_down"]) * 100
    s = (stance.value - params["feet_together"]) / (params["feet_apart"] - params["feet_together"]) * 100
    return Signal(min(a, s), max(a, s), min(arms.confidence, stance.confidence), Side.BOTH)


JUMPING_JACK = ExerciseDefinition(
    id="jumping_jack",
    name="Jumping Jacks",
    category="Кардио",
    description="Прыжки с одновременным разведением ног и подъёмом рук.",
    kind=ExerciseKind.REPETITION,
    views=FRONT_VIEWS,
    requirement=Requirement(("shoulder", "wrist", "hip", "ankle"), both=True),
    parameters=(
        ParamSpec("arms_down", "Руки внизу", 25, 5, 60),
        ParamSpec("arms_up", "Руки вверху", 150, 90, 178),
        ParamSpec("feet_together", "Стопы вместе (в долях корпуса)", 0.35, 0.05, 0.7, Unit.RATIO),
        ParamSpec("feet_apart", "Стопы врозь (в долях корпуса)", 0.95, 0.5, 2.0, Unit.RATIO),
        *_cycle((25, 5, 45), (35, 10, 60), (75, 50, 100), (68, 40, 95), Unit.PERCENT),
        ParamSpec("target", "Рекомендуемая полнота движения", 90, 60, 120, Unit.PERCENT),
        ParamSpec("max_lag", "Допустимое рассогласование рук и ног", 0.2, 0.05, 1.0, Unit.SECOND),
        *_timing(0.35),
    ),
    channels=(Channel("main", _jack_signal, Side.BOTH),),
    machine=_cycle_machine(Unit.PERCENT),
    rules=(
        AmplitudeRule("JACK_SMALL", "target", "Движение неполное", Unit.PERCENT),
        CoordinationRule("JACK_DESYNC", "arm_mean", "stance", "max_lag", "Руки и ноги движутся не вместе"),
    ),
    measurements=("arm_mean", "stance", "arm_asym"),
    primary="arm_mean",
    preparation=(
        "Встаньте лицом к камере; поднятые руки и расставленные ноги должны помещаться в кадр.",
        "Начните в положении стопы вместе, руки внизу.",
    ),
    limitations=(*COMMON_LIMITS, "При частоте ниже 15 кадров в секунду быстрые прыжки могут теряться."),
)

GLUTE_BRIDGE = ExerciseDefinition(
    id="glute_bridge",
    name="Ягодичный мостик",
    category="Ноги",
    description="Подъём таза лёжа на спине с согнутыми коленями.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("shoulder", "hip", "knee")),
    parameters=(
        *_cycle((135, 105, 155), (142, 110, 162), (158, 140, 175), (153, 135, 172)),
        ParamSpec("target", "Рекомендуемый подъём (угол таза)", 168, 145, 179),
        *_tempo(),
        *_timing(),
    ),
    channels=_single("hip"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("BRIDGE_LOW", "target", "Таз поднят ниже рекомендуемого"),
        TempoRule("BRIDGE_FAST_DOWN", "min_inbound_s", "Опускание быстрее заданного темпа"),
    ),
    measurements=("hip", "knee"),
    primary="hip",
    preparation=(
        "Лягте на спину боком к камере, согните колени, стопы на полу.",
        "Камеру поставьте низко, чтобы были видны плечи, таз и колени.",
    ),
    limitations=(*COMMON_LIMITS, "В положении лёжа модель позы ошибается чаще, чем стоя."),
)

CALF_RAISE = ExerciseDefinition(
    id="calf_raise",
    name="Подъёмы на носки",
    category="Ноги",
    description="Подъём пяток над опорой и плавное опускание.",
    kind=ExerciseKind.REPETITION,
    views=SIDE_VIEWS,
    requirement=Requirement(("knee", "ankle", "heel", "foot_index")),
    parameters=(
        *_cycle((14, 0, 25), (17, 3, 30), (24, 10, 50), (21, 8, 45)),
        ParamSpec("target", "Рекомендуемый подъём (наклон стопы)", 30, 12, 60),
        *_tempo(0.3),
        *_timing(0.4),
    ),
    channels=_single("foot_pitch"),
    machine=_cycle_machine(),
    rules=(
        AmplitudeRule("CALF_LOW", "target", "Пятки подняты ниже рекомендуемого"),
        TempoRule("CALF_FAST_DOWN", "min_inbound_s", "Опускание быстрее заданного темпа"),
    ),
    measurements=("foot_pitch", "heel_lift"),
    primary="foot_pitch",
    preparation=(
        "Поставьте камеру сбоку, низко и ближе обычного: стопа должна занимать заметную часть кадра.",
        "Нужна обувь или носки, контрастные к полу.",
        "Начните, стоя на полной стопе.",
    ),
    limitations=(
        *COMMON_LIMITS,
        "Движение маленькое: при низком разрешении оно сравнимо с погрешностью точек стопы.",
        "Модели без точек пятки и носка (MoveNet) для этого упражнения не подходят.",
    ),
)

EXERCISES: dict[str, ExerciseDefinition] = {
    e.id: e
    for e in (
        SQUAT,
        PUSH_UP,
        LUNGE,
        PLANK,
        LATERAL_RAISE,
        BICEPS_CURL,
        OVERHEAD_RAISE,
        TORSO_BEND,
        KNEE_RAISE,
        JUMPING_JACK,
        GLUTE_BRIDGE,
        CALF_RAISE,
    )
}


def get_exercise(exercise_id: str) -> ExerciseDefinition:
    try:
        return EXERCISES[exercise_id]
    except KeyError:
        raise ConfigurationError(
            f"неизвестное упражнение: {exercise_id}",
            user_message=f"Упражнение «{exercise_id}» не найдено.",
            action="Список упражнений: ai-coach exercises list.",
        ) from None
