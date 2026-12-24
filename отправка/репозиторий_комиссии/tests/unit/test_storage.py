"""База данных: сохранение, миграции, повреждение, копии, срок хранения, аналитика."""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from ai_coach.app.container import Services
from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.errors import StorageError
from ai_coach.domain.models import (
    ExerciseConfiguration,
    GroundTruthAnnotation,
    UserProfile,
    WorkoutExercise,
    WorkoutPlan,
    new_id,
)
from ai_coach.infrastructure.secrets import MemorySecretStore
from ai_coach.storage.database import MIGRATIONS, SCHEMA_VERSION, Database
from ai_coach.storage.repository import REAL_ORIGINS, Repository, SessionFilter
from tests.conftest import analyzed


@pytest.fixture
def repo(tmp_path):
    db = Database(tmp_path / "a.db")
    yield Repository(db)
    db.close()


def test_session_round_trip(repo, make_record):
    r = make_record(notes="заметка")
    repo.save_session(r, analyzed("squat.normal").poses)
    r.aggregates.sort(key=lambda a: a.name)
    assert repo.session(r.id) == r
    poses = repo.poses(r.id)
    assert len(poses) == r.frames_total
    row = repo.summaries()[0]
    assert (row.completed_reps, row.deviations, row.hold_seconds) == (5, 0, None)
    assert row.mean_amplitude == pytest.approx(sum(x.amplitude for x in r.reps) / 5)


def test_hold_session_reports_seconds(repo, make_record):
    r = make_record("plank.hold")
    repo.save_session(r)
    assert repo.summaries()[0].hold_seconds == pytest.approx(12, abs=1.5)


def test_failed_save_leaves_nothing(repo, make_record):
    r = make_record()
    broken = r.model_copy(update={"reps": [*r.reps, r.reps[0]]})  # повтор первичного ключа
    with pytest.raises(StorageError):
        repo.save_session(broken)
    assert repo.summaries() == [] and repo.db.query("SELECT * FROM repetitions") == []


def test_delete_removes_everything(repo, make_record):
    r = make_record()
    repo.save_session(r, analyzed("squat.normal").poses)
    repo.delete_session(r.id)
    for table in ("exercise_sessions", "repetitions", "aggregates", "pose_series", "events"):
        assert repo.db.query(f"SELECT * FROM {table}") == []  # noqa: S608
    with pytest.raises(StorageError):
        repo.session(r.id)


def test_filters(repo, make_record):
    now = datetime.now(UTC)
    for days, origin, sc in (
        (0, "video", "squat.normal"),
        (10, "camera", "squat.normal"),
        (1, "synthetic", "plank.hold"),
    ):
        repo.save_session(
            make_record(sc, id=new_id(), origin=DataOrigin(origin), started_at=now - timedelta(days=days))
        )
    everything = tuple(DataOrigin)
    assert len(repo.summaries(SessionFilter(origins=everything))) == 3
    assert len(repo.summaries()) == 2, "по умолчанию синтетика в историю не попадает"
    assert len(repo.summaries(SessionFilter(origins=everything, exercise_id="plank"))) == 1
    assert len(repo.summaries(SessionFilter(origins=everything, since=now - timedelta(days=5)))) == 2
    assert len(repo.summaries(SessionFilter(limit=1))) == 1


def test_sql_injection_in_filter_is_data(repo, make_record):
    repo.save_session(make_record())
    assert repo.summaries(SessionFilter(exercise_id="squat' OR '1'='1")) == []
    assert len(repo.summaries()) == 1


def test_purge_keeps_totals(repo, make_record):
    r = make_record()
    repo.save_session(r, analyzed("squat.normal").poses)
    assert repo.purge_series(30) == 0
    assert repo.purge_series(30, now=datetime.now(UTC) + timedelta(days=31)) == 1
    assert repo.poses(r.id) is None and repo.session(r.id).completed_reps == 5


