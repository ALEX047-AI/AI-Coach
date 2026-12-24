"""Репозиторий: сущности ↔ таблицы. Все запросы параметризованы."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from ai_coach.domain.enums import DataOrigin
from ai_coach.domain.errors import StorageError
from ai_coach.domain.models import (
    BenchmarkResult,
    EventRecord,
    ExerciseConfiguration,
    ExerciseSession,
    GroundTruthAnnotation,
    MeasurementAggregate,
    RepRecord,
    ResearchExperiment,
    SessionSummary,
    UserProfile,
    WorkoutPlan,
    WorkoutSession,
    utc_now,
)
from ai_coach.domain.motion import PoseFrame
from ai_coach.storage.database import Database
from ai_coach.vision.pose_io import pack_poses, unpack_poses

REAL_ORIGINS = (DataOrigin.CAMERA, DataOrigin.VIDEO)


def _iso(value: datetime) -> str:
    """UTC в фиксированном формате: строки сравниваются так же, как моменты времени."""
    return value.astimezone(UTC).isoformat(timespec="microseconds")


@dataclass(frozen=True, slots=True)
class SessionFilter:
    """Фильтр истории. По умолчанию — только реальные данные."""

    since: datetime | None = None
    until: datetime | None = None
    exercise_id: str | None = None
    origins: tuple[DataOrigin, ...] = REAL_ORIGINS
    profile_id: str | None = None
    config_hash: str | None = None
    session_id: str | None = None
    limit: int | None = None

    def where(self) -> tuple[str, list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        clauses.append(f"s.origin IN ({','.join('?' * len(self.origins))})" if self.origins else "0")
        params.extend(o.value for o in self.origins)
        for value, clause in (
            (_iso(self.since) if self.since else None, "s.started_at >= ?"),
            (_iso(self.until) if self.until else None, "s.started_at < ?"),
            (self.exercise_id, "s.exercise_id = ?"),
            (self.profile_id, "s.profile_id = ?"),
            (self.config_hash, "s.config_hash = ?"),
            (self.session_id, "s.id = ?"),
        ):
            if value is not None:
                clauses.append(clause)
                params.append(value)
        return " AND ".join(clauses), params


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # --- Профили ---
    def save_profile(self, p: UserProfile) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO profiles VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "name=excluded.name, goal=excluded.goal, share_goal_with_ai=excluded.share_goal_with_ai",
                (p.id, p.name, p.goal, int(p.share_goal_with_ai), _iso(p.created_at)),
            )

    def profiles(self) -> list[UserProfile]:
        rows = self.db.query("SELECT * FROM profiles ORDER BY created_at")
        return [
            UserProfile.model_validate({**dict(r), "share_goal_with_ai": bool(r["share_goal_with_ai"])}) for r in rows
        ]

    def profile(self, profile_id: str | None) -> UserProfile | None:
        return next((p for p in self.profiles() if p.id == profile_id), None)

    def delete_profile(self, profile_id: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))

    # --- Конфигурации упражнений ---
    def save_config(self, cfg: ExerciseConfiguration) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO exercise_configs VALUES (?,?,?,?)",
                (cfg.exercise_id, cfg.profile, cfg.version, json.dumps(cfg.overrides, sort_keys=True)),
            )

    def config(self, exercise_id: str, profile: str = "default") -> ExerciseConfiguration | None:
        rows = self.db.query(
            "SELECT * FROM exercise_configs WHERE exercise_id = ? AND profile = ?", (exercise_id, profile)
        )
        if not rows:
            return None
        r = rows[0]
        return ExerciseConfiguration(
            exercise_id=r["exercise_id"],
            profile=r["profile"],
            version=r["version"],
            overrides=json.loads(r["overrides"]),
        )

    def delete_config(self, exercise_id: str, profile: str = "default") -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM exercise_configs WHERE exercise_id = ? AND profile = ?", (exercise_id, profile))

    # --- Программы тренировок ---
    def save_plan(self, plan: WorkoutPlan) -> None:
        plan.updated_at = utc_now()
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO workout_plans VALUES (?,?,?,?,?)",
                (plan.id, plan.title, plan.origin.value, plan.model_dump_json(), _iso(plan.updated_at)),
            )

    def plans(self) -> list[WorkoutPlan]:
        rows = self.db.query("SELECT payload FROM workout_plans ORDER BY updated_at DESC")
        return [WorkoutPlan.model_validate_json(r["payload"]) for r in rows]

    def delete_plan(self, plan_id: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM workout_plans WHERE id = ?", (plan_id,))

    # --- Тренировки ---
    def save_workout_session(self, w: WorkoutSession) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO workout_sessions VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                "ended_at=excluded.ended_at, completed=excluded.completed, completed_sets=excluded.completed_sets",
                (
                    w.id,
                    w.plan_id,
                    w.plan_title,
                    w.profile_id,
                    _iso(w.started_at),
                    _iso(w.ended_at) if w.ended_at else None,
                    int(w.completed),
                    w.planned_sets,
                    w.completed_sets,
                ),
            )

    def workout_sessions(self) -> list[WorkoutSession]:
        rows = self.db.query("SELECT * FROM workout_sessions ORDER BY started_at DESC")
        return [WorkoutSession.model_validate({**dict(r), "completed": bool(r["completed"])}) for r in rows]

    # --- Сеансы анализа ---
    def save_session(self, s: ExerciseSession, poses: Sequence[PoseFrame] | None = None) -> None:
        """Сеанс, повторения, события и ряд поз сохраняются одной транзакцией."""
        with self.db.transaction() as c:
            c.execute(
                "INSERT INTO exercise_sessions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    s.id,
                    s.exercise_id,
                    s.profile_id,
                    s.workout_session_id,
                    s.set_index,
                    s.origin.value,
                    s.source_label,
                    _iso(s.started_at),
                    s.duration_s,
                    s.frames_total,
                    s.frames_usable,
                    s.detector,
                    s.model_id,
                    s.filter_kind.value,
                    s.config_profile,
                    s.config_hash,
                    json.dumps(s.config_values, sort_keys=True),
                    s.app_version,
                    s.video_path,
                    s.notes,
                ),
            )
            c.executemany(
                "INSERT INTO repetitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        s.id,
                        r.index,
                        r.status,
                        r.side,
                        r.started_at,
                        r.ended_at,
                        r.peak_time,
                        r.peak_value,
                        r.rest_value,
                        r.unit,
                        r.outbound_s,
                        r.peak_s,
                        r.inbound_s,
                        r.return_s,
                        r.confidence,
                        json.dumps(r.extra),
                    )
                    for r in s.reps
                ],
            )
            c.executemany(
                "INSERT INTO events (session_id, code, category, media_time, ended_at, observed, expected_min, "
                "expected_max, unit, confidence, rep_index, side) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        s.id,
                        e.code,
                        e.category,
                        e.media_time,
                        e.ended_at,
                        e.observed,
                        e.expected_min,
                        e.expected_max,
                        e.unit,
                        e.confidence,
                        e.rep_index,
                        e.side,
                    )
                    for e in s.events
                ],
            )
            c.executemany(
                "INSERT INTO aggregates VALUES (?,?,?,?,?,?,?,?)",
                [
                    (s.id, a.name, a.unit, a.minimum, a.maximum, a.mean, a.valid_samples, a.total_samples)
                    for a in s.aggregates
                ],
            )
            if poses:
                c.execute(
                    "INSERT INTO pose_series VALUES (?,?,?,?)",
                    (s.id, _iso(utc_now()), len(poses), pack_poses(poses)),
                )

    def session(self, session_id: str) -> ExerciseSession:
        rows = self.db.query("SELECT * FROM exercise_sessions WHERE id = ?", (session_id,))
        if not rows:
            raise StorageError(f"сеанс {session_id} не найден", user_message="Сеанс не найден: он мог быть удалён.")
        data = dict(rows[0])
        data["config_values"] = json.loads(data["config_values"])
        reps = self.db.query("SELECT * FROM repetitions WHERE session_id = ? ORDER BY idx", (session_id,))
        events = self.db.query("SELECT * FROM events WHERE session_id = ? ORDER BY media_time, id", (session_id,))
        aggs = self.db.query("SELECT * FROM aggregates WHERE session_id = ? ORDER BY name", (session_id,))

        def strip(row: Any, *drop: str) -> dict[str, Any]:
            return {k: v for k, v in dict(row).items() if k not in ("session_id", *drop)}

        data["reps"] = [
            RepRecord.model_validate({**strip(r, "idx"), "index": r["idx"], "extra": json.loads(r["extra"])})
            for r in reps
        ]
        data["events"] = [EventRecord.model_validate(strip(r, "id")) for r in events]
        data["aggregates"] = [MeasurementAggregate.model_validate(strip(r)) for r in aggs]
        return ExerciseSession.model_validate(data)

    def summaries(self, flt: SessionFilter | None = None) -> list[SessionSummary]:
        flt = flt or SessionFilter()
        where, params = flt.where()
        # Условие собрано из постоянных фрагментов SessionFilter.where, значения переданы параметрами.
        sql = f"""
            SELECT s.id, s.exercise_id, s.profile_id, s.workout_session_id, s.origin, s.source_label,
                   s.started_at, s.duration_s, s.frames_total, s.frames_usable, s.config_hash,
                   s.config_profile, s.detector,
                   coalesce(r.done, 0) AS completed_reps, coalesce(r.part, 0) AS incomplete_reps,
                   coalesce(e.n, 0) AS deviations,
                   r.amp AS mean_amplitude, r.outb AS mean_outbound_s, r.inb AS mean_inbound_s,
                   r.unit AS amplitude_unit, r.hold AS hold_seconds
            FROM exercise_sessions s
            LEFT JOIN (
                SELECT session_id, sum(status = 'complete') AS done, sum(status = 'incomplete') AS part,
                       avg(CASE WHEN status = 'complete' THEN abs(peak_value - rest_value) END) AS amp,
                       avg(CASE WHEN status = 'complete' THEN outbound_s END) AS outb,
                       avg(CASE WHEN status = 'complete' THEN inbound_s END) AS inb,
                       max(unit) AS unit,
                       sum(CASE WHEN rest_value IS NULL THEN peak_s END) AS hold
                FROM repetitions GROUP BY session_id
            ) r ON r.session_id = s.id
            LEFT JOIN (
                SELECT session_id, count(*) AS n FROM events WHERE category = 'deviation' GROUP BY session_id
            ) e ON e.session_id = s.id
            WHERE {where} ORDER BY s.started_at DESC, s.id
        """  # noqa: S608
        if flt.limit is not None:
            sql += " LIMIT ?"
            params.append(flt.limit)
        return [SessionSummary.model_validate(dict(r)) for r in self.db.query(sql, tuple(params))]

    def event_counts(self, flt: SessionFilter | None = None) -> list[tuple[str, int]]:
        where, params = (flt or SessionFilter()).where()
        rows = self.db.query(
            f"SELECT e.code AS code, count(*) AS n FROM events e JOIN exercise_sessions s ON s.id = e.session_id "  # noqa: S608
            f"WHERE e.category = 'deviation' AND {where} GROUP BY e.code ORDER BY n DESC, e.code",
            tuple(params),
        )
        return [(r["code"], r["n"]) for r in rows]

    def config_hashes(self, exercise_id: str | None = None) -> list[tuple[str, str]]:
        sql = "SELECT DISTINCT config_hash, config_profile FROM exercise_sessions"
        params: tuple[object, ...] = ()
        if exercise_id:
            sql, params = sql + " WHERE exercise_id = ?", (exercise_id,)
        return [(r["config_hash"], r["config_profile"]) for r in self.db.query(sql, params)]

    def poses(self, session_id: str) -> list[PoseFrame] | None:
        rows = self.db.query("SELECT data FROM pose_series WHERE session_id = ?", (session_id,))
        return unpack_poses(rows[0]["data"]) if rows else None

    def set_notes(self, session_id: str, notes: str) -> None:
        with self.db.transaction() as c:
            c.execute("UPDATE exercise_sessions SET notes = ? WHERE id = ?", (notes[:2000], session_id))

    def delete_session(self, session_id: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM exercise_sessions WHERE id = ?", (session_id,))

    def delete_history(self) -> int:
        """Удаляет все сеансы и тренировки. Профили, программы и настройки остаются."""
        with self.db.transaction() as c:
            n = c.execute("DELETE FROM exercise_sessions").rowcount
            c.execute("DELETE FROM workout_sessions")
        self.db.vacuum()
        return int(n)

    def purge_series(self, retention_days: int, *, now: datetime | None = None) -> int:
        """Удаляет подробные ряды поз старше срока хранения. Итоги сеансов остаются."""
        border = (now or utc_now()) - timedelta(days=retention_days)
        with self.db.transaction() as c:
            return int(c.execute("DELETE FROM pose_series WHERE created_at < ?", (_iso(border),)).rowcount)

    def storage_stats(self) -> dict[str, int]:
        row = self.db.query(
            "SELECT (SELECT count(*) FROM exercise_sessions) AS sessions, "
            "(SELECT count(*) FROM pose_series) AS series, "
            "(SELECT coalesce(sum(length(data)), 0) FROM pose_series) AS series_bytes"
        )[0]
        size = self.db.path.stat().st_size if self.db.path and self.db.path.exists() else 0
        return {**{k: int(row[k]) for k in row.keys()}, "database_bytes": size}  # noqa: SIM118 — sqlite3.Row

    # --- Исследования ---
    def save_experiment(self, e: ResearchExperiment) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO experiments VALUES (?,?,?,?,?,?)",
                (e.id, e.title, e.kind.value, e.status, _iso(e.created_at), e.model_dump_json()),
            )

    def experiments(self) -> list[ResearchExperiment]:
        rows = self.db.query("SELECT payload FROM experiments ORDER BY created_at DESC")
        return [ResearchExperiment.model_validate_json(r["payload"]) for r in rows]

    def delete_experiment(self, experiment_id: str) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM experiments WHERE id = ?", (experiment_id,))

    def save_annotation(self, a: GroundTruthAnnotation) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO annotations VALUES (?,?,?,?,?)",
                (a.id, a.source_id, a.exercise_id, _iso(a.created_at), a.model_dump_json()),
            )

    def annotations(self, source_id: str | None = None) -> list[GroundTruthAnnotation]:
        if source_id is None:
            rows = self.db.query("SELECT payload FROM annotations ORDER BY created_at DESC")
        else:
            rows = self.db.query(
                "SELECT payload FROM annotations WHERE source_id = ? ORDER BY created_at DESC", (source_id,)
            )
        return [GroundTruthAnnotation.model_validate_json(r["payload"]) for r in rows]

    def save_benchmark(self, b: BenchmarkResult) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO benchmarks VALUES (?,?,?,?)",
                (b.id, _iso(b.created_at), b.scenario, b.model_dump_json()),
            )

    def benchmarks(self) -> list[BenchmarkResult]:
        rows = self.db.query("SELECT payload FROM benchmarks ORDER BY created_at DESC")
        return [BenchmarkResult.model_validate_json(r["payload"]) for r in rows]

    def save_video_metadata(
        self,
        sha256: str,
        label: str,
        width: int,
        height: int,
        fps: float | None,
        frames: int | None,
        duration: float | None,
        codec: str,
    ) -> None:
        with self.db.transaction() as c:
            c.execute(
                "INSERT OR REPLACE INTO video_metadata VALUES (?,?,?,?,?,?,?,?,?)",
                (sha256, label, width, height, fps, frames, duration, codec, _iso(utc_now())),
            )

    def video_metadata(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.query("SELECT * FROM video_metadata ORDER BY added_at DESC")]

    # --- Экспорт всех данных пользователя ---
    def export_all(self) -> dict[str, Any]:
        every = SessionFilter(origins=tuple(DataOrigin))
        return {
            "schema": "ai-coach/user-data",
            "version": 1,
            "exported_at": _iso(utc_now()),
            "profiles": [p.model_dump(mode="json") for p in self.profiles()],
            "plans": [p.model_dump(mode="json") for p in self.plans()],
            "workout_sessions": [w.model_dump(mode="json") for w in self.workout_sessions()],
            "exercise_sessions": [self.session(s.id).model_dump(mode="json") for s in self.summaries(every)],
            "experiments": [e.model_dump(mode="json") for e in self.experiments()],
            "annotations": [a.model_dump(mode="json") for a in self.annotations()],
            "video_metadata": self.video_metadata(),
        }
