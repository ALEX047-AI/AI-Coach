"""Локальный помощник на правилах.

Это не языковая модель: он распознаёт тему вопроса по ключевым словам и собирает ответ из измеренных
данных. Интерфейс обязан так его и называть.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterator

from ai_coach.ai.base import Cancelled, ChatMessage, ConnectionStatus
from ai_coach.ai.context import CoachContext
from ai_coach.domain.enums import ExerciseKind, Unit
from ai_coach.domain.models import ExerciseSession, PlanOrigin, WorkoutExercise, WorkoutPlan
from ai_coach.exercises.library import EXERCISES
from ai_coach.feedback.catalog import TEMPLATES
from ai_coach.feedback.engine import format_value
from ai_coach.workouts.plans import BUILTIN_PLANS

_MEDICAL = re.compile(
    r"\b(бол(ь(?!ш)|и|ят|ел)|травм|диагноз|леч(?!ь)|врач|болезн|сустав.{0,12}хрус|pain|injur|doctor)", re.I
)
_TOPICS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("plan", re.compile(r"план|программ|состав|недел|график|plan|schedule", re.I)),
    ("progress", re.compile(r"прогресс|динамик|истори|сравни|стал.{0,8}лучше|progress|history", re.I)),
    (
        "limits",
        re.compile(r"(?<!доста)точн|ограничен|достоверн|довер|погрешн|камер|ракурс|limit|accura|camera", re.I),
    ),
    ("errors", re.compile(r"ошиб|отклонен|техник|исправ|не так|почему|mistake|error|technique", re.I)),
    ("result", re.compile(r"результат|итог|повтор|сеанс|тренировк|сколько|result|session|rep", re.I)),
)


def _amount(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} {few}"
    return f"{n} {many}"


class RuleBasedAssistant:
    name = "rules"
    title = "Локальный помощник на правилах"
    is_language_model = False
    is_external = False

    def __init__(self, context: CoachContext | None = None) -> None:
        self.context = context or CoachContext()

    def check(self) -> ConnectionStatus:
        return ConnectionStatus(True, "Работает на этом компьютере, без сети и языковой модели.")

    def close(self) -> None:
        return None

    def stream(self, messages: list[ChatMessage], *, cancelled: Cancelled | None = None) -> Iterator[str]:
        question = next((m.content for m in reversed(messages) if m.role == "user"), "")
        yield self.answer(question)

    # --- Ответы ---
    def answer(self, question: str) -> str:
        if _MEDICAL.search(question):
            return (
                "Я не могу оценивать боль, травмы и состояние здоровья: приложение видит только положение точек "
                "тела на видео. Если упражнение вызывает боль, остановитесь и обратитесь к врачу."
            )
        exercise = self._mentioned(question)
        topic = next((name for name, pattern in _TOPICS if pattern.search(question)), None)
        if topic == "plan":
            return self._plan_text()
        if topic == "progress":
            return self._progress()
        if exercise is not None and topic in (None, "errors", "limits"):
            return self._exercise(exercise)
        if topic == "limits":
            return self._limits()
        if topic == "errors":
            return self._deviations()
        if topic == "result":
            return self.session_summary()
        return (
            "Я отвечаю по заранее заданным темам: итоги сеанса, отклонения, прогресс, программа занятий, "
            "ограничения измерений, описание упражнения. Спросите, например: «Какие были отклонения?» "
            "Для свободного разговора подключите языковую модель в настройках."
        )

    @staticmethod
    def _mentioned(question: str) -> str | None:
        low = question.lower()
        for ex in EXERCISES.values():
            stem = ex.name.lower().split()[-1 if ex.id == "glute_bridge" else 0][:6]
            if stem in low and stem not in ("подъём", "подъем"):
                return ex.id
        for needle, ex_id in (
            ("стороны", "lateral_raise"),
            ("вверх", "overhead_raise"),
            ("колен", "knee_raise"),
            ("носк", "calf_raise"),
        ):
            if re.search(rf"подъ[её]м.*{needle}", low):
                return ex_id
        return None

    def session_summary(self) -> str:
        s = self.context.session
        if s is None:
            return "Пока нет выбранного сеанса. Проведите тренировку или откройте сеанс из истории."
        ex = EXERCISES.get(s.exercise_id)
        name = ex.name if ex else s.exercise_id
        lines = [f"{name}, {s.origin.label}."]
        if ex is not None and ex.kind is ExerciseKind.HOLD:
            held = sum(r.duration for r in s.reps if r.status == "complete")
            count = _amount(s.completed_reps, "интервал", "интервала", "интервалов")
            lines.append(f"Удержание: {held:.0f} с, {count}.")
        else:
            lines.append(f"Завершено: {_amount(s.completed_reps, 'повторение', 'повторения', 'повторений')}.")
            if s.incomplete_reps:
                lines.append(
                    f"Не завершено: {_amount(s.incomplete_reps, 'движение', 'движения', 'движений')}, "
                    "они не засчитаны."
                )
            lines.extend(self._amplitude(s))
        if s.usable_share is not None:
            lines.append(f"Пригодных кадров: {s.usable_share:.0%}.")
            if s.usable_share < 0.7:
                lines.append("Наблюдение было неполным, поэтому итоги приблизительны. Проверьте свет и ракурс.")
        n = sum(e.category == "deviation" for e in s.events)
        lines.append(f"Зарегистрировано отклонений: {n}." if n else "Отклонений от заданных порогов не найдено.")
        return " ".join(lines)

    @staticmethod
    def _amplitude(s: ExerciseSession) -> list[str]:
        values = [r.amplitude for r in s.reps if r.status == "complete" and r.amplitude is not None]
        if len(values) < 2:
            return []
        unit = Unit(s.reps[0].unit)
        low, high = format_value(min(values), unit), format_value(max(values), unit)
        return [f"Амплитуда завершённых повторений: от {low} до {high}."]

    def _deviations(self) -> str:
        s = self.context.session
        if s is None:
            return "Нет выбранного сеанса, поэтому разбирать нечего."
        counts = Counter(e.code for e in s.events if e.category == "deviation")
        if not counts:
            return (
                "В этом сеансе отклонений от заданных порогов не найдено. Это не означает, что техника "
                "безупречна: приложение проверяет только несколько измеримых признаков."
            )
        lines = ["Что наблюдалось чаще всего:"]
        for code, n in counts.most_common(4):
            tpl = TEMPLATES.get(code)
            if tpl:
                lines.append(f"• {tpl.title} — {_amount(n, 'раз', 'раза', 'раз')}. {tpl.text}")
        return "\n".join(lines)

    def _progress(self) -> str:
        rows = self.context.history
        if not rows:
            return "История помощнику недоступна: она пуста или доступ к ней выключен в «Настройки → Приватность»."
        by_ex: dict[str, list[float]] = defaultdict(list)
        reps: Counter[str] = Counter()
        for r in sorted(rows, key=lambda x: x.started_at):
            reps[r.exercise_id] += r.completed_reps
            if r.mean_amplitude is not None:
                by_ex[r.exercise_id].append(r.mean_amplitude)
        lines = [f"Последних сеансов в разборе: {len(rows)}."]
        for ex_id, total in reps.most_common(4):
            name = EXERCISES[ex_id].name if ex_id in EXERCISES else ex_id
            line = f"• {name}: завершено {total}"
            amps = by_ex.get(ex_id, [])
            if len(amps) >= 2:
                line += f"; средняя амплитуда первого сеанса {amps[0]:.1f}, последнего {amps[-1]:.1f}"
            lines.append(line + ".")
        lines.append("Разница может объясняться ракурсом и настройками анализа, а не только движением.")
        return "\n".join(lines)

    @staticmethod
    def _exercise(ex_id: str) -> str:
        ex = EXERCISES[ex_id]
        prep = " ".join(ex.preparation)
        return f"{ex.name}. {ex.description} {prep} Ограничения: {' '.join(ex.limitations)}"

    def _limits(self) -> str:
        s = self.context.session
        text = (
            "Приложение измеряет углы на плоском изображении с одной камеры. Поворот тела к камере, плохой свет "
            "и закрытые суставы искажают результат. Пороги — инженерные параметры, а не нормативы. Нагрузку, "
            "силу и риск травмы приложение не определяет."
        )
        if s is not None and s.exercise_id in EXERCISES:
            text += " Для этого упражнения: " + " ".join(EXERCISES[s.exercise_id].limitations[2:])
        return text.strip()

    def _plan_text(self) -> str:
        plan = self.suggest_plan()
        items = "; ".join(
            f"{EXERCISES[e.exercise_id].name} {e.sets}×{e.reps if e.reps else f'{e.hold_seconds} с'}"
            for e in plan.exercises
        )
        return (
            f"{plan.title}: {items}. Это общий пример, а не персональная рекомендация. Нажмите "
            "«Предложить программу», чтобы проверить и сохранить его в «Программах»."
        )

    def suggest_plan(self) -> WorkoutPlan:
        """Черновик: упражнения, которые давно не выполнялись, из встроенных примеров."""
        done = Counter(r.exercise_id for r in self.context.history)
        pool: list[WorkoutExercise] = []
        for plan in BUILTIN_PLANS[1:]:
            pool += [e for e in plan.exercises if e.exercise_id not in {p.exercise_id for p in pool}]
        chosen = sorted(pool, key=lambda e: done[e.exercise_id])[:5]
        return WorkoutPlan(
            title="Черновик на основе истории" if done else "Черновик общей программы",
            description="Составлен локальными правилами. Общий пример, а не медицинская рекомендация.",
            origin=PlanOrigin.AI,
            exercises=[e.model_copy() for e in chosen],
        )
