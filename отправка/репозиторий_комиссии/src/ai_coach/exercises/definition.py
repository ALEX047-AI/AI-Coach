"""Описание упражнения: метаданные, параметры, сигналы автомата и правила."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ai_coach.domain.enums import ExerciseKind, Side, Unit, ViewAngle
from ai_coach.domain.errors import ConfigurationError
from ai_coach.domain.models import ExerciseConfiguration
from ai_coach.domain.motion import MotionSample
from ai_coach.exercises.fsm import CycleStateMachine, HoldStateMachine, Signal

if TYPE_CHECKING:
    from ai_coach.exercises.rules import Rule

CONFIG_VERSION = 1
"""Версия набора порогов. Увеличивается при изменении стандартных значений или их смысла."""

Params = Mapping[str, float]
SignalFn = Callable[[MotionSample, Params], Signal | None]
MachineFactory = Callable[[Params, str], CycleStateMachine | HoldStateMachine]


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """Настраиваемый порог: значение по умолчанию, допустимый диапазон, единица."""

    name: str
    label: str
    default: float
    minimum: float
    maximum: float
    unit: Unit = Unit.DEGREE

    def validate(self, value: float) -> float:
        if not math.isfinite(value) or not self.minimum <= value <= self.maximum:
            raise ConfigurationError(
                f"параметр {self.name}={value} вне диапазона {self.minimum}..{self.maximum}",
                user_message=f"«{self.label}»: допустимо от {self.minimum:g} до {self.maximum:g}.",
            )
        return float(value)


@dataclass(frozen=True, slots=True)
class Requirement:
    """Какие суставы должны быть видны. ``both`` — с обеих сторон, иначе достаточно одной."""

    joints: tuple[str, ...]
    both: bool = False


@dataclass(frozen=True, slots=True)
class Channel:
    """Источник сигнала для одного автомата. У сгибаний рук и подъёмов коленей их два."""

    name: str
    signal: SignalFn
    side: Side = Side.NONE


@dataclass(frozen=True)
class ExerciseDefinition:
    id: str
    name: str
    category: str
    description: str
    kind: ExerciseKind
    views: tuple[ViewAngle, ...]
    requirement: Requirement
    parameters: tuple[ParamSpec, ...]
    channels: tuple[Channel, ...]
    machine: MachineFactory
    rules: tuple[Rule, ...]
    measurements: tuple[str, ...]
    primary: str
    preparation: tuple[str, ...]
    limitations: tuple[str, ...]
    merge_sides: bool = False
    """Одновременные повторения левой и правой стороны считать одним."""
    side_filter: Callable[[MotionSample, Params], Side] | None = field(default=None)
    """Определение ведущей стороны повторения (выпады)."""

    @property
    def recommended_view(self) -> ViewAngle:
        return self.views[0]

    def parameter(self, name: str) -> ParamSpec:
        for p in self.parameters:
            if p.name == name:
                return p
        raise ConfigurationError(f"у упражнения {self.id} нет параметра {name}")

    def resolve(self, config: ExerciseConfiguration | None = None) -> ResolvedConfig:
        """Стандартные значения + проверенные пользовательские отличия."""
        values = {p.name: p.default for p in self.parameters}
        profile = "default"
        if config is not None:
            if config.exercise_id != self.id:
                raise ConfigurationError(f"конфигурация {config.exercise_id} применена к {self.id}")
            profile = config.profile
            for name, value in config.overrides.items():
                values[name] = self.parameter(name).validate(value)
        for channel in self.channels:
            self.machine(values, channel.name)  # проверка совместимости порогов между собой
        return ResolvedConfig(self.id, profile, values)


@dataclass(frozen=True)
class ResolvedConfig:
    """Полный набор порогов сессии. Хеш позволяет заметить сравнение разных конфигураций."""

    exercise_id: str
    profile: str
    values: Mapping[str, float]
    version: int = CONFIG_VERSION

    @property
    def hash(self) -> str:
        payload = json.dumps(
            {"id": self.exercise_id, "v": self.version, "p": dict(sorted(self.values.items()))},
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode()).hexdigest()[:12]
