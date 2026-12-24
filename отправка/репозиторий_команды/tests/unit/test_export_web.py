"""Веб-версия берёт упражнения, пороги и тексты из ядра. Выгруженные файлы не должны отставать."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import ai_coach

ROOT = Path(__file__).parents[2]


def test_generated_files_are_current() -> None:
    done = subprocess.run(
        [sys.executable, "scripts/export_web.py", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_versions_match() -> None:
    package = json.loads((ROOT / "web/package.json").read_text(encoding="utf-8"))
    assert package["version"] == ai_coach.__version__
