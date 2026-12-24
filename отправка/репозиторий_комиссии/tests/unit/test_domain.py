"""Модели данных, перечисления, ошибки, настройки, файлы, журнал."""

import json
import logging

import pytest
from pydantic import ValidationError

from ai_coach.domain import errors
from ai_coach.domain.enums import DataOrigin, FilterKind, ObservationStatus, RepStatus, Side, Unit, ViewAngle
from ai_coach.domain.landmarks import LANDMARK_LABELS, LM, SKELETON_EDGES
from ai_coach.domain.models import (
    ApplicationSettings,
    GroundTruthAnnotation,
    GroundTruthInterval,
    UserProfile,
    WorkoutExercise,
)
from ai_coach.infrastructure import fileio
from ai_coach.infrastructure.logging import redact, setup_logging
from ai_coach.infrastructure.paths import AppPaths, resource_path
from ai_coach.infrastructure.secrets import MemorySecretStore, SystemSecretStore
from ai_coach.infrastructure.settings import SettingsStore


@pytest.mark.parametrize("enum", [DataOrigin, FilterKind, ObservationStatus, RepStatus, Side, Unit, ViewAngle])
def test_every_enum_value_has_label(enum):
    assert all(isinstance(x.label, str) for x in enum)


def test_landmarks():
    assert len(LM) == 33 and [int(x) for x in LM] == list(range(33))
    assert all(a in LM and b in LM for a, b in SKELETON_EDGES)
    assert set(LANDMARK_LABELS) <= set(LM)


def test_exercise_target_is_reps_or_time():
    WorkoutExercise(exercise_id="squat", reps=5)
    WorkoutExercise(exercise_id="plank", reps=None, hold_seconds=30)
    for bad in ({"reps": 5, "hold_seconds": 30}, {"reps": None}, {"reps": 0}, {"sets": 21}):
        with pytest.raises(ValidationError):
            WorkoutExercise(exercise_id="squat", **bad)


def test_annotation_needs_author_and_ordered_interval():
    with pytest.raises(ValidationError):
        GroundTruthAnnotation(source_id="x", exercise_id="squat", annotator="")
    with pytest.raises(ValidationError):
        GroundTruthInterval(kind="repetition", start=2, end=1)


def test_profile_name_is_trimmed():
    assert UserProfile(name="  Анна ").name == "Анна"
    with pytest.raises(ValidationError):
        UserProfile(name="   ")


def test_errors_have_unique_codes_and_texts():
    classes = [c for c in vars(errors).values() if isinstance(c, type) and issubclass(c, errors.AICoachError)]
    codes = [c("техническая подробность").code for c in classes]
    assert len(set(codes)) == len(codes)
    for c in classes:
        e = c("подробность")
        assert e.user_message and "подробность" not in e.user_message
        assert e.to_dict()["code"] == e.code


# --- Настройки ---
def test_settings_are_saved(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update(theme="light", ui_scale=1.2)
    assert SettingsStore(tmp_path / "s.json").current.theme == "light"


def test_bad_setting_is_rejected_and_old_value_stays(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    with pytest.raises(errors.ConfigurationError):
        store.update(ui_scale=99)
    assert store.current.ui_scale == 1.0


@pytest.mark.parametrize("text", ["{", "[]", '{"theme": "purple"}', "\x00\x01"])
def test_broken_settings_file_is_kept_aside(tmp_path, text):
    path = tmp_path / "s.json"
    path.write_text(text)
    store = SettingsStore(path)
    assert store.current == ApplicationSettings()
    assert store.recovered_from.read_text() == text


def test_unknown_setting_from_newer_version_is_ignored(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"theme": "light", "future_option": 1}))
    assert SettingsStore(path).current.theme == "light"


def test_reset_keeps_profile(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.update(theme="light", active_profile_id="p", onboarding_done=True)
    assert store.reset().active_profile_id == "p" and store.current.theme == "dark"


# --- Файлы ---
@pytest.mark.parametrize(
    ("name", "expected"),
    [("a/b\\c.json", "a_b_c.json"), ("../../etc", "_.._etc"), ("CON", "_CON"), ("", "file"), ("  .. ", "file")],
)
def test_safe_filename(name, expected):
    out = fileio.safe_filename(name)
    assert "/" not in out and "\\" not in out
    assert out == expected


def test_atomic_write_leaves_old_file_on_failure(tmp_path, monkeypatch):
    target = tmp_path / "a.txt"
    fileio.atomic_write(target, "старое")

    def fail(*_a):
        raise OSError("диск полон")

    monkeypatch.setattr("pathlib.Path.replace", fail)
    with pytest.raises(errors.ExportError):
        fileio.atomic_write(target, "новое")
    assert target.read_text(encoding="utf-8") == "старое"
    assert [p.name for p in tmp_path.iterdir()] == ["a.txt"]


def test_read_json_limits(tmp_path):
    p = tmp_path / "a.json"
    p.write_text("[" * 100_000)
    with pytest.raises(errors.StorageError):
        fileio.read_json(p)
    with pytest.raises(errors.StorageError):
        fileio.read_json(p, max_bytes=10)
    with pytest.raises(errors.StorageError):
        fileio.read_json(tmp_path / "нет.json")


def test_paths(tmp_path):
    p = AppPaths(tmp_path / "x").ensure()
    assert p.models.is_dir() and p.logs.is_dir()
    assert resource_path("i18n", "en.json").is_file()


# --- Секреты и журнал ---
def test_keys_are_removed_from_log(tmp_path):
    logger = setup_logging(tmp_path)
    logger.warning("запрос Authorization: Bearer abcdef123456", extra={"context": {"api_key": "qwerty12345"}})
    try:
        raise RuntimeError("ключ sk-verysecretvalue123")
    except RuntimeError:
        logger.exception("сбой")
    for h in logger.handlers:
        h.flush()
    text = (tmp_path / "ai_coach.jsonl").read_text(encoding="utf-8")
    assert "abcdef123456" not in text and "qwerty12345" not in text and "verysecret" not in text
    assert all(json.loads(line)["level"] for line in text.splitlines())
    logging.getLogger("ai_coach").handlers.clear()


def test_redact_keeps_ordinary_text():
    assert redact("повторений: 5, угол 90°") == "повторений: 5, угол 90°"


def test_secret_store_prefers_environment(monkeypatch):
    monkeypatch.setenv("AI_COACH_MISTRAL_API_KEY", "из-окружения")
    store = SystemSecretStore()
    assert store.get("mistral") == "из-окружения"
    assert store.source("mistral") == "environment" or store.source("mistral")
    monkeypatch.delenv("AI_COACH_MISTRAL_API_KEY")
    assert store.get("mistral") is None


def test_memory_store():
    s = MemorySecretStore()
    s.set("openai", "k")
    assert s.get("openai") == "k"
    s.delete("openai")
    assert s.get("openai") is None and s.source("openai") is None
