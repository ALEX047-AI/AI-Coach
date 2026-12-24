"""Контекст для помощника.

Передаётся только то, что перечислено здесь явно. Изображения, видео, пути к файлам, имя профиля,
идентификаторы и заметки в контекст не входят ни при каких настройках.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ai_coach.biomechanics.measurements import measurement_label
from ai_coach.domain.models import ExerciseSession, SessionSummary, UserProfile
from ai_coach.exercises.library import EXERCISES
from ai_coach.feedback.catalog import TEMPLATES

MAX_HISTORY = 20


@dataclass(frozen=True, slots=True)
class CoachContext:
    session: ExerciseSession | None = None
    history: tuple[SessionSummary, ...] = field(default=())
    goal: str = ""


def build_context(
    session: ExerciseSession | None,
    history: list[SessionSummary],
    profile: UserProfile | None,
    *,
    share_history: bool,
) -> CoachContext:
    """История и цель попадают в контекст только с явного разрешения пользователя."""
    goal = profile.goal if profile is not None and profile.share_goal_with_ai else ""
    return CoachContext(session, tuple(history[:MAX_HISTORY]) if share_history else (), goal)


def _num(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def session_facts(s: ExerciseSession) -> dict[str, Any]:
    exercise = EXERCISES.get(s.exercise_id)
    counts = Counter(e.code for e in s.events if e.category == "deviation")
    facts: dict[str, Any] = {
        "упражнение": exercise.name if exercise else s.exercise_id,
        "данные": s.origin.label,
        "длительность_с": _num(s.duration_s),
        "завершено": s.completed_reps,
        "не_завершено": s.incomplete_reps,
        "доля_пригодных_кадров": _num(s.usable_share, 2),
        "повторения": [
            {
                "номер": r.index,
                "статус": r.status,
                "сторона": r.side,
                "крайнее_значение": _num(r.peak_value, 2),
                "амплитуда": _num(r.amplitude, 2),
                "единица": r.unit,
                "длительность_с": _num(r.duration, 2),
            }
            for r in s.reps[:30]
        ],
        "отклонения": [
            {"код": code, "описание": TEMPLATES[code].title if code in TEMPLATES else code, "раз": n}
            for code, n in counts.most_common()
        ],
        "измерения": [
            {
                "название": measurement_label(a.name),
                "единица": a.unit,
                "минимум": _num(a.minimum, 2),
                "максимум": _num(a.maximum, 2),
            }
            for a in s.aggregates
        ],
    }
    if exercise is not None:
        facts["ограничения_измерений"] = list(exercise.limitations)
    return facts


def history_facts(rows: tuple[SessionSummary, ...]) -> list[dict[str, Any]]:
    return [
        {
            "дата": r.started_at.astimezone().date().isoformat(),
            "упражнение": EXERCISES[r.exercise_id].name if r.exercise_id in EXERCISES else r.exercise_id,
            "завершено": r.completed_reps,
            "не_завершено": r.incomplete_reps,
            "отклонений": r.deviations,
            "средняя_амплитуда": _num(r.mean_amplitude),
        }
        for r in rows
    ]


def context_json(ctx: CoachContext) -> str:
    """Ровно тот текст с данными, который уйдёт провайдеру. Показывается пользователю."""
    data: dict[str, Any] = {}
    if ctx.session is not None:
        data["сеанс"] = session_facts(ctx.session)
    if ctx.history:
        data["история"] = history_facts(ctx.history)
    if ctx.goal:
        data["цель_пользователя"] = ctx.goal
    return json.dumps(data, ensure_ascii=False, indent=1)
