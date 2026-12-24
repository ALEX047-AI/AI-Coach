"""Первое знакомство: возможности и границы, язык и тема, модель, камера."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from ai_coach.ui.components.basic import (
    Card,
    LoadingState,
    StatusIndicator,
    button,
    clear,
    combo,
    hbox,
    label,
    vbox,
)
from ai_coach.ui.components.video import ExerciseIllustration
from ai_coach.ui.i18n import LANGUAGES, tr
from ai_coach.ui.icons import logo_pixmap
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px
from ai_coach.vision.models import MODELS, ModelState
from ai_coach.vision.sources import CameraSource

if TYPE_CHECKING:
    from ai_coach.ui.main_window import MainWindow


class OnboardingScreen(Screen):
    def __init__(self, window: MainWindow, finish: Callable[[str], None], step: int = 0) -> None:
        self._finish = finish
        self.step = step
        super().__init__(window)

    def build(self) -> None:
        self.title_label.hide()
        self.steps = (self._welcome, self._look, self._model, self._camera)
        self.slot = vbox(spacing=16)
        holder = QWidget()
        holder.setObjectName("content")
        holder.setLayout(self.slot)
        holder.setMaximumWidth(px(760))
        holder.setMinimumWidth(px(560))
        self.body.addStretch(1)
        self.body.addWidget(holder, 0, Qt.AlignmentFlag.AlignHCenter)
        self.body.addStretch(2)
        self._show()

    def _show(self) -> None:
        clear(self.slot)
        self.steps[self.step]()
        last = self.step == len(self.steps) - 1
        row = hbox(label(f"{tr('Шаг')} {self.step + 1} {tr('из')} {len(self.steps)}", "muted"), None, spacing=8)
        if self.step:
            row.addWidget(button(tr("Назад"), lambda: self._move(-1)))
        if not last:
            row.addWidget(button(tr("Пропустить"), lambda: self._finish("dashboard")))
            self.next = button(tr("Дальше"), lambda: self._move(1), role="primary")
            row.addWidget(self.next)
        else:
            row.addWidget(button(tr("Посмотреть демонстрацию"), lambda: self._finish("live")))
            row.addWidget(button(tr("Готово"), lambda: self._finish("dashboard"), role="primary"))
        self.slot.addLayout(row)

    def _move(self, delta: int) -> None:
        self.step += delta
        self._show()

    def _head(self, title: str, text: str) -> None:
        self.slot.addWidget(label(title, "title", wrap_text=True))
        self.slot.addWidget(label(text, "muted", wrap_text=True))

    def _welcome(self) -> None:
        logo = label()
        logo.setPixmap(logo_pixmap(px(64)))
        self.slot.addWidget(logo)
        self._head(
            tr("Добро пожаловать в AI-Coach"),
            tr(
                "Приложение смотрит на движение через камеру, считает повторения и показывает отклонения от выбранных порогов."
            ),
        )
        figures = hbox(
            *[ExerciseIllustration(x, animated=True, height=120) for x in ("squat", "lateral_raise", "push_up")]
        )
        self.slot.addLayout(figures)
        card = Card(title=tr("Что важно знать"))
        for text in (
            tr("Видео обрабатывается на этом компьютере и никуда не отправляется."),
            tr("Это учебный инженерный инструмент, а не врач и не тренер. При боли прекратите упражнение."),
        ):
            card.add(label(f"• {text}", wrap_text=True))
        self.slot.addWidget(card)

    def _look(self) -> None:
        self._head(tr("Язык и внешний вид"), tr("Изменить выбор можно в настройках."))
        s = self.services.settings
        language = combo([(v, k) for k, v in LANGUAGES.items()], s.current.language, name=tr("Язык"))
        theme = combo([(tr("Тёмная"), "dark"), (tr("Светлая"), "light")], s.current.theme, name=tr("Тема"))
        language.currentIndexChanged.connect(lambda _i: self._change(language=language.currentData()))
        theme.currentIndexChanged.connect(lambda _i: self._change(theme=theme.currentData()))
        self.slot.addWidget(Card(hbox(label(tr("Язык")), None, language), hbox(label(tr("Тема")), None, theme)))

    def _change(self, **values: Any) -> None:
        self.services.settings.update(**values)
        self.window_.rebuild_later(onboarding_step=self.step)

    def _model(self) -> None:
        spec = MODELS[self.services.settings.current.model.variant]
        ready = self.services.models.state(spec.id) is ModelState.READY
        self._head(
            tr("Модель распознавания"),
            tr("Чтобы находить тело в кадре, нужен файл модели. Он загружается один раз с сервера Google."),
        )
        card = Card(title=spec.title)
        card.add(
            StatusIndicator(
                "ok" if ready else "warning",
                tr("Модель загружена и проверена.")
                if ready
                else f"{tr('Не загружена')}, {spec.size / 1e6:.1f} {tr('МБ')}",
            )
        )
        if not ready:
            card.add(
                hbox(button(tr("Загрузить"), lambda: self._download(spec.id), role="primary", ico="download"), None)
            )
            card.add(label(tr("Без модели доступны демонстрация, программы и история."), "small", wrap_text=True))
        self.slot.addWidget(card)

    def _download(self, model_id: str) -> None:
        clear(self.slot)
        models = self.services.models
        loading = LoadingState(tr("Загрузка модели"), lambda: task.cancel())
        self.slot.addWidget(loading)

        def failed(error: Any) -> None:
            self.show_error(error)
            self._show()

        task = self.run_task(
            lambda t: models.download(
                model_id,
                progress=lambda n, total: t.report(tr("Загрузка модели"), n / total),
                cancelled=t.is_cancelled,
            ),
            done=lambda _r: self._show(),
            failed=failed,
            cancelled=self._show,
            progress=loading.progress,
        )

    def _camera(self) -> None:
        self._head(
            tr("Камера"),
            tr("Поставьте её неподвижно на высоте пояса так, чтобы тело помещалось в кадр целиком."),
        )
        state = StatusIndicator("info", tr("Проверка включит камеру на секунду."))

        def show(cameras: list[int]) -> None:
            if cameras:
                self.services.settings.update(camera_index=cameras[0])
                state.set("ok", f"{tr('Найдено камер')}: {len(cameras)}")
            else:
                state.set("warning", tr("Камеры не найдены. Можно разбирать видеофайлы и смотреть демонстрацию."))

        def check() -> None:
            state.set("info", tr("Ищу камеры…"))
            self.run_task(lambda _t: CameraSource.discover(), done=show)

        self.slot.addWidget(Card(state, hbox(button(tr("Проверить камеру"), check, ico="camera"), None)))
