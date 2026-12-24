"""SQLite: соединение, версии схемы, миграции, резервные копии."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from ai_coach.domain.errors import StorageError
from ai_coach.infrastructure.logging import get_logger

log = get_logger("storage")
APPLICATION_ID = 0x41494343  # «AICC»: отличает базу AI-Coach от чужого файла SQLite

# Миграции только добавляются. Номер последней — текущая версия схемы (PRAGMA user_version).
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE profiles (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        goal TEXT NOT NULL DEFAULT '',
        share_goal_with_ai INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    );
    CREATE TABLE exercise_configs (
        exercise_id TEXT NOT NULL,
        profile TEXT NOT NULL,
        version INTEGER NOT NULL,
        overrides TEXT NOT NULL,
        PRIMARY KEY (exercise_id, profile)
    );
    CREATE TABLE workout_plans (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        origin TEXT NOT NULL,
        payload TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE workout_sessions (
        id TEXT PRIMARY KEY,
        plan_id TEXT,
        plan_title TEXT NOT NULL,
        profile_id TEXT REFERENCES profiles(id) ON DELETE SET NULL,
        started_at TEXT NOT NULL,
        ended_at TEXT,
        completed INTEGER NOT NULL,
        planned_sets INTEGER NOT NULL,
        completed_sets INTEGER NOT NULL
    );
    CREATE TABLE exercise_sessions (
        id TEXT PRIMARY KEY,
        exercise_id TEXT NOT NULL,
        profile_id TEXT REFERENCES profiles(id) ON DELETE SET NULL,
        workout_session_id TEXT REFERENCES workout_sessions(id) ON DELETE SET NULL,
        set_index INTEGER,
        origin TEXT NOT NULL,
        source_label TEXT NOT NULL,
        started_at TEXT NOT NULL,
        duration_s REAL NOT NULL,
        frames_total INTEGER NOT NULL,
        frames_usable INTEGER NOT NULL,
        detector TEXT NOT NULL,
        model_id TEXT NOT NULL,
        filter_kind TEXT NOT NULL,
        config_profile TEXT NOT NULL,
        config_hash TEXT NOT NULL,
        config_values TEXT NOT NULL,
        app_version TEXT NOT NULL,
        video_path TEXT,
        notes TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX idx_sessions_started ON exercise_sessions(started_at);
    CREATE INDEX idx_sessions_exercise ON exercise_sessions(exercise_id, started_at);
    CREATE TABLE repetitions (
        session_id TEXT NOT NULL REFERENCES exercise_sessions(id) ON DELETE CASCADE,
        idx INTEGER NOT NULL,
        status TEXT NOT NULL,
        side TEXT NOT NULL,
        started_at REAL NOT NULL,
        ended_at REAL NOT NULL,
        peak_time REAL,
        peak_value REAL,
        rest_value REAL,
        unit TEXT NOT NULL,
        outbound_s REAL,
        peak_s REAL,
        inbound_s REAL,
        return_s REAL,
        confidence REAL NOT NULL,
        extra TEXT NOT NULL,
        PRIMARY KEY (session_id, idx)
    ) WITHOUT ROWID;
    CREATE TABLE events (
        id INTEGER PRIMARY KEY,
        session_id TEXT NOT NULL REFERENCES exercise_sessions(id) ON DELETE CASCADE,
        code TEXT NOT NULL,
        category TEXT NOT NULL,
        media_time REAL NOT NULL,
        ended_at REAL,
        observed REAL,
        expected_min REAL,
        expected_max REAL,
        unit TEXT,
        confidence REAL NOT NULL,
        rep_index INTEGER,
        side TEXT NOT NULL
    );
    CREATE INDEX idx_events_session ON events(session_id);
    CREATE INDEX idx_events_code ON events(code);
    CREATE TABLE aggregates (
        session_id TEXT NOT NULL REFERENCES exercise_sessions(id) ON DELETE CASCADE,
        name TEXT NOT NULL,
        unit TEXT NOT NULL,
        minimum REAL NOT NULL,
        maximum REAL NOT NULL,
        mean REAL NOT NULL,
        valid_samples INTEGER NOT NULL,
        total_samples INTEGER NOT NULL,
        PRIMARY KEY (session_id, name)
    ) WITHOUT ROWID;
    CREATE TABLE pose_series (
        session_id TEXT PRIMARY KEY REFERENCES exercise_sessions(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL,
        frames INTEGER NOT NULL,
        data BLOB NOT NULL
    );
    """,
    """
    CREATE TABLE experiments (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        payload TEXT NOT NULL
    );
    CREATE TABLE annotations (
        id TEXT PRIMARY KEY,
        source_id TEXT NOT NULL,
        exercise_id TEXT NOT NULL,
        created_at TEXT NOT NULL,
        payload TEXT NOT NULL
    );
    CREATE INDEX idx_annotations_source ON annotations(source_id);
    CREATE TABLE benchmarks (
        id TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        scenario TEXT NOT NULL,
        payload TEXT NOT NULL
    );
    CREATE TABLE video_metadata (
        sha256 TEXT PRIMARY KEY,
        label TEXT NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        fps REAL,
        frame_count INTEGER,
        duration REAL,
        codec TEXT NOT NULL,
        added_at TEXT NOT NULL
    );
    """,
)

