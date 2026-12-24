"""Локальные голосовые подсказки средствами операционной системы. В сеть ничего не передаётся.

Windows — синтезатор SAPI через PowerShell, Linux — spd-say или espeak-ng, если они установлены.
"""

from __future__ import annotations

import shutil
import sys

from PySide6.QtCore import QObject, QProcess

from ai_coach.infrastructure.logging import get_logger
from ai_coach.ui.i18n import language

log = get_logger("voice")

_SAPI = (
    "[Console]::InputEncoding=[Text.Encoding]::UTF8;$t=[Console]::In.ReadToEnd();"
    "Add-Type -AssemblyName System.Speech;$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$v=$s.GetInstalledVoices()|?{$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq '%s'}|select -First 1;"
    "if($v){$s.SelectVoice($v.VoiceInfo.Name)};$s.Speak($t)"
)


def command() -> tuple[str, list[str]] | None:
    """Программа и аргументы. Текст передаётся через stdin, поэтому не попадает в командную строку."""
    lang = language()
    if sys.platform == "win32":
        shell = shutil.which("powershell")
        return (shell, ["-NoProfile", "-NonInteractive", "-Command", _SAPI % lang]) if shell else None
    if path := shutil.which("espeak-ng"):
        return path, ["-v", lang, "--stdin"]
    if path := shutil.which("spd-say"):
        return path, ["-l", lang, "-e", "-w"]
    return None


def available() -> bool:
    return command() is not None


class Voice(QObject):
    """Одна фраза за раз. Пока фраза звучит, новая не ставится в очередь: она бы опоздала."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None

    def say(self, text: str) -> bool:
        if self._process is not None and self._process.state() is not QProcess.ProcessState.NotRunning:
            return False
        found = command()
        if found is None:
            return False
        self._process = QProcess(self)
        self._process.start(found[0], found[1])
        self._process.write(text.encode("utf-8"))
        self._process.closeWriteChannel()
        return True

    def stop(self) -> None:
        if self._process is not None and self._process.state() is not QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(1000)