def test_profiles_plans_configs_annotations(repo, make_record):
    p = UserProfile(name="Анна")
    repo.save_profile(p)
    plan = WorkoutPlan(title="П", exercises=[WorkoutExercise(exercise_id="squat", reps=5)])
    repo.save_plan(plan)
    plan.title = "Новое"
    repo.save_plan(plan)
    assert [x.title for x in repo.plans()] == ["Новое"]
    cfg = ExerciseConfiguration(exercise_id="squat", overrides={"count": 110})
    repo.save_config(cfg)
    assert repo.config("squat").overrides == {"count": 110}
    repo.delete_config("squat")
    assert repo.config("squat") is None
    ann = GroundTruthAnnotation(source_id="s", exercise_id="squat", annotator="а")
    repo.save_annotation(ann)
    assert repo.annotations("s")[0].id == ann.id and repo.annotations("t") == []
    r = make_record(profile_id=p.id)
    repo.save_session(r)
    repo.delete_profile(p.id)
    assert repo.session(r.id).profile_id is None
    assert repo.export_all()


def test_migration_from_first_version_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    old = Database(path, migrations=MIGRATIONS[:1])
    old.conn.execute("INSERT INTO profiles (id, name, created_at) VALUES ('p', 'Анна', '2026-01-01T00:00:00+00:00')")
    assert old.version == 1
    old.close()
    new = Database(path)
    assert new.version == SCHEMA_VERSION
    assert Repository(new).profiles()[0].name == "Анна"
    assert (tmp_path / f"old.before-v{SCHEMA_VERSION}.db").is_file()
    new.close()


def test_newer_foreign_and_corrupted_files(tmp_path):
    newer = tmp_path / "newer.db"
    Database(newer).close()
    c = sqlite3.connect(newer)
    c.execute("PRAGMA user_version = 99")
    c.close()
    foreign = tmp_path / "foreign.db"
    c = sqlite3.connect(foreign)
    c.execute("CREATE TABLE x (a)")
    c.close()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database" * 100)
    for path, code in ((newer, "AIC-DB-NEWER"), (foreign, "AIC-DB-FOREIGN"), (bad, "AIC-DB-CORRUPT")):
        with pytest.raises(StorageError) as e:
            Database(path)
        assert e.value.code == code


def test_backup_and_restore(repo, make_record, tmp_path):
    r = make_record()
    repo.save_session(r)
    copy = repo.db.backup(tmp_path / "copy.db")
    repo.delete_history()
    saved = repo.db.restore(copy)
    assert repo.session(r.id).id == r.id and saved.is_file()
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"garbage" * 500)
    with pytest.raises(StorageError):
        repo.db.restore(bad)
    assert repo.session(r.id).id == r.id


def test_restore_leaves_no_temporary_files(repo, tmp_path, monkeypatch):
    temp = tmp_path / "tmp"
    temp.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(temp))
    copy = repo.db.backup(tmp_path / "copy.db")
    repo.db.restore(copy)
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"garbage" * 500)
    with pytest.raises(StorageError):
        repo.db.restore(bad)
    assert list(temp.iterdir()) == []


def test_application_starts_after_database_corruption(paths, make_record):
    s = Services.create(paths, secrets=MemorySecretStore())
    s.repo.save_session(make_record())
    s.close()
    paths.database.write_bytes(b"xx" * 3000)
    s = Services.create(paths, secrets=MemorySecretStore())
    assert s.startup_warnings and s.repo.summaries() == []
    assert list(paths.database.parent.glob("*corrupted*"))
    s.close()


def test_analytics(services, make_record):
    now = datetime.now(UTC)
    a = services.analytics
    for days, sc in ((1, "squat.normal"), (2, "squat.single"), (20, "squat.normal"), (1, "plank.hold")):
        services.repo.save_session(make_record(sc, id=new_id(), started_at=now - timedelta(days=days)))
    flt = SessionFilter(origins=REAL_ORIGINS)
    o = a.overview(flt)
    assert o.sessions == 4 and o.completed_reps >= 10 and o.hold_seconds > 10
    assert dict(a.distribution(flt))["squat"] == o.completed_reps
    assert sum(n for _, n in a.reps_per_day(flt)) == o.completed_reps
    squat = SessionFilter(exercise_id="squat")
    assert len(a.amplitude_trend(squat)) == 3
    assert [p.at for p in a.amplitude_trend(squat)] == sorted(p.at for p in a.amplitude_trend(squat))
    c = a.compare(squat, days=7, now=now)
    assert c.current.sessions == 2
    empty = a.overview(SessionFilter(exercise_id="lunge"))
    assert empty.sessions == 0 and empty.usable_share is None
