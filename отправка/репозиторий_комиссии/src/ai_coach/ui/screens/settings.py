"""Настройки. Каждое поле сразу сохраняется и читается соответствующим компонентом."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QStackedWidget,
    QWidget,
)

from ai_coach.domain.enums import FilterKind
from ai_coach.domain.errors import AICoachError
from ai_coach.domain.models import AIProviderKind, UserProfile
from ai_coach.infrastructure.fileio import atomic_write
from ai_coach.infrastructure.logging import setup_logging
from ai_coach.ui import voice
from ai_coach.ui.components.basic import (
    Card,
    ConfirmationDialog,
    Notice,
    StatusIndicator,
    button,
    combo,
    hbox,
    label,
    no_wheel,
    scroll,
    vbox,
    wrap,
)
from ai_coach.ui.i18n import LANGUAGES, camera_name, tr
from ai_coach.ui.screens.base import Screen
from ai_coach.ui.theme import px
from ai_coach.ui.workers import Task
from ai_coach.vision.detectors import movenet_available
from ai_coach.vision.models import MODELS, ModelState
from ai_coach.vision.sources import CameraSource

SECTIONS = (
    ("appearance", "Внешний вид и язык"),
    ("profiles", "Профили"),
    ("camera", "Камера"),
    ("models", "Модели"),
    ("analysis", "Анализ"),
    ("notifications", "Подсказки и голос"),
    ("ai", "Языковая модель"),
    ("privacy", "Приватность"),
    ("storage", "Хранилище"),
)
RESOLUTIONS = ((640, 480), (1280, 720), (1920, 1080))


class SettingsSection(Card):
    """Группа настроек: подпись слева, элемент справа."""

    def row(self, title: str, control: QWidget, note: str = "") -> None:
        text = vbox(label(title, wrap_text=True), spacing=2)
        if note:
            text.addWidget(label(note, "small", wrap_text=True))
        line = hbox(text, control, spacing=20)
        line.setStretch(0, 1)
        line.setAlignment(control, Qt.AlignmentFlag.AlignVCenter)
        if not control.accessibleName():
            control.setAccessibleName(title)
        self.add(line)


class SettingsScreen(Screen):
    title = "Настройки"
    scrollable = False

    def build(self) -> None:
        self.nav = QListWidget()
        self.nav.setFixedWidth(px(220))
        self.nav.setAccessibleName(tr("Разделы настроек"))
        self.stack = QStackedWidget()
        for _key, title in SECTIONS:
            item = QListWidgetItem(tr(title))
            item.setSizeHint(QSize(0, px(38)))
            self.nav.addItem(item)
            self.stack.addWidget(QWidget())
        self.nav.currentRowChanged.connect(self._open)
        self.nav.setFixedHeight(px(38) * len(SECTIONS) + px(12))
        row = hbox(vbox(self.nav, None), self.stack, spacing=18)
        row.setStretch(1, 1)
        self.body.addLayout(row, 1)

    def enter(self, section: str = "", **_: Any) -> None:
        keys = [k for k, _t in SECTIONS]
        index = keys.index(section) if section in keys else max(0, self.nav.currentRow())
        self.nav.setCurrentRow(index)
        self._open(index)

    def _open(self, index: int) -> None:
        if index < 0:
            return
        old = self.stack.widget(index)
        if old is None:
            return
        key = SECTIONS[index][0]
        box = vbox(spacing=14, margins=(0, 0, 12, 0))
        getattr(self, f"_{key}")(box)
        box.addStretch(1)
        inner = wrap(box)
        inner.setMaximumWidth(px(780))  # уже окна с полосой прокрутки: ширина не прыгает между разделами
        area = scroll(inner)
        self.stack.insertWidget(index, area)
        self.stack.removeWidget(old)
        old.deleteLater()
        self.stack.setCurrentIndex(index)

    def reopen(self) -> None:
        self._open(self.nav.currentRow())

    @property
    def s(self) -> Any:
        return self.services.settings.current

    def set(self, **changes: Any) -> bool:
        try:
            self.services.settings.update(**changes)
        except AICoachError as exc:
            self.show_error(exc)
            return False
        return True

    # --- Элементы ---
    def _check(self, field: str, after: Callable[[], Any] | None = None) -> QCheckBox:
        c = QCheckBox()
        c.setChecked(bool(getattr(self.s, field)))

        def changed(on: bool) -> None:
            self.set(**{field: on})
            if after:
                after()

        c.toggled.connect(changed)
        return c

    def _number(self, field: str, lo: float, hi: float, step: float, suffix: str = "") -> QWidget:
        value = getattr(self.s, field)
        box: Any
        if isinstance(value, int):
            box = no_wheel(QSpinBox())
            lo, hi, step = int(lo), int(hi), int(step)
        else:
            box = no_wheel(QDoubleSpinBox())
            box.setDecimals(2 if step < 0.1 else 1)
        box.setRange(lo, hi)
        box.setSingleStep(step)
        box.setValue(value)
        box.setSuffix(suffix)
        box.setKeyboardTracking(False)
        box.setMinimumWidth(px(120))
        box.valueChanged.connect(lambda v: self.set(**{field: v}))
        assert isinstance(box, QWidget)
        return box

    def _choice(self, field: str, items: list[tuple[str, Any]], after: Callable[[], Any] | None = None) -> Any:
        c = combo(items, getattr(self.s, field))

        def changed(_i: int) -> None:
            if self.set(**{field: c.currentData()}) and after:
                after()

        c.currentIndexChanged.connect(changed)
        c.setMinimumWidth(px(180))
        return c

    # --- Разделы ---
    def _appearance(self, box: Any) -> None:
        card = SettingsSection(title=tr("Внешний вид и язык"))
        rebuild = self.window_.rebuild_later
        card.row(tr("Язык"), self._choice("language", [(v, k) for k, v in LANGUAGES.items()], rebuild))
        card.row(tr("Тема"), self._choice("theme", [(tr("Тёмная"), "dark"), (tr("Светлая"), "light")], rebuild))
        scales = [(f"{v:.0%}", v) for v in (0.8, 0.9, 1.0, 1.15, 1.3, 1.45, 1.6)]
        card.row(
            tr("Масштаб интерфейса"),
            self._choice("ui_scale", scales, rebuild),
            tr("Увеличивает текст, кнопки и отступы."),
        )
        box.addWidget(card)

    def _profiles(self, box: Any) -> None:
        repo = self.services.repo
        card = SettingsSection(title=tr("Профили"))
        card.add(
            label(tr("Профиль разделяет историю нескольких людей на одном компьютере."), "muted", wrap_text=True)
        )
        profiles = repo.profiles()
        active = self.s.active_profile_id
        for p in profiles:
            use = button(tr("Используется") if p.id == active else tr("Выбрать"), lambda x=p: self._use_profile(x))
            use.setEnabled(p.id != active)
            line = hbox(
                label(p.name, "h3"),
                None,
                use,
                button(tr("Переименовать"), lambda x=p: self._rename_profile(x)),
                button(tr("Удалить"), lambda x=p: self._delete_profile(x), role="danger"),
            )
            card.add(line)
        card.add(hbox(button(tr("Добавить профиль"), self._add_profile, ico="add"), None))
        box.addWidget(card)
        current = self.services.active_profile()
        if current is None:
            return
        goal = SettingsSection(title=tr("Цель"))
        field = QLineEdit(current.goal)
        field.setMaxLength(400)
        field.setPlaceholderText(tr("Например: регулярно заниматься три раза в неделю"))
        field.setAccessibleName(tr("Цель"))
        share = QCheckBox(tr("Передавать цель помощнику"))
        share.setChecked(current.share_goal_with_ai)

        def save() -> None:
            repo.save_profile(
                current.model_copy(update={"goal": field.text().strip(), "share_goal_with_ai": share.isChecked()})
            )
            self.toast("ok", tr("Цель сохранена."))

        goal.add(field)
        goal.add(share)
        goal.add(hbox(button(tr("Сохранить"), save), None))
        box.addWidget(goal)

    def _use_profile(self, p: UserProfile) -> None:
        self.set(active_profile_id=p.id)
        self.reopen()

    def _add_profile(self) -> None:
        name, ok = QInputDialog.getText(self, tr("Новый профиль"), tr("Имя"))
        if ok and name.strip():
            p = UserProfile(name=name.strip()[:60])
            self.services.repo.save_profile(p)
            self._use_profile(p)

    def _rename_profile(self, p: UserProfile) -> None:
        name, ok = QInputDialog.getText(self, tr("Переименовать"), tr("Имя"), text=p.name)
        if ok and name.strip():
            self.services.repo.save_profile(p.model_copy(update={"name": name.strip()[:60]}))
            self.reopen()

    def _delete_profile(self, p: UserProfile) -> None:
        if len(self.services.repo.profiles()) == 1:
            self.toast("warning", tr("Нельзя удалить единственный профиль."))
            return
        if ConfirmationDialog.ask(
            self,
            tr("Удалить профиль?"),
            f"{p.name}. {tr('Сеансы останутся в истории без профиля.')}",
            tr("Удалить"),
        ):
            self.services.repo.delete_profile(p.id)
            if self.s.active_profile_id == p.id:
                self.set(active_profile_id=self.services.repo.profiles()[0].id)
            self.reopen()

    def _camera(self, box: Any) -> None:
        card = SettingsSection(title=tr("Камера"))
        self.camera_box = combo([(camera_name(self.s.camera_index), self.s.camera_index)], name=tr("Камера"))
        self.camera_box.currentIndexChanged.connect(self._pick_camera)
        card.row(tr("Устройство"), self.camera_box)
        size = combo([(f"{w} × {h}", (w, h)) for w, h in RESOLUTIONS], (self.s.camera_width, self.s.camera_height))
        size.currentIndexChanged.connect(
            lambda _i: self.set(camera_width=size.currentData()[0], camera_height=size.currentData()[1])
        )
        card.row(tr("Разрешение"), size, tr("Камера может выбрать ближайшее поддерживаемое."))
        card.row(tr("Зеркальное изображение"), self._check("camera_mirror"))
        self.camera_state = StatusIndicator("info", tr("Нажмите «Найти камеры», чтобы проверить подключение."))
        card.add(self.camera_state)
        card.add(hbox(button(tr("Найти камеры"), self.find_cameras, ico="search"), None))
        box.addWidget(card)

    def _pick_camera(self) -> None:
        index = self.camera_box.currentData()
        if index is not None:
            self.set(camera_index=index)

    def find_cameras(self) -> None:
        self.camera_state.set("info", tr("Ищу камеры…"))
        state, box = self.camera_state, self.camera_box

        def found(cameras: list[int]) -> None:
            if state is not self.camera_state:
                return
            if not cameras:
                state.set("warning", tr("Камеры не найдены. Проверьте подключение и разрешения системы."))
                return
            current = self.s.camera_index
            box.blockSignals(True)
            box.clear()
            for c in cameras:
                box.addItem(camera_name(c), c)
            box.setCurrentIndex(cameras.index(current) if current in cameras else 0)
            box.blockSignals(False)
            self._pick_camera()
            state.set("ok", f"{tr('Найдено камер')}: {len(cameras)}")

        self.run_task(lambda _t: CameraSource.discover(), done=found)

    def _models(self, box: Any) -> None:
        models = self.services.models
        for spec in MODELS.values():
            state = models.state(spec.id)
            selected = self.s.model.variant == spec.id
            card = SettingsSection(title=spec.title)
            kind = "ok" if state is ModelState.READY else "warning" if state is ModelState.MISSING else "error"
            card.add(StatusIndicator(kind, f"{tr(state.label)}{'. ' + tr('Используется') if selected else ''}"))
            card.add(
                label(
                    f"{spec.version} · {spec.size / 1e6:.1f} {tr('МБ')} · {spec.keypoints} {tr('точек')} · {tr('лицензия')} {spec.license}",
                    "small",
                )
            )
            runtime = spec.detector != "movenet" or movenet_available()
            if not runtime:
                card.add(
                    label(
                        tr("Нужно дополнение ai-edge-litert. Модель предназначена для сравнения."),
                        "small",
                        wrap_text=True,
                    )
                )
            row = hbox(spacing=8)
            if state is ModelState.READY:
                if not selected and runtime:
                    row.addWidget(button(tr("Использовать"), lambda m=spec.id: self._use_model(m), role="primary"))
                row.addWidget(button(tr("Удалить файл"), lambda m=spec.id: self._remove_model(m)))
            else:
                row.addWidget(
                    button(tr("Загрузить"), lambda m=spec.id: self.download(m), role="primary", ico="download")
                )
            row.addWidget(
                button(tr("Описание"), lambda u=spec.homepage: QDesktopServices.openUrl(QUrl(u)), role="link")
            )
            row.addStretch(1)
            card.add(row)
            box.addWidget(card)
        box.addWidget(
            label(
                tr(
                    "Файлы загружаются с официальных адресов только по нажатию кнопки. Целостность проверяется по SHA-256."
                ),
                "muted",
                wrap_text=True,
            )
        )

    def _use_model(self, model_id: str) -> None:
        detector = MODELS[model_id].detector
        self.set(model=self.s.model.model_copy(update={"variant": model_id, "detector": detector}))
        self.reopen()

    def _remove_model(self, model_id: str) -> None:
        if ConfirmationDialog.ask(
            self, tr("Удалить файл модели?"), tr("Его можно будет загрузить снова."), tr("Удалить")
        ):
            self.services.models.remove(model_id)
            self.reopen()

    def download(self, model_id: str) -> Task:
        models = self.services.models
        task: Task

        def work(t: Task) -> str:
            size = MODELS[model_id].size
            models.download(
                model_id,
                progress=lambda done, _total: t.report(tr("Загрузка модели"), done / size),
                cancelled=t.is_cancelled,
            )
            return model_id

        dialog = self.window_.progress_dialog(tr("Загрузка модели"), lambda: task.cancel())

        def finish(*_: Any) -> None:
            dialog.close()
            self.reopen()

        def fail(error: AICoachError) -> None:
            finish()
            self.show_error(error)

        task = self.run_task(work, done=finish, failed=fail, cancelled=finish, progress=dialog.loading.progress)
        dialog.show()
        return task

    def _analysis(self, box: Any) -> None:
        card = SettingsSection(title=tr("Анализ"))
        card.row(
            tr("Сглаживание координат"),
            self._choice("filter_kind", [(tr(f.label), f) for f in FilterKind]),
            tr("Сильное сглаживание убирает дрожание, но добавляет задержку."),
        )
        card.row(
            tr("Минимальная уверенность точки"),
            self._number("min_landmark_confidence", 0.1, 0.95, 0.05),
            tr("Точки с меньшей уверенностью в измерениях не участвуют."),
        )
        model = self.s.model
        for field, title in (
            ("min_detection_confidence", tr("Порог обнаружения человека")),
            ("min_presence_confidence", tr("Порог присутствия человека")),
            ("min_tracking_confidence", tr("Порог отслеживания")),
        ):
            spin = no_wheel(QDoubleSpinBox())
            spin.setRange(0.1, 0.95)
            spin.setSingleStep(0.05)
            spin.setValue(getattr(model, field))
            spin.setKeyboardTracking(False)
            spin.setMinimumWidth(px(120))
            spin.valueChanged.connect(
                lambda v, f=field: self.set(model=self.s.model.model_copy(update={f: round(v, 2)}))
            )
            card.row(title, spin, "MediaPipe")
        card.row(tr("Обратный отсчёт перед подходом"), self._number("countdown_seconds", 0, 15, 1, f" {tr('с')}"))
        card.row(tr("Показывать скелет во время тренировки"), self._check("show_skeleton"))
        box.addWidget(card)
        box.addWidget(
            Notice(
                "info",
                tr("Пороги отдельных упражнений настраиваются в их карточках."),
                tr("Упражнения"),
                lambda: self.go("exercises"),
            )
        )

    def _notifications(self, box: Any) -> None:
        card = SettingsSection(title=tr("Подсказки и голос"))
        card.row(
            tr("Наименьший промежуток между подсказками"),
            self._number("feedback_interval_s", 1, 30, 0.5, f" {tr('с')}"),
        )
        card.row(tr("Не повторять ту же подсказку"), self._number("feedback_repeat_s", 2, 120, 1.0, f" {tr('с')}"))
        toggle = self._check("voice_enabled")
        toggle.setEnabled(voice.available())
        card.row(
            tr("Голосовые подсказки"),
            toggle,
            tr("Используется синтезатор речи вашей системы, без интернета.")
            if voice.available()
            else tr("Синтезатор речи в системе не найден."),
        )
        speaker = voice.Voice(self)
        test = button(tr("Проверить голос"), lambda: speaker.say(tr("Голосовые подсказки работают")), ico="volume")
        test.setEnabled(voice.available())
        card.add(hbox(test, None))
        box.addWidget(card)

    def _ai(self, box: Any) -> None:
        card = SettingsSection(title=tr("Языковая модель"))
        card.row(
            tr("Использовать языковую модель"),
            self._check("ai_enabled", self.reopen),
            tr("Когда выключено, отвечает локальный помощник на правилах."),
        )
        kinds = [
            (tr("Локальные правила"), AIProviderKind.RULES),
            ("Ollama", AIProviderKind.OLLAMA),
            ("Mistral API", AIProviderKind.MISTRAL),
            (tr("OpenAI и совместимые"), AIProviderKind.OPENAI),
        ]
        if self.s.ai_enabled:
            card.row(tr("Провайдер"), self._choice("ai_provider", kinds, self.reopen))
        box.addWidget(card)
        kind = self.s.ai_provider
        if not self.s.ai_enabled or kind is AIProviderKind.RULES:
            return
        detail = SettingsSection(title=tr("Подключение"))
        if kind is not AIProviderKind.OLLAMA:
            detail.add(
                Notice(
                    "warning",
                    tr(
                        "Вопросы и сводка измерений будут отправляться внешнему сервису. Видео и изображения не передаются."
                    ),
                )
            )
        model = QLineEdit(self.s.ai_model)
        model.setPlaceholderText({"ollama": "llama3.2", "mistral": "mistral-small-latest"}.get(kind.value, "gpt-…"))
        model.setMinimumWidth(px(260))
        model.editingFinished.connect(lambda: self.set(ai_model=model.text().strip()))
        detail.row(tr("Модель"), model)
        if kind is not AIProviderKind.MISTRAL:
            url = QLineEdit(self.s.ai_base_url)
            url.setPlaceholderText(
                "http://127.0.0.1:11434" if kind is AIProviderKind.OLLAMA else "https://api.openai.com/v1"
            )
            url.setMinimumWidth(px(260))
            url.editingFinished.connect(lambda: self.set(ai_base_url=url.text().strip()))
            detail.row(tr("Адрес"), url, tr("Пустое поле означает стандартный адрес."))
        detail.row(tr("Время ожидания"), self._number("ai_timeout_s", 3, 300, 5.0, f" {tr('с')}"))
        if kind is not AIProviderKind.OLLAMA:
            self._key_row(detail, kind)
        self.ai_state = StatusIndicator("info", tr("Связь не проверялась."))
        detail.add(self.ai_state)
        detail.add(hbox(button(tr("Проверить связь"), self.check_ai, ico="pulse"), None))
        box.addWidget(detail)

    def _key_row(self, card: SettingsSection, kind: AIProviderKind) -> None:
        secrets = self.services.secrets
        source = secrets.source(kind.value)
        text = {
            None: tr("Ключ не задан."),
            "environment": tr("Ключ взят из переменной окружения."),
        }.get(source, tr("Ключ сохранён в системном хранилище."))
        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)
        field.setPlaceholderText(tr("Новый ключ"))
        field.setMinimumWidth(px(260))

        def save() -> None:
            value = field.text().strip()
            field.clear()
            if value:
                try:
                    secrets.set(kind.value, value)
                except AICoachError as exc:
                    self.show_error(exc)
                    return
                self.reopen()

        def forget() -> None:
            try:
                secrets.delete(kind.value)
            except AICoachError as exc:
                self.show_error(exc)
                return
            self.reopen()

        card.row(tr("Ключ доступа"), field, text)
        row = hbox(None, button(tr("Сохранить ключ"), save))
        if source == "keyring":
            row.addWidget(button(tr("Удалить ключ"), forget, role="danger"))
        card.add(row)

    def check_ai(self) -> None:
        state = self.ai_state
        state.set("info", tr("Проверяю связь…"))
        coach = self.services.coach

        def show(result: Any) -> None:
            if state is self.ai_state:
                state.set("ok" if result.ok else "error", tr(result.message))

        self.run_task(lambda _t: coach.check(), done=show)

    def _privacy(self, box: Any) -> None:
        card = SettingsSection(title=tr("Приватность"))
        for text in (
            tr("Видео и кадры камеры обрабатываются на этом компьютере и по сети не передаются."),
            tr("Телеметрии нет. В сеть приложение обращается только за моделью и к выбранному AI-провайдеру."),
        ):
            card.add(label(f"• {text}", wrap_text=True))
        card.row(
            tr("Разрешить запись видео тренировки"),
            self._check("allow_video_recording"),
            tr("Появится переключатель на экране тренировки. Файлы хранятся только на этом компьютере."),
        )
        card.row(
            tr("Передавать помощнику историю сеансов"),
            self._check("ai_share_history"),
            tr("Последние двадцать сеансов: упражнение, повторения, отклонения."),
        )
        box.addWidget(card)

    def _storage(self, box: Any) -> None:
        stats = self.services.repo.storage_stats()
        card = SettingsSection(title=tr("Хранилище"))
        card.add(
            label(
                f"{tr('Сеансов')}: {stats['sessions']}. {tr('База данных')}: {stats['database_bytes'] / 1e6:.1f} {tr('МБ')}. "
                f"{tr('Подробных рядов')}: {stats['series']} ({stats['series_bytes'] / 1e6:.1f} {tr('МБ')}).",
                wrap_text=True,
            )
        )
        card.add(label(str(self.services.paths.root), "small", wrap_text=True, selectable=True))
        card.row(
            tr("Сохранять подробные ряды поз"),
            self._check("save_pose_series"),
            tr("Нужны для графиков в отчёте. Изображения в них не входят."),
        )
        card.row(
            tr("Срок хранения рядов"),
            self._number("series_retention_days", 1, 3650, 1, f" {tr('дн.')}"),
            tr("Старые ряды удаляются при запуске. Итоги сеансов остаются."),
        )
        card.add(
            hbox(
                button(tr("Открыть папку"), self._open_folder, ico="folder"),
                button(tr("Выгрузить все данные"), self._export_all, ico="download"),
                None,
            )
        )
        box.addWidget(card)
        backup = SettingsSection(title=tr("Резервная копия"))
        backup.add(
            hbox(
                button(tr("Создать копию"), self.make_backup, ico="copy"),
                button(tr("Восстановить из копии"), self._restore, ico="refresh"),
                None,
            )
        )
        box.addWidget(backup)
        danger = SettingsSection(title=tr("Удаление"))
        danger.add(
            hbox(
                button(tr("Удалить всю историю"), self._wipe, role="danger", ico="trash"),
                button(tr("Сбросить настройки"), self._reset_settings, role="danger"),
                None,
            )
        )
        box.addWidget(danger)
        log = SettingsSection(title=tr("Журнал"))
        levels = [(tr("Подробный"), "DEBUG"), (tr("Обычный"), "INFO"), (tr("Только предупреждения"), "WARNING")]
        log.row(
            tr("Подробность журнала"),
            self._choice("log_level", levels, lambda: setup_logging(self.services.paths.logs, self.s.log_level)),
        )
        box.addWidget(log)

    def _open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.services.paths.root)))

    def _export_all(self) -> None:
        path, _f = QFileDialog.getSaveFileName(
            self, tr("Выгрузить все данные"), str(self.services.paths.exports / "ai-coach-data.json"), "*.json"
        )
        if not path:
            return
        repo = self.services.repo
        self.run_task(
            lambda _t: atomic_write(Path(path), json.dumps(repo.export_all(), ensure_ascii=False, indent=2)),
            done=lambda p: self.toast("ok", f"{tr('Файл сохранён')}: {Path(p).name}"),
        )

    def make_backup(self) -> None:
        target = self.services.paths.backups / f"ai-coach-{datetime.now():%Y%m%d-%H%M%S}.db"
        db = self.services.db
        self.run_task(
            lambda _t: db.backup(target), done=lambda p: self.toast("ok", f"{tr('Копия создана')}: {Path(p).name}")
        )

    def _restore(self) -> None:
        path, _f = QFileDialog.getOpenFileName(
            self, tr("Восстановить из копии"), str(self.services.paths.backups), "*.db"
        )
        if not path or not ConfirmationDialog.ask(
            self,
            tr("Восстановить базу?"),
            tr("Текущие данные заменятся данными копии. Перед этим текущая база сохранится рядом."),
            tr("Восстановить"),
        ):
            return
        try:
            self.services.db.restore(Path(path))
        except AICoachError as exc:
            self.show_error(exc)
            return
        profiles = self.services.repo.profiles()
        if self.services.active_profile() is None and profiles:
            self.set(active_profile_id=profiles[0].id)
        self.toast("ok", tr("База восстановлена."))
        self.reopen()

    def _wipe(self) -> None:
        if ConfirmationDialog.ask(
            self,
            tr("Удалить всю историю?"),
            tr(
                "Будут удалены все сеансы и тренировки всех профилей. Программы и настройки останутся. Отменить это нельзя."
            ),
            tr("Удалить всё"),
        ):
            n = self.services.repo.delete_history()
            self.toast("ok", f"{tr('Удалено сеансов')}: {n}")
            self.reopen()

    def _reset_settings(self) -> None:
        if ConfirmationDialog.ask(
            self,
            tr("Сбросить настройки?"),
            tr("Вернутся стандартные значения. История, программы и ключи останутся."),
            tr("Сбросить"),
        ):
            self.services.settings.reset()
            self.window_.rebuild_later()
