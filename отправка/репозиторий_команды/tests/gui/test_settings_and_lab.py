"""Настройки меняют поведение, лаборатория показывает результаты, данные выгружаются и восстанавливаются."""

import json

import httpx
import pytest
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit

from ai_coach.domain.models import AIProviderKind, BenchmarkResult, ExperimentKind
from ai_coach.research.metrics import summarize
from tests.conftest import DATASETS

pytestmark = pytest.mark.gui


def pick(box, value):
    i = box.findData(value)
    assert i >= 0, value
    box.setCurrentIndex(i)


def press(screen, text, nth=0):
    found = [b for b in screen.findChildren(QAbstractButton) if b.text() == text and b.isVisibleTo(screen)]
    assert len(found) > nth, text
    found[nth].click()


def text_of(screen):
    return " ".join(x.text() for x in screen.findChildren(QLabel))


@pytest.fixture
def section(window, qtbot):
    def go(name):
        window.navigate("settings", section=name)
        s = window.screens["settings"]
        s.enter(section=name)
        qtbot.wait(20)
        return s

    return go


def answer_dialogs(monkeypatch, module, *, save="", load="", text=""):
    base = f"ai_coach.ui.screens.{module}."
    monkeypatch.setattr(base + "QFileDialog.getSaveFileName", lambda *_a, **_k: (str(save), ""))
    monkeypatch.setattr(base + "QFileDialog.getOpenFileName", lambda *_a, **_k: (str(load), ""))
    if text:
        monkeypatch.setattr(base + "QInputDialog.getText", lambda *_a, **_k: (text, True))


# --- Настройки ---
def test_profiles(section, services, monkeypatch, say_yes):
    answer_dialogs(monkeypatch, "settings", text="Борис")
    s = section("profiles")
    first = services.settings.current.active_profile_id
    s._add_profile()
    second = services.settings.current.active_profile_id
    assert second != first
    s = section("profiles")
    goal = next(f for f in s.findChildren(QLineEdit) if f.accessibleName() == "Цель")
    goal.setText("Три раза в неделю")
    press(s, "Сохранить")
    assert services.active_profile().goal == "Три раза в неделю"
    s._delete_profile(services.active_profile())
    assert services.settings.current.active_profile_id == first and say_yes
    s._delete_profile(services.active_profile())
    assert len(services.repo.profiles()) == 1  # последний профиль не удаляется
    s._rename_profile(services.active_profile())
    assert services.active_profile().name == "Борис"


def test_find_cameras(section, services, qtbot, monkeypatch):
    s = section("camera")
    s.find_cameras()
    qtbot.waitUntil(lambda: "Камеры не найдены" in text_of(s), timeout=5000)
    monkeypatch.setattr("ai_coach.vision.sources.CameraSource.discover", staticmethod(lambda limit=5: [2, 4]))
    s.find_cameras()
    qtbot.waitUntil(lambda: services.settings.current.camera_index == 2, timeout=5000)
    assert s.camera_box.count() == 2


def test_model_download_failure_and_corruption(section, services, qtbot, monkeypatch):
    replies = [httpx.Response(503), httpx.Response(200, content=b"not a model")]
    monkeypatch.setattr(
        services.models, "_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda _r: replies.pop(0)))
    )
    s = section("models")
    for _ in range(2):
        s.download("pose_landmarker_lite")
        qtbot.waitUntil(lambda: not s.busy(), timeout=5000)
    assert not replies
    assert list(services.paths.models.iterdir()) == []  # обрывки и испорченные файлы не остаются


def test_ai_connection_check(section, services, qtbot):
    services.settings.update(ai_enabled=True, ai_provider=AIProviderKind.OPENAI, ai_model="m")
    services.coach._transport = httpx.MockTransport(lambda _r: httpx.Response(401))
    s = section("ai")
    field = next(f for f in s.findChildren(QLineEdit) if f.echoMode() == QLineEdit.EchoMode.Password)
    field.setText("секретный-ключ")
    press(s, "Сохранить ключ")
    assert services.secrets.get("openai") == "секретный-ключ"
    assert "секретный-ключ" not in services.paths.settings.read_text(encoding="utf-8")
    s = section("ai")
    s.check_ai()
    qtbot.waitUntil(lambda: not s.busy(), timeout=5000)
    assert "Проверяю связь" not in text_of(s) and "Связь не проверялась" not in text_of(s)
    for kind in (AIProviderKind.OLLAMA, AIProviderKind.MISTRAL):
        services.settings.update(ai_provider=kind)
        assert "Подключение" in text_of(section("ai"))


def test_export_backup_restore(section, services, qtbot, monkeypatch, make_record, tmp_path, say_yes):
    pid = services.settings.current.active_profile_id
    services.repo.save_session(make_record(profile_id=pid))
    out = tmp_path / "всё.json"
    answer_dialogs(monkeypatch, "settings", save=out)
    s = section("storage")
    s._export_all()
    qtbot.waitUntil(out.exists, timeout=5000)
    qtbot.waitUntil(lambda: not s.busy(), timeout=5000)
    assert len(json.loads(out.read_text(encoding="utf-8"))["exercise_sessions"]) == 1
    copy = services.paths.backups / "x.db"
    services.db.backup(copy)
    s._wipe()
    assert services.repo.summaries() == []
    answer_dialogs(monkeypatch, "settings", load=copy)
    s._restore()
    assert len(services.repo.summaries()) == 1
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all")
    answer_dialogs(monkeypatch, "settings", load=bad)
    s._restore()
    assert len(services.repo.summaries()) == 1  # негодная копия ничего не портит


