"""Сквозные сценарии: от запуска до отчёта после перезапуска приложения."""

import json
import subprocess
import sys
import time

import pytest

from ai_coach.app.container import Services
from ai_coach.infrastructure.secrets import MemorySecretStore
from tests.conftest import DATASETS, models_dir

pytestmark = pytest.mark.e2e
CLIP = DATASETS / "media" / "squat_548443.mp4"


def cli(home, *args, code=0):
    p = subprocess.run(
        [sys.executable, "-m", "ai_coach", "--data-dir", str(home), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=100,
        check=False,
    )
    assert p.returncode == code, p.stderr[-2000:]
    return p


def test_demo_save_restart_export(tmp_path):
    """Демонстрация, сохранение, новый процесс, экспорт, эксперимент."""
    home = tmp_path / "дом"
    cli(home, "demo", "lunge.normal", "--save")
    cli(home, "export", "last", "--format", "html", "-o", tmp_path / "отчёт.html")
    assert "Выпады" in (tmp_path / "отчёт.html").read_text(encoding="utf-8")
    cli(
        home,
        "research",
        "run",
        "--kind",
        "filters",
        "--source",
        "synthetic:squat.noise",
        "-e",
        "squat",
        "-o",
        tmp_path / "e.json",
    )
    assert json.loads((tmp_path / "e.json").read_text(encoding="utf-8"))["results"]


def test_video_without_model_is_explained(tmp_path):
    p = cli(tmp_path / "h", "analyze-video", CLIP, "-e", "squat", code=1)
    assert "AIC-MDL-MISSING" in p.stderr and "Traceback" not in p.stderr


def test_ai_unavailable_keeps_application_working(tmp_path):
    from ai_coach.infrastructure.paths import AppPaths

    s = Services.create(AppPaths(tmp_path / "h"), secrets=MemorySecretStore())
    s.settings.update(
        ai_enabled=True, ai_provider="ollama", ai_model="x", ai_base_url="http://127.0.0.1:9", ai_timeout_s=3
    )
    from ai_coach.ai.context import build_context

    a = s.coach.ask("Как поставить камеру?", build_context(None, [], None, share_history=False))
    assert a.fallback_reason and a.text and not a.is_language_model
    s.close()


@pytest.mark.real_model
def test_real_video_in_window(qtbot, tmp_path, monkeypatch):
    """Настоящее видео и настоящая модель: анализ, сохранение, перезапуск, отчёт."""
    from ai_coach.infrastructure.paths import AppPaths
    from ai_coach.ui.main_window import MainWindow
    from ai_coach.vision.models import MODELS

    source = models_dir() / MODELS["pose_landmarker_lite"].filename
    if not source.exists():
        pytest.skip("модель pose_landmarker_lite не загружена")
    paths = AppPaths(tmp_path / "h").ensure()
    (paths.models / source.name).write_bytes(source.read_bytes())

    def launch():
        s = Services.create(paths, secrets=MemorySecretStore())
        s.settings.update(onboarding_done=True)
        w = MainWindow(s)
        qtbot.addWidget(w)
        w.show()
        return w, s

    w, s = launch()
    w.navigate("motion", exercise_id="squat")
    m = w.screens["motion"]
    m.open_file(CLIP)
    m.analyze()
    qtbot.waitUntil(lambda: m.record is not None, timeout=90000)
    assert m.record.completed_reps >= 2 and m.record.origin == "video"
    m.save()
    assert s.repo.video_metadata()[0]["width"] == 640  # сохраняются свойства файла, но не сам файл
    sid = m.record.id
    w.close()
    s.close()
    w, s = launch()
    w.navigate("report", session_id=sid)
    assert w.screens["report"].session.completed_reps == m.record.completed_reps
    w.close()
    s.close()


@pytest.mark.real_model
def test_live_camera_path_with_real_model(qtbot, tmp_path, monkeypatch):
    """Путь камеры целиком: захват, модель, сеанс, запись по разрешению. Кадры камеры взяты из ролика."""
    import cv2

    from ai_coach.infrastructure.paths import AppPaths
    from ai_coach.ui.main_window import MainWindow
    from ai_coach.vision.models import MODELS

    source = models_dir() / MODELS["pose_landmarker_lite"].filename
    if not source.exists():
        pytest.skip("модель pose_landmarker_lite не загружена")
    paths = AppPaths(tmp_path / "h").ensure()
    (paths.models / source.name).write_bytes(source.read_bytes())
    real = cv2.VideoCapture

    class Camera:
        def __init__(self, *_a):
            self.clip = real(str(CLIP))

        def __getattr__(self, name):
            return getattr(self.clip, name)

        def set(self, *_a):
            return True

        def read(self):
            time.sleep(1 / 30)
            ok, image = self.clip.read()
            if not ok:
                self.clip.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, image = self.clip.read()
            return ok, image

    monkeypatch.setattr("cv2.VideoCapture", Camera)
    s = Services.create(paths, secrets=MemorySecretStore())
    s.settings.update(onboarding_done=True, countdown_seconds=0, allow_video_recording=True)
    w = MainWindow(s)
    qtbot.addWidget(w)
    w.show()
    w.navigate("live", exercise_id="squat")
    live = w.screens["live"]
    live.record_box.setChecked(True)
    live.source_box.setCurrentIndex(0)
    live.start()
    live.runner.skip_check(0)
    qtbot.waitUntil(lambda: live.session is not None and live.session.frames_total >= 60, timeout=30000)
    live.finish()
    saved = s.repo.summaries()
    assert len(saved) == 1 and saved[0].origin == "camera" and saved[0].frames_usable > 0
    recordings = list(paths.recordings.glob("*.mp4"))
    assert len(recordings) == 1 and recordings[0].stat().st_size > 10000
    w.close()
    s.close()
