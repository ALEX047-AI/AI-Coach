"""Библиотека упражнений и карточка упражнения с настройкой порогов."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout, QLineEdit, QToolButton

from ai_coach.domain.enums import ExerciseKind, Unit
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import ExerciseConfiguration
from ai_coach.exercises.definition import ExerciseDefinition
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.feedback.catalog import event_title
from ai_coach.ui.components.basic import (
    Card,
    ClickCard,
    Disclosure,
    EmptyState,
    Grid,
    Notice,
    button,
    clear,
    combo,
    hbox,
    label,
    no_wheel,
    vbox,
    wrap,
)
from ai_coach.ui.components.video import ExerciseIllustration
from ai_coach.ui.i18n import tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px


class ExerciseCard(ClickCard):
    """Карточка библиотеки: схема, название, категория и ракурс."""

    def __init__(self, ex: ExerciseDefinition) -> None:
        super().__init__(
            ExerciseIllustration(ex.id),
            label(tr(ex.name), "h3", wrap_text=True),
            label(f"{tr(ex.category)} · {tr('ракурс')}: {tr(ex.recommended_view.label)}", "small", wrap_text=True),
            name=tr(ex.name),
        )


class ExercisesScreen(Screen):
    title = "Упражнения"
    subtitle = "Двенадцать упражнений с настраиваемыми порогами. Откройте карточку, чтобы увидеть, что измеряется."

    def build(self) -> None:
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Найти упражнение"))
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(tr("Найти упражнение"))
        for b in self.search.findChildren(QToolButton):
            b.setAccessibleName(tr("Очистить поиск"))
        self.search.setFixedWidth(px(300))
        self.search.textChanged.connect(lambda _t: self._render())
        categories = sorted({e.category for e in EXERCISES.values()})
        self.category = combo([(tr("Все категории"), None), *((tr(c), c) for c in categories)], name=tr("Категория"))
        self.category.currentIndexChanged.connect(lambda _i: self._render())
        self.add(hbox(self.search, self.category, None, spacing=10))
        self.found = vbox(spacing=0)
        self.add(self.found, None)
        self._render()

    def _render(self) -> None:
        clear(self.found)
        text, cat = self.search.text().strip().casefold(), self.category.currentData()
        rows = [
            e
            for e in EXERCISES.values()
            if (not text or text in tr(e.name).casefold() or text in tr(e.description).casefold())
            and (cat is None or e.category == cat)
        ]
        if not rows:
            self.found.addWidget(
                EmptyState("search", tr("Ничего не найдено"), tr("Измените запрос или выберите другую категорию."))
            )
            return
        cards = []
        for e in rows:
            card = ExerciseCard(e)
            card.clicked.connect(lambda ex=e.id: self.go("exercise", exercise_id=ex))
            cards.append(card)
        self.found.addWidget(Grid(cards, min_width=210, max_columns=4))


class ExerciseScreen(Screen):
    title = "Упражнение"

    def enter(self, exercise_id: str = "squat", opened: bool = False, **_: Any) -> None:
        ex = get_exercise(exercise_id)
        self.exercise = ex
        self.reset()
        self.title_label.setText(tr(ex.name))
        self.subtitle_label.setText(tr(ex.description))
        self.subtitle_label.show()
        kind = tr("Удержание на время") if ex.kind is ExerciseKind.HOLD else tr("Подсчёт повторений")
        start = hbox(
            button(tr("Тренироваться"), lambda: self.go("live", exercise_id=ex.id), role="primary", ico="play"),
            button(tr("Разобрать видео"), lambda: self.go("motion", exercise_id=ex.id), ico="film"),
            button(tr("Все упражнения"), lambda: self.go("exercises"), ico="back"),
            None,
        )
        self.add(start)
        facts = vbox(
            label(f"{tr(ex.category)} · {kind}", "muted"),
            label(f"{tr('Рекомендуемый ракурс')}: {tr(ex.recommended_view.label)}", "muted"),
            6,
            label(tr("Подготовка"), "h3"),
            *[label(f"{i}. {tr(x)}", wrap_text=True) for i, x in enumerate(ex.preparation, 1)],
            None,
            spacing=6,
        )
        row = hbox(ExerciseIllustration(ex.id, animated=True, height=210), wrap(facts), spacing=24)
        row.setStretch(0, 2)
        row.setStretch(1, 3)
        top = Card(row)
        self.add(top)
        checks = Card(title=tr("Что проверяется"))
        for r in ex.rules:
            checks.add(label(f"• {tr(event_title(r.code))}", wrap_text=True))
        limits = Card(title=tr("Чего приложение не определяет"))
        for x in ex.limitations:
            limits.add(label(f"• {tr(x)}", "muted", wrap_text=True))
        for c in (checks, limits):
            c.add(None)
        self.add(Grid([checks, limits], min_width=340, max_columns=2))
        self._thresholds(ex, opened=opened)
        self.add(None)

    def _thresholds(self, ex: ExerciseDefinition, *, opened: bool) -> None:
        self.fields: dict[str, QDoubleSpinBox] = {}
        config = self.services.exercise_config(ex)
        card = Card()
        card.add(
            label(
                tr(
                    "Это инженерные параметры, а не спортивные или медицинские нормативы. Новые значения действуют со следующего сеанса."
                ),
                "muted",
                wrap_text=True,
            )
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(px(16))
        grid.setVerticalSpacing(px(8))
        for i, p in enumerate(ex.parameters):
            box = no_wheel(QDoubleSpinBox())
            ratio = p.unit in (Unit.RATIO, Unit.SECOND)
            box.setDecimals(2 if ratio else 0)
            box.setSingleStep(0.05 if ratio else 1)
            box.setRange(p.minimum, p.maximum)
            box.setValue(config.values[p.name])
            box.setSuffix(f" {tr(p.unit.label)}" if p.unit.label else "")
            box.setAccessibleName(tr(p.label))
            box.setToolTip(
                f"{tr('Стандартное значение')}: {p.default:g}. {tr('Допустимо')}: {p.minimum:g} … {p.maximum:g}"
            )
            box.setFixedWidth(px(130))
            self.fields[p.name] = box
            col = (i % 2) * 2
            grid.addWidget(label(tr(p.label), wrap_text=True), i // 2, col)
            grid.addWidget(box, i // 2, col + 1, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        card.add(grid)
        self.config_message = vbox(spacing=0)
        card.add(self.config_message)
        card.add(
            hbox(
                button(tr("Сохранить пороги"), self.save_thresholds, role="primary"),
                button(tr("Вернуть стандартные"), self.reset_thresholds),
                None,
                label(f"{tr('Конфигурация')} {config.hash}", "small"),
            )
        )
        changed = any(abs(config.values[p.name] - p.default) > 1e-9 for p in ex.parameters)
        title = tr("Дополнительно: пороги счёта (изменены)") if changed else tr("Дополнительно: пороги счёта")
        self.advanced = Disclosure(title, card, opened=opened)
        self.add(self.advanced)

    def save_thresholds(self) -> None:
        ex = self.exercise
        changed = {
            p.name: self.fields[p.name].value()
            for p in ex.parameters
            if abs(self.fields[p.name].value() - p.default) > 1e-9
        }
        config = ExerciseConfiguration(exercise_id=ex.id, overrides=changed)
        try:
            ex.resolve(config)
            self.services.repo.save_config(config)
        except AICoachError as exc:
            clear(self.config_message)
            self.config_message.addWidget(Notice("error", tr(exc.user_message)))
            return
        self.enter(ex.id, opened=True)
        self.toast("ok", tr("Пороги сохранены."))

    def reset_thresholds(self) -> None:
        self.services.repo.delete_config(self.exercise.id)
        self.enter(self.exercise.id, opened=True)
        self.toast("ok", tr("Восстановлены стандартные пороги."))