def test_widgets_write_settings(section, services):
    s = section("analysis")
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

    before = services.settings.current
    for box in s.findChildren(QDoubleSpinBox):
        box.setValue(box.value() + 2 * box.singleStep())
    for box in s.findChildren(QComboBox):
        box.setCurrentIndex((box.currentIndex() + 1) % box.count())
    after = services.settings.current
    assert after.filter_kind != before.filter_kind
    assert after.min_landmark_confidence != before.min_landmark_confidence
    assert after.model != before.model


# --- Лаборатория ---
def run_lab(window, qtbot, kind, source=None, media=None, truth=None, monkeypatch=None):
    window.navigate("lab")
    lab = window.screens["lab"]
    lab.tabs.setCurrentIndex(0)
    pick(lab.kind, kind)
    if media:
        lab.set_media(media)
    else:
        pick(lab.source, source)
    if truth:
        answer_dialogs(monkeypatch, "lab", load=truth)
        lab._choose_truth()
        lab.window_box.setChecked(True)
    n = len(window.services.repo.experiments())
    lab.run()
    qtbot.waitUntil(lambda: lab.task is None, timeout=60000)
    return lab, window.services.repo.experiments()[0] if len(window.services.repo.experiments()) > n else None


def test_counting_against_truth(window, qtbot, monkeypatch, tmp_path, say_yes):
    lab, e = run_lab(window, qtbot, ExperimentKind.COUNTING, "synthetic:squat.normal")
    assert e.results["quality"]["absolute_count_error"] == 0
    assert "Precision" in text_of(lab)
    out = tmp_path / "e.json"
    answer_dialogs(monkeypatch, "lab", save=out)
    lab._export(e)
    assert json.loads(out.read_text(encoding="utf-8"))["id"] == e.id
    lab._list()
    lab._delete(e)
    assert window.services.repo.experiments() == [] and say_yes


def test_counting_on_real_poses(window, qtbot, monkeypatch):
    lab, e = run_lab(
        window,
        qtbot,
        ExperimentKind.COUNTING,
        media=DATASETS / "real_poses" / "dvids_548443.json.gz",
        truth=DATASETS / "annotations" / "dvids_548443.json",
        monkeypatch=monkeypatch,
    )
    assert e.results["quality"]["available"]
    assert "Автор разметки" in text_of(lab)


def test_models_need_pixels(window, qtbot):
    window.navigate("lab")
    lab = window.screens["lab"]
    pick(lab.kind, ExperimentKind.MODELS)
    lab.run()
    qtbot.waitUntil(lambda: lab.task is None, timeout=10000)
    assert not [e for e in window.services.repo.experiments() if e.status == "done"]
    assert lab.run_button.isEnabled()


def test_cancel_experiment(window, qtbot):
    window.navigate("lab")
    lab = window.screens["lab"]
    pick(lab.kind, ExperimentKind.FILTERS)
    pick(lab.source, "synthetic:squat.noise")
    lab.run()
    assert not lab.run_button.isEnabled()
    lab._cancel_task()
    qtbot.waitUntil(lambda: lab.task is None, timeout=10000)
    assert lab.run_button.isEnabled() and window.services.repo.experiments()[0].status == "cancelled"


def test_benchmark_table(window, qtbot):
    window.navigate("lab")
    lab = window.screens["lab"]
    window.services.repo.save_benchmark(
        BenchmarkResult(
            scenario="Проверка", metrics={"кадр": summarize([1.0, 2.0, 3.0], "ms")}, environment={}, conditions={}
        )
    )
    lab.tabs.setCurrentIndex(2)
    assert "Измерений пока нет" not in text_of(lab.tabs.currentWidget())
    lab._bench_video()  # без модели: объяснение, а не запуск
    assert lab.task is None


def test_analytics_periods_and_kinds(window, make_record):
    pid = window.services.settings.current.active_profile_id
    from datetime import timedelta

    from ai_coach.domain.models import new_id, utc_now

    for i, sc in enumerate(["squat.normal", "squat.torso_lean", "squat.normal", "plank.hold"]):
        window.services.repo.save_session(
            make_record(sc, id=new_id(), profile_id=pid, started_at=utc_now() - timedelta(days=i))
        )
    window.navigate("analytics")
    a = window.screens["analytics"]
    for ex in ("squat", "plank", None):
        pick(a.exercise, ex)
        for days in (7, 30, None):
            pick(a.period, days)
    assert "Завершённ" in text_of(a) or "овторен" in text_of(a)


def test_stop_answer(window, qtbot):
    import threading

    gate = threading.Event()

    def handler(_r):
        gate.wait(5)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"поздно"}}]}\n\n')

    window.services.secrets.set("mistral", "key")
    window.services.settings.update(ai_enabled=True, ai_provider="mistral", ai_model="m")
    window.services.coach._transport = httpx.MockTransport(handler)
    window.navigate("coach")
    c = window.screens["coach"]
    c.ask("Вопрос")
    c.stop()
    gate.set()
    qtbot.waitUntil(lambda: c.task is None, timeout=5000)
    assert "поздно" not in text_of(c)
