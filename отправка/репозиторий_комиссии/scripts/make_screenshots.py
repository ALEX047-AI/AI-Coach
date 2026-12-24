"""Снимки экранов настоящего приложения: тренировка на демонстрации, разбор видео, отчёт и остальные экраны.

Запуск: python scripts/make_screenshots.py ПАПКА [--video ФАЙЛ] [--models ПАПКА] [--theme dark] [--language ru]
Приложение работает во временном каталоге данных. Без файла модели экраны разбора видео пропускаются.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from ai_coach.app.container import Services
from ai_coach.domain.models import ExperimentKind
from ai_coach.infrastructure.paths import AppPaths, default_paths
from ai_coach.infrastructure.secrets import MemorySecretStore
from ai_coach.ui.main_window import MainWindow
from ai_coach.ui.theme import load_fonts

ROOT = Path(__file__).resolve().parents[1]
MODEL = "pose_landmarker_lite.task"


class Camera:
    def __init__(self, window: MainWindow, folder: Path) -> None:
        self.window, self.folder = window, folder

    def wait(self, seconds: float, until: Callable[[], bool] | None = None) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not (until and until()):
            QApplication.processEvents()
            time.sleep(0.004)

    def shot(self, name: str) -> None:
        self.wait(0.5)
        self.window.grab().save(str(self.folder / f"{name}.png"))
        print(name)


def tour(w: MainWindow, c: Camera, video: Path | None) -> None:
    w.show_onboarding()
    c.shot("01_onboarding")
    w.navigate("live", exercise_id="squat")
    c.shot("02_live_setup")
    live = w.screens["live"]
    live.show_demo()
    c.wait(16)
    c.shot("03_live_active")
    live.finish()
    c.shot("04_live_result")
    if video is not None:
        w.navigate("motion", exercise_id="squat")
        m = w.screens["motion"]
        m.open_file(video)
        c.wait(0.5)
        m.analyze()
        c.wait(100, lambda: m.record is not None)
        m.seek_time(m.record.reps[-1].peak_time or 0)
        c.shot("05_motion")
        m.save()
        m.area.verticalScrollBar().setValue(m.area.verticalScrollBar().maximum())
        c.shot("06_motion_chart")
        w.navigate("report", session_id=m.record.id)
        c.shot("07_report")
    for name in ("dashboard", "history", "analytics", "exercises", "workouts", "plan_editor", "diagnostics", "help"):
        w.navigate(name)
        c.wait(2)
        c.shot(f"08_{name}")
    w.navigate("exercise", exercise_id="lunge")
    c.shot("08_exercise")
    w.navigate("coach")
    w.screens["coach"].ask("Как прошла последняя тренировка?")
    c.wait(1)
    c.shot("09_coach")
    w.navigate("lab")
    lab = w.screens["lab"]
    lab.kind.setCurrentIndex(lab.kind.findData(ExperimentKind.FILTERS))
    lab.source.setCurrentIndex(lab.source.findData("synthetic:squat.noise"))
    c.shot("10_lab")
    lab.run()
    c.wait(30, lambda: lab.task is None)
    c.shot("11_lab_filters")
    for section in ("appearance", "models", "ai", "privacy"):
        w.navigate("settings", section=section)
        c.shot(f"12_settings_{section}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--video", type=Path, default=ROOT / "datasets" / "media" / "squat_548443.mp4")
    parser.add_argument("--models", type=Path, default=default_paths().models)
    parser.add_argument("--theme", choices=["dark", "light"], default="dark")
    parser.add_argument("--language", choices=["ru", "en"], default="ru")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    load_fonts()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        paths = AppPaths(Path(home)).ensure()
        ready = (args.models / MODEL).exists()
        if ready:
            shutil.copy(args.models / MODEL, paths.models)
        services = Services.create(paths, secrets=MemorySecretStore())
        services.settings.update(theme=args.theme, language=args.language, countdown_seconds=2)
        window = MainWindow(services)
        window.resize(1360, 860)
        window.show()
        tour(window, Camera(window, args.folder), args.video if ready else None)
        window.close()
        services.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
