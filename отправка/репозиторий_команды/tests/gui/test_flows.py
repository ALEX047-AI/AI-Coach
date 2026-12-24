"""Действия пользователя на экранах: тренировка, программы, разбор, настройки, помощник, исследования."""

import json
import time

import httpx
import pytest
from PySide6.QtWidgets import QLabel

from ai_coach.domain.models import DataOrigin, ExperimentKind
from ai_coach.storage.repository import SessionFilter
from ai_coach.synthetic.scenarios import get_scenario
from ai_coach.ui.main_window import MainWindow
from ai_coach.ui.screens.live import AUTO, DEMO
from ai_coach.vision.pose_io import save_poses
from ai_coach.workouts.runner import Stage
from tests.conftest import analyzed

ALL = SessionFilter(origins=tuple(DataOrigin))


def visible_text(screen):
    return " ".join(x.text() for x in screen.findChildren(QLabel) if x.isVisibleTo(screen))


def pick(box, value):
    i = box.findData(value)
    assert i >= 0, value
    box.setCurrentIndex(i)


@pytest.fixture
def fast_demo(monkeypatch):
    """Демонстрация без пауз реального времени: в 6 раз быстрее, шкала времени та же."""
    import time as real

    import ai_coach.vision.sources as sources

    class Clock:
        perf_counter = staticmethod(lambda: real.perf_counter() * 6)
        sleep = staticmethod(lambda s: real.sleep(s / 6))

    monkeypatch.setattr(sources, "time", Clock)


def start_demo(window, exercise="squat"):
    window.navigate("live", exercise_id=exercise)
    live = window.screens["live"]
    pick(live.source_box, DEMO)
    live.start()
    return live


def test_demo_set_is_counted_and_saved(window, qtbot, fast_demo):
    live = start_demo(window)
    # Нажимать «Я готов» не нужно: положение проверяется само, затем идёт отсчёт.
    qtbot.waitUntil(lambda: live.runner.stage is Stage.ACTIVE, timeout=10000)
    qtbot.waitUntil(lambda: live.session is not None and live.session.engine.completed >= 2, timeout=20000)
    live.finish()
    assert len(live.results) == 1 and live.results[0].completed_reps >= 2
    saved = window.services.repo.summaries(ALL)
    assert len(saved) == 1 and saved[0].origin == "synthetic"
    assert window.services.repo.summaries() == []  # в обычную статистику демонстрация не попала
    text = visible_text(live.result_area.widget())
    assert "Подход завершён: Приседания" in text and "Средняя амплитуда" in text
    live._repeat()  # тот же подход с тем же источником
    assert live.demo and live.runner.position.item.exercise_id == "squat"
    live.cancel()


def test_set_ends_when_person_leaves(window, qtbot, fast_demo, monkeypatch):
    from types import SimpleNamespace

    from ai_coach.domain.enums import ObservationStatus
    from ai_coach.ui.screens import live as module

    monkeypatch.setattr(module, "AUTO_FINISH_S", 0.05)
    live = start_demo(window)
    live.runner.skip_check(0)
    qtbot.waitUntil(lambda: live.session is not None and live.session.engine.completed >= 1, timeout=20000)
    away = SimpleNamespace(
        frame=SimpleNamespace(completed=1, hold_seconds=0.0),
        quality=SimpleNamespace(status=ObservationStatus.NO_PERSON),
    )
    assert not live._left_frame(away)  # демонстрация сама не завершается
    live.demo = False
    assert not live._left_frame(away)  # одного пустого кадра мало
    time.sleep(0.08)  # без обработки событий: живые кадры сбросили бы отсчёт
    assert live._left_frame(away)
    nobody_yet = SimpleNamespace(frame=SimpleNamespace(completed=0, hold_seconds=0.0), quality=away.quality)
    assert not live._left_frame(nobody_yet)  # человек ещё не начинал: подход не завершается
    live.demo = True
    live.finish()


def test_pause_stops_counting(window, qtbot, fast_demo):
    live = start_demo(window)
    live.runner.skip_check(0)
    qtbot.waitUntil(lambda: live.session is not None and live.session.frames_total > 5, timeout=10000)
    live._toggle_pause()
    qtbot.wait(100)
    before = live.session.frames_total
    qtbot.wait(300)
    assert live.session.frames_total == before
    live._toggle_pause()
    qtbot.waitUntil(lambda: live.session.frames_total > before, timeout=5000)