SCHEMA_VERSION = len(MIGRATIONS)


def _statements(script: str) -> list[str]:
    return [s.strip() for s in script.split(";") if s.strip()]


class Database:
    """Одно соединение на приложение; доступ из рабочих потоков упорядочен блокировкой."""

    def __init__(self, path: Path | str, *, migrations: tuple[str, ...] = MIGRATIONS) -> None:
        self.path = Path(path) if str(path) != ":memory:" else None
        self._lock = threading.RLock()
        self._migrations = migrations
        self._conn: sqlite3.Connection | None = None
        self._depth = 0
        self._open(str(path))

    def _open(self, target: str) -> None:
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(target, check_same_thread=False, isolation_level=None, timeout=10)
        except sqlite3.Error as exc:
            raise StorageError(f"открытие базы: {exc}") from exc
        try:
            conn.row_factory = sqlite3.Row
            check = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
            if check != "ok":
                raise sqlite3.DatabaseError(check)
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            self._conn = conn
            self._migrate()
        except sqlite3.DatabaseError as exc:
            conn.close()
            self._conn = None
            raise StorageError(
                f"база повреждена: {exc}",
                code="AIC-DB-CORRUPT",
                user_message="Файл базы данных повреждён.",
                action="Восстановите базу из резервной копии или начните с новой: повреждённый файл сохранится.",
                context={"path": target},
            ) from exc
        except StorageError:
            conn.close()
            self._conn = None
            raise

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StorageError("соединение с базой закрыто")
        return self._conn

    @property
    def version(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        current = self.version
        target = len(self._migrations)
        if current > target:
            raise StorageError(
                f"версия схемы {current} новее поддерживаемой {target}",
                code="AIC-DB-NEWER",
                user_message="База создана более новой версией AI-Coach.",
                action="Обновите приложение. Файл базы не изменён.",
            )
        app_id = int(self.conn.execute("PRAGMA application_id").fetchone()[0])
        has_tables = self.conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0
        if has_tables and app_id != APPLICATION_ID:
            raise StorageError(
                "файл SQLite принадлежит другому приложению",
                code="AIC-DB-FOREIGN",
                user_message="Выбранный файл не является базой AI-Coach.",
                action="Выберите другой файл.",
            )
        if 0 < current < target and self.path is not None:
            self.backup(self.path.with_name(f"{self.path.stem}.before-v{target}.db"))
        for number in range(current, target):
            with self.transaction() as c:
                for statement in _statements(self._migrations[number]):
                    c.execute(statement)
                c.execute(f"PRAGMA user_version = {number + 1}")
                c.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            log.info("миграция базы", extra={"context": {"version": number + 1}})

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Транзакция с откатом. Вложенный вызов присоединяется к внешней."""
        with self._lock:
            conn = self.conn
            outer = self._depth == 0
            self._depth += 1
            try:
                if outer:
                    conn.execute("BEGIN IMMEDIATE")
                yield conn
                if outer:
                    conn.execute("COMMIT")
            except BaseException as exc:
                if outer and conn.in_transaction:
                    conn.execute("ROLLBACK")
                if isinstance(exc, sqlite3.Error):
                    raise StorageError(f"запись в базу: {exc}") from exc
                raise
            finally:
                self._depth -= 1

    def query(self, sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            try:
                return self.conn.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise StorageError(f"чтение базы: {exc}") from exc

    def backup(self, target: Path) -> Path:
        """Согласованная копия средствами SQLite (учитывает WAL)."""
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self._lock:
                copy = sqlite3.connect(str(target))
                try:
                    self.conn.backup(copy)
                finally:
                    copy.close()
        except sqlite3.Error as exc:
            raise StorageError(f"резервная копия: {exc}", user_message="Не удалось создать копию базы.") from exc
        return target

    def restore(self, source: Path) -> Path | None:
        """Заменяет содержимое базы копией. Сначала копия проверяется, затем сохраняется текущая база."""
        source = Path(source)
        if not source.is_file():
            raise StorageError(f"копия не найдена: {source}", user_message="Файл резервной копии не найден.")
        saved: Path | None = None
        with self._lock:
            source_copy = self._temporary_copy(source)
            probe: Database | None = None
            try:
                probe = Database(source_copy)
                if self.path is not None:
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    saved = self.backup(self.path.with_name(f"{self.path.stem}.before-restore-{stamp}.db"))
                probe.conn.backup(self.conn)
            except sqlite3.Error as exc:
                raise StorageError(f"восстановление: {exc}") from exc
            finally:
                if probe is not None:
                    probe.close()
                shutil.rmtree(source_copy.parent, ignore_errors=True)
        return saved

    @staticmethod
    def _temporary_copy(source: Path) -> Path:
        folder = Path(tempfile.mkdtemp(prefix="ai-coach-restore-"))
        return Path(shutil.copy2(source, folder / "probe.db"))

    def vacuum(self) -> None:
        with self._lock:
            self.conn.execute("VACUUM")

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                finally:
                    self._conn.close()
                    self._conn = None


def set_aside_corrupted(path: Path) -> Path:
    """Переименовывает повреждённую базу, чтобы начать новую, не теряя старый файл."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.stem}.corrupted-{stamp}.db")
    path.replace(target)
    for suffix in ("-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    return target
