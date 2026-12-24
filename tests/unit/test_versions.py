"""Версия записана в нескольких файлах сборки: сайт и программа выпускаются вместе."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ai_coach import __version__

ROOT = Path(__file__).resolve().parents[2]


def found(path: str, pattern: str) -> set[str]:
    return set(re.findall(pattern, (ROOT / path).read_text(encoding="utf-8-sig")))


def test_all_builds_have_the_same_version() -> None:
    assert found("pyproject.toml", r'(?m)^version = "(.+)"') == {__version__}
    assert found("packaging/ai-coach.iss", r'#define AppVersion "(.+)"') == {__version__}
    for package in ("web/package.json", "desktop/package.json"):
        assert json.loads((ROOT / package).read_text(encoding="utf-8"))["version"] == __version__
    assert json.loads((ROOT / "web/src/generated/catalog.json").read_text(encoding="utf-8"))["version"] == __version__


def test_build_scripts_do_not_repeat_the_version() -> None:
    for script in ("scripts/build_windows.ps1", "scripts/build_linux.sh"):
        assert not found(script, r"AI-Coach-\d+\.\d+\.\d+")