def test_autodetect_asks_for_confirmation(window, qtbot, fast_demo):
    window.navigate("live")
    live = window.screens["live"]
    pick(live.exercise_box, AUTO)
    pick(live.source_box, DEMO)
    live.start()
    assert live.runner is None
    qtbot.wait(300)
    live._confirm_auto("squat")
    assert live.runner.position.item.exercise_id == "squat"


def test_no_model_is_explained(window, qtbot):
    window.navigate("live")
    live = window.screens["live"]
    live.source_box.setCurrentIndex(0)
    live.start()
    assert live.worker is None
    qtbot.waitUntil(lambda: "AIC-MDL-MISSING" in visible_text(live), timeout=2000)
    assert "Модель распознавания не загружена" in visible_text(live)


def test_no_camera_is_explained(window, qtbot, monkeypatch):
    from ai_coach.vision.detectors import SyntheticPoseDetector
    from ai_coach.vision.models import ModelManager, ModelState

    class Closed:
        def __init__(self, *_a): ...
        def isOpened(self):
            return False

        def release(self): ...

    monkeypatch.setattr("cv2.VideoCapture", Closed)
    monkeypatch.setattr(ModelManager, "state", lambda *_a: ModelState.READY)
    monkeypatch.setattr("ai_coach.ui.screens.live.create_detector", lambda *_a: SyntheticPoseDetector())
    window.navigate("live")
    live = window.screens["live"]
    live.source_box.setCurrentIndex(0)
    live.start()

    qtbot.waitUntil(lambda: "Камера недоступна" in visible_text(live), timeout=5000)


def test_leaving_during_set_asks(window, qtbot, fast_demo, say_yes):
    live = start_demo(window)
    live.runner.skip_check(0)
    qtbot.waitUntil(lambda: live.runner.stage is Stage.ACTIVE, timeout=10000)
    assert window.navigate("history")
    assert say_yes and live.worker is None


def test_plan_editor(window, say_yes):
    window.navigate("plan_editor")
    e = window.screens["plan_editor"]
    e.save()
    assert window.current == "plan_editor"  # без названия не сохраняется
    e.name.setText("Моя программа")
    e.add_row()
    e.move_row(e.rows[1], -1)
    e.save()
    plans = window.services.repo.plans()
    assert plans[0].title == "Моя программа" and len(plans[0].exercises) == 2
    window.navigate("plan_editor", plan=plans[0])
    e.remove_row(e.rows[0])
    assert window.navigate("dashboard") and say_yes  # несохранённые изменения


def test_thresholds_are_saved_validated_and_reset(window):
    window.navigate("exercise", exercise_id="squat")
    s = window.screens["exercise"]
    s.fields["count"].setValue(110)
    s.save_thresholds()
    assert window.services.repo.config("squat").overrides == {"count": 110}
    s.fields["count"].setValue(s.fields["count"].maximum())
    s.fields["leave"].setValue(s.fields["leave"].minimum())
    s.save_thresholds()
    assert window.services.repo.config("squat").overrides == {"count": 110}
    s.reset_thresholds()
    assert window.services.repo.config("squat") is None


@pytest.fixture
def motion(window, qtbot, tmp_path):
    path = save_poses(tmp_path / "запись.json", analyzed("squat.normal").raw_poses, exercise_id="squat")
    window.navigate("motion", exercise_id="squat")
    m = window.screens["motion"]
    m.open_file(path)
    m.analyze()
    qtbot.waitUntil(lambda: m.record is not None, timeout=20000)
    return m


