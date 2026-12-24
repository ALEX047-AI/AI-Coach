"""Диагностика: проверки окружения и отчёт для поддержки."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

from ai_coach.app.doctor import Check, CheckState, run_checks
from ai_coach.research.environment import environment
from ai_coach.ui.components.basic import Card, LoadingState, StatusIndicator, button, clear, hbox, label, vbox
from ai_coach.ui.i18n import tr
from ai_coach.ui.screens.base import Screen

STATE = {
    CheckState.OK: "ok",
    CheckState.WARNING: "warning",
    CheckState.ERROR: "error",
    CheckState.SKIPPED: "idle",
}


class DiagnosticsScreen(Screen):
    title = "Диагностика"
    subtitle = "Проверка библиотек, модели, камеры, базы и помощника."

    def build(self) -> None:
        self.checks: list[Check] = []
        self.slot = vbox(spacing=12)
        self.add(
            hbox(
                button(tr("Проверить снова"), self.run, role="primary", ico="refresh"),
                button(tr("Скопировать отчёт"), self.copy, ico="copy"),
                button(tr("Открыть папку журналов"), self._logs, ico="folder"),
                None,
            ),
            self.slot,
            None,
        )
        self._running = False

    def enter(self, **_: Any) -> None:
        self.run()

    def run(self) -> None:
        if self._running:
            return
        self._running = True
        clear(self.slot)
        loading = LoadingState(tr("Проверяю окружение"))
        self.slot.addWidget(loading)
        services = self.services
        self.run_task(lambda _t: run_checks(services, ai=True), done=self._show, failed=self._fail)

    def _fail(self, error: Any) -> None:
        self._running = False
        clear(self.slot)
        self.show_error(error)

    def _show(self, checks: list[Check]) -> None:
        self._running = False
        self.checks = checks
        clear(self.slot)
        for c in checks:
            card = Card(StatusIndicator(STATE[c.state], f"{tr(c.name)}: {tr(c.detail)}"))
            if c.action:
                card.add(label(tr(c.action), "muted", wrap_text=True))
            self.slot.addWidget(card)
        env = environment()
        info = Card(title=tr("Окружение"))
        info.add(
            label(
                f"AI-Coach {env['ai_coach']} · Python {env['python']} · {env['os']}\n{env['cpu']} · "
                f"{env['cpu_count']} {tr('потоков')} · {env['memory_gb']} {tr('ГБ')}",
                wrap_text=True,
                selectable=True,
            )
        )
        packages = ", ".join(f"{k} {v or '—'}" for k, v in env["packages"].items())
        info.add(label(packages, "small", wrap_text=True, selectable=True))
        self.slot.addWidget(info)

    def report(self) -> str:
        """Текст без имён, путей и ключей."""
        data = {
            "environment": environment(),
            "checks": [{"name": c.name, "state": c.state.value, "detail": c.detail} for c in self.checks],
        }
        return json.dumps(data, ensure_ascii=False, indent=2)

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.report())
        self.toast("ok", tr("Отчёт скопирован. Личных данных в нём нет."))

    def _logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.services.paths.logs)))
