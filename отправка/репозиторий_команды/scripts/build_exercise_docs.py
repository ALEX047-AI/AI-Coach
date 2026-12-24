"""Создаёт docs/EXERCISE_LIBRARY.md из определений в коде.

Запуск: python scripts/build_exercise_docs.py [--check]. С --check файл не меняется, а расхождение — ошибка.
"""

from __future__ import annotations

import sys
from pathlib import Path

from ai_coach.biomechanics.measurements import measurement_label
from ai_coach.domain.enums import ExerciseKind
from ai_coach.exercises.library import EXERCISES
from ai_coach.feedback.catalog import TEMPLATES
from ai_coach.synthetic.scenarios import scenarios_for

TARGET = Path(__file__).resolve().parents[1] / "docs" / "EXERCISE_LIBRARY.md"
HEAD = """# Библиотека упражнений

Файл создан из кода командой `python scripts/build_exercise_docs.py`, вручную его не меняют. Тест сверяет его с кодом.

Пороги — инженерные параметры прототипа. Это не спортивные и не медицинские нормативы. Каждый порог можно изменить
в карточке упражнения, границы указаны в таблицах.
"""


def build() -> str:
    parts = [HEAD, "| Упражнение | Идентификатор | Вид | Ракурс |", "| --- | --- | --- | --- |"]
    for ex in EXERCISES.values():
        kind = "удержание" if ex.kind is ExerciseKind.HOLD else "повторения"
        views = ", ".join(v.label for v in ex.views)
        parts.append(f"| {ex.name} | `{ex.id}` | {kind} | {views} |")
    for ex in EXERCISES.values():
        names = ", ".join(f"{measurement_label(n).lower()} (`{n}`)" for n in ex.measurements)
        parts += [
            f"\n## {ex.name}\n",
            ex.description,
            f"\nСигнал автомата: {measurement_label(ex.primary).lower()} (`{ex.primary}`). "
            f"Измерения отчёта: {names}.",
            "\n**Подготовка.** " + " ".join(ex.preparation),
            "\n| Порог | Имя | По умолчанию | Допустимо |",
            "| --- | --- | --- | --- |",
        ]
        parts += [
            f"| {p.label} | `{p.name}` | {p.default:g} {p.unit.label} | {p.minimum:g}…{p.maximum:g} |".replace(
                "  |", " |"
            )
            for p in ex.parameters
        ]
        parts += ["\n| Событие | Что означает |", "| --- | --- |"]
        parts += [f"| `{r.code}` | {TEMPLATES[r.code].text} |" for r in ex.rules]
        parts.append("\n**Ограничения.** " + " ".join(ex.limitations))
        scenarios = ", ".join(f"`{s.id}`" for s in scenarios_for(ex.id))
        parts.append(f"\n**Проверочные сценарии.** {scenarios}.")
    return "\n".join(parts) + "\n"


def main() -> int:
    text = build()
    if "--check" in sys.argv:
        same = TARGET.exists() and TARGET.read_text(encoding="utf-8") == text
        print("Совпадает" if same else "docs/EXERCISE_LIBRARY.md устарел: python scripts/build_exercise_docs.py")
        return 0 if same else 1
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