def test_motion_studio(window, qtbot, motion, tmp_path, monkeypatch):
    m = motion
    assert m.record.completed_reps == 5
    start = m.index
    m.step(1)
    assert m.index == start + 1
    m.seek_time(m.record.reps[2].peak_time)
    assert abs(m.now - m.record.reps[2].peak_time) < 0.05
    m.play()
    at = m.index
    qtbot.waitUntil(lambda: m.index > at + 3, timeout=3000)
    m.pause()
    assert m.first.count() == 5
    m.first.setCurrentIndex(1)
    pick(m.chart_mode, "speed")
    assert "°/с" in m.chart.plot.getAxis("left").labelText
    # Разметка: повторение, сохранение, экспорт и повторная загрузка
    m.seek_index(10)
    m._mark_begin()
    m.seek_index(60)
    m._mark_end()
    assert len(m.marks) == 1 and m.marks[0].end > m.marks[0].start
    monkeypatch.setattr("ai_coach.ui.screens.motion.QInputDialog.getText", lambda *_a, **_k: ("Тест", True))
    target = tmp_path / "разметка.json"
    monkeypatch.setattr("ai_coach.ui.screens.motion.QFileDialog.getSaveFileName", lambda *_a, **_k: (str(target), ""))
    monkeypatch.setattr("ai_coach.ui.screens.motion.QFileDialog.getOpenFileName", lambda *_a, **_k: (str(target), ""))
    m._marks_save()
    assert window.services.repo.annotations()
    m._marks_export()
    assert json.loads(target.read_text(encoding="utf-8"))["annotation"]["annotator"] == "Тест"
    m.marks.clear()
    m._marks_import()
    assert len(m.marks) == 1
    # Сохранение в историю один раз
    m.save()
    m.save()
    assert len(window.services.repo.summaries(ALL)) == 1


def test_motion_detects_exercise(window, qtbot, motion):
    window.navigate("motion", exercise_id="plank")
    motion.detect()
    qtbot.waitUntil(lambda: motion._exercise == "squat", timeout=20000)


def test_motion_bad_file(window, qtbot, tmp_path):
    window.navigate("motion")
    m = window.screens["motion"]
    bad = tmp_path / "x.mp4"
    bad.write_bytes(b"garbage")
    m.open_file(bad)
    assert m.record is None
    qtbot.waitUntil(lambda: "Код: AIC-" in visible_text(m), timeout=20000)


def test_report_and_history(window, make_record, say_yes, tmp_path, monkeypatch):
    r = make_record(profile_id=window.services.settings.current.active_profile_id)
    window.services.repo.save_session(r, analyzed("squat.normal").poses)
    window.navigate("history")
    h = window.screens["history"]
    assert h.table.rowCount() == 1
    h._open(0)
    assert window.current == "report"
    rep = window.screens["report"]
    rep.notes.setPlainText("хорошо")
    rep._save_notes()
    assert window.services.repo.session(r.id).notes == "хорошо"
    out = tmp_path / "r.html"
    monkeypatch.setattr("ai_coach.ui.screens.history.QFileDialog.getSaveFileName", lambda *_a, **_k: (str(out), ""))
    pick(rep.export_format, "html")
    rep.export()
    assert "<svg" in out.read_text(encoding="utf-8")
    rep._delete()
    assert say_yes and window.current == "history" and window.services.repo.summaries() == []


def test_analytics_with_and_without_data(window, make_record):
    window.navigate("analytics")
    window.services.repo.save_session(make_record(profile_id=window.services.settings.current.active_profile_id))
    window.navigate("dashboard")
    window.navigate("analytics")
    a = window.screens["analytics"]
    pick(a.exercise, "squat")
    pick(a.period, 7)
    assert a.filter().exercise_id == "squat"


def test_assistant_local_and_external(window, qtbot, make_record):
    r = make_record(profile_id=window.services.settings.current.active_profile_id)
    window.services.repo.save_session(r)
    window.navigate("coach", session_id=r.id)
    c = window.screens["coach"]
    c.ask("Как прошла тренировка?")
    qtbot.waitUntil(lambda: len(c.history) == 2, timeout=5000)
    assert "5" in c.history[-1].content
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(
            200, text='data: {"choices":[{"delta":{"content":"Ответ модели"}}]}\n\ndata: [DONE]\n\n'
        )

    window.services.secrets.set("mistral", "key")
    window.services.settings.update(ai_enabled=True, ai_provider="mistral", ai_model="m")
    window.services.coach._transport = httpx.MockTransport(handler)
    c.ask("Что улучшить?")
    qtbot.waitUntil(lambda: len(c.history) == 4, timeout=5000)
    assert c.history[-1].content == "Ответ модели"
    assert "тест.mp4" not in sent[0]


def test_assistant_plan_becomes_draft(window, qtbot):
    window.navigate("coach")
    c = window.screens["coach"]
    c.propose_plan()
    qtbot.waitUntil(lambda: not c.busy(), timeout=5000)
    assert window.services.repo.plans() == []  # черновик без подтверждения не сохраняется


