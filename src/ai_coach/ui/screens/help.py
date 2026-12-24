"""Справка и сведения о программе."""

from __future__ import annotations

from ai_coach import __version__
from ai_coach.ui.components.basic import Card, Grid, button, hbox, label, vbox
from ai_coach.ui.i18n import tr
from ai_coach.ui.icons import logo_pixmap
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px

STEPS = (
    "Поставьте камеру неподвижно на высоте пояса, в двух-трёх метрах от себя.",
    "Проверьте, что в кадре видно всё тело, а фон не сливается с одеждой.",
    "Выберите упражнение и посмотрите рекомендуемый ракурс в карточке.",
    "Нажмите «Начать», займите место и дождитесь конца отсчёта.",
    "После подхода откройте отчёт: там графики, повторения и отклонения.",
)
LIMITS = (
    "Приложение не ставит диагнозов и не оценивает риск травмы. При боли прекратите занятие и обратитесь к врачу.",
    "Одна камера видит плоское изображение. Движения к камере и от неё измеряются хуже.",
    "Пороги упражнений являются инженерными параметрами, а не нормативами.",
    "При плохом освещении, свободной одежде и перекрытии суставов подсчёт может ошибаться.",
)
KEYS = (
    ("Ctrl+1 … Ctrl+9", "Переход по разделам"),
    ("F1", "Справка"),
    ("Пробел", "Воспроизведение в разборе видео"),
    (", и .", "Предыдущий и следующий кадр"),
    ("Tab", "Следующий элемент"),
)
PARTS = (
    ("Python, NumPy, OpenCV", "PSF, BSD, Apache-2.0"),
    ("MediaPipe, Pose Landmarker, MoveNet", "Apache-2.0"),
    ("Qt, PySide6", "LGPL-3.0"),
    ("pyqtgraph, Pydantic, HTTPX", "MIT, BSD"),
    ("Inter", "SIL OFL 1.1"),
)


class HelpScreen(Screen):
    title = "Справка"

    def build(self) -> None:
        start = Card(title=tr("Как начать"))
        for i, text in enumerate(STEPS, 1):
            start.add(label(f"{i}. {tr(text)}", wrap_text=True))
        limits = Card(title=tr("Что важно помнить"))
        for text in LIMITS:
            limits.add(label(f"• {tr(text)}", wrap_text=True))
        keys = Card(title=tr("Клавиши"))
        for combo_, text in KEYS:
            row = hbox(label(tr(combo_), "h3"), label(tr(text), "muted"), None, spacing=12)
            keys.add(row)
        about = Card(title=tr("О программе"))
        logo = label()
        logo.setPixmap(logo_pixmap(px(56)))
        titles = vbox(
            label(f"AI-Coach {__version__}", "h2"),
            label(tr("Команда: Сухарев Александр Алексеевич, Платонов Артём Ильич"), "muted"),
            spacing=2,
        )
        about.add(hbox(logo, titles, None, spacing=14))
        about.add(label(tr("Компоненты сторонних авторов"), "h3"))
        for name, licence in PARTS:
            about.add(label(f"{name}: {licence}", "small", wrap_text=True))
        for c in (start, limits, keys, about):
            c.add(None)
        self.add(Grid([start, limits, keys, about], min_width=380, max_columns=2))
        self.add(
            hbox(
                button(tr("Пройти знакомство ещё раз"), lambda: self.window_.show_onboarding(), ico="refresh"),
                button(tr("Диагностика"), lambda: self.go("diagnostics"), ico="pulse"),
                None,
            ),
            None,
        )
