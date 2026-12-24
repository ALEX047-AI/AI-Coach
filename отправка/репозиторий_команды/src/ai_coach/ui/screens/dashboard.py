"""Главная: быстрый старт, итоги недели, последние сеансы, готовность модели и камеры."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from PySide6.QtWidgets import QHBoxLayout

from ai_coach.domain.models import utc_now
from ai_coach.exercises.library import EXERCISES, get_exercise
from ai_coach.storage.repository import SessionFilter
from ai_coach.ui.components.basic import (
    Card,
    DataTable,
    Grid,
    MetricCard,
    Notice,
    button,
    hbox,
    icon_label,
    label,
    vbox,
)
from ai_coach.ui.components.video import ExerciseIllustration
from ai_coach.ui.i18n import duration_text, plural, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.screens.history import SESSION_HEADERS, session_row
from ai_coach.ui.theme import tokens
from ai_coach.vision.models import ModelState


class DashboardScreen(Screen):
    title = "Главная"

    def enter(self, **_: Any) -> None:
        self.reset()
        s = self.services
        profile = s.active_profile()
        name = profile.name if profile and profile.name != "Основной" else ""
        self.title_label.setText(f"{tr('Здравствуйте')}, {name}" if name else tr("Главная"))
        flt = SessionFilter(profile_id=s.settings.current.active_profile_id)
        ready = s.models.state(s.settings.current.model.variant) is ModelState.READY
        if not ready:
            self.add(
                Notice(
                    "warning",
                    tr("Модель распознавания не загружена: камера и видео пока не анализируются."),
                    tr("Загрузить"),
                    lambda: self.go("settings", section="models"),
                )
            )
        rows = s.analytics.sessions(flt)
        last_id = rows[0].exercise_id if rows and rows[0].exercise_id in EXERCISES else "squat"
        ex = get_exercise(last_id)
        hero = Card(role="cardAccent")
        text = vbox(
            label(f"{tr('Продолжить')}: {tr(ex.name)}" if rows else tr("Начните с приседаний"), "h2"),
            label(
                tr(ex.preparation[0])
                if rows
                else tr(
                    "Поставьте камеру сбоку на высоте пояса. Приложение посчитает повторения и покажет отклонения."
                ),
                "muted",
                wrap_text=True,
            ),
            4,
            hbox(
                button(
                    tr("Начать тренировку"), lambda: self.go("live", exercise_id=ex.id), role="primary", ico="play"
                ),
                button(tr("Разобрать видео"), lambda: self.go("motion"), ico="film"),
                None,
            ),
            None,
            spacing=8,
        )
        picture = ExerciseIllustration(ex.id, animated=True, height=150)
        picture.setFixedWidth(picture.minimumWidth() + 60)
        row: QHBoxLayout = hbox(text, picture, spacing=20)
        row.setStretch(0, 1)
        hero.add(row)
        self.add(hero)

        if not rows:
            self.add(
                Card(
                    label(tr("Здесь появятся ваши тренировки"), "h3"),
                    label(
                        tr(
                            "Пока сохранённых тренировок нет. Чтобы посмотреть, как всё работает, запустите демонстрацию."
                        ),
                        "muted",
                        wrap_text=True,
                    ),
                    hbox(
                        button(tr("Показать демонстрацию"), self._demo, ico="play"),
                        button(tr("Открыть программы"), lambda: self.go("workouts"), ico="plan"),
                        button(tr("Библиотека упражнений"), lambda: self.go("exercises"), ico="body"),
                        None,
                    ),
                )
            )
        else:
            week = s.analytics.overview(SessionFilter(since=utc_now() - timedelta(days=7), profile_id=flt.profile_id))
            self.add(label(tr("За последние семь дней"), "h2"))
            share = "—" if week.usable_share is None else f"{week.usable_share:.0%}"
            self.add(
                Grid(
                    [
                        MetricCard(tr("Тренировки"), str(week.workouts)),
                        MetricCard(tr("Время"), duration_text(week.total_seconds)),
                        MetricCard(tr("Повторения"), str(week.completed_reps)),
                        MetricCard(tr("Пригодные кадры"), share),
                    ],
                    min_width=170,
                    max_columns=4,
                )
            )
            self.add(
                hbox(
                    label(tr("Последние сеансы"), "h2"),
                    None,
                    button(tr("Вся история"), lambda: self.go("history"), role="link"),
                )
            )
            table = DataTable([tr(h) for h in SESSION_HEADERS], stretch=1)
            last = rows[:5]
            table.set_rows([session_row(r) for r in last])
            table.fit_height()
            table.activatedRow.connect(lambda i: self.go("report", session_id=last[i].id))
            self.add(table)
        camera = tr("Модель готова") if ready else tr("Модель не загружена")
        stats = s.repo.storage_stats()
        self.add(
            hbox(
                icon_label("check" if ready else "warning", tokens().sport if ready else tokens().warning),
                label(camera, "muted"),
                label(f"{tr('В истории')}: {plural(stats['sessions'], 'сеанс', 'сеанса', 'сеансов')}", "muted"),
                button(tr("Диагностика"), lambda: self.go("diagnostics"), role="link"),
                None,
                spacing=12,
            )
        )
        self.add(None)

    def _demo(self) -> None:
        self.window_.open_demo()