def test_experiment_from_interface(window, qtbot):
    window.navigate("lab")
    lab = window.screens["lab"]
    pick(lab.kind, ExperimentKind.FILTERS)
    pick(lab.source, "synthetic:squat.noise")
    lab.run()
    qtbot.waitUntil(lambda: len(window.services.repo.experiments()) == 1, timeout=60000)
    assert window.services.repo.experiments()[0].status == "done"


def test_settings_profiles_and_data(window, qtbot, say_yes, monkeypatch, make_record):
    window.navigate("settings", section="profiles")
    s = window.screens["settings"]
    monkeypatch.setattr("ai_coach.ui.screens.settings.QInputDialog.getText", lambda *_a, **_k: ("Анна", True))
    s._add_profile()
    assert "Анна" in [p.name for p in window.services.repo.profiles()]
    for i in range(s.nav.count()):
        s.nav.setCurrentRow(i)
    window.services.repo.save_session(make_record(profile_id=window.services.settings.current.active_profile_id))
    s.make_backup()
    qtbot.waitUntil(lambda: bool(list(window.services.paths.backups.glob("*.db"))) and not s.busy(), timeout=5000)
    s._wipe()
    assert window.services.repo.summaries() == []
    window.services.settings.update(theme="light")
    s._reset_settings()
    assert window.services.settings.current.theme == "dark"


def test_onboarding_goes_to_demo(qtbot, services, monkeypatch, new_window, paths):
    monkeypatch.setattr("ai_coach.vision.sources.CameraSource.discover", staticmethod(lambda limit=5: []))
    services.close()
    w = new_window(paths)
    assert w.current == "onboarding" and not w.sidebar.isVisible()
    o = w.screens["onboarding"]
    for _ in range(3):
        o._move(1)
    qtbot.waitUntil(lambda: not o.busy(), timeout=5000)
    w._finish_onboarding("dashboard")
    assert w.current == "dashboard" and w.services.settings.current.onboarding_done


def test_unexpected_error_does_not_close_window(window, qtbot):
    import sys

    from ai_coach.ui.app import _install_excepthook
    from ai_coach.ui.components.basic import ToastNotification

    old = sys.excepthook
    try:
        _install_excepthook(window)
        sys.excepthook(ValueError, ValueError("внутренняя подробность"), None)
    finally:
        sys.excepthook = old
    toast = window.findChildren(ToastNotification)
    assert toast and window.isVisible()


def test_scenario_for_every_demo_exists():
    from ai_coach.exercises.library import EXERCISES

    for ex in EXERCISES:
        assert get_scenario("plank.hold" if ex == "plank" else f"{ex}.normal")


def test_assistant_opens_requested_old_session(window, make_record):
    """Сеанс вне последних тридцати раньше подменялся самым новым без предупреждения."""
    from datetime import timedelta

    from ai_coach.domain.models import new_id, utc_now

    pid = window.services.settings.current.active_profile_id
    old = make_record(id=new_id(), profile_id=pid, started_at=utc_now() - timedelta(days=90))
    window.services.repo.save_session(old)
    for i in range(31):
        window.services.repo.save_session(
            make_record(id=new_id(), profile_id=pid, started_at=utc_now() - timedelta(minutes=i))
        )
    window.navigate("coach", session_id=old.id)
    assert window.screens["coach"].session_box.currentData() == old.id


def test_opencv_does_not_replace_qt_plugins(monkeypatch):
    """Каталог плагинов Qt из OpenCV не используется, а чужие настройки не затрагиваются."""
    import os
    from pathlib import Path

    from ai_coach.ui.app import _forget_opencv_qt

    monkeypatch.setenv("QT_QPA_PLATFORM_PLUGIN_PATH", str(Path("site-packages", "cv2", "qt", "plugins")))
    monkeypatch.setenv("QT_QPA_FONTDIR", "/usr/share/fonts")
    _forget_opencv_qt()
    assert "QT_QPA_PLATFORM_PLUGIN_PATH" not in os.environ
    assert os.environ["QT_QPA_FONTDIR"] == "/usr/share/fonts"


def test_window_opens_when_system_reports_no_screen(qtbot, services, monkeypatch):
    """Удалённый сеанс Windows без монитора: Qt возвращает None вместо экрана."""
    monkeypatch.setattr(MainWindow, "screen", lambda self: None)
    w = MainWindow(services)
    qtbot.addWidget(w)
    assert w.width() > 0
    w.close()
