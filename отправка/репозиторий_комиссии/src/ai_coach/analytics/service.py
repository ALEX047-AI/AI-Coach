"""Analytics Center: показатели только из сохранённых сеансов."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from ai_coach.domain.models import SessionSummary
from ai_coach.storage.repository import Repository, SessionFilter


@dataclass(frozen=True, slots=True)
class Overview:
    sessions: int
    workouts: int
    """Тренировки: сеансы одной программы считаются вместе, отдельные сеансы — по одному."""
    total_seconds: float
    completed_reps: int
    incomplete_reps: int
    deviations: int
    usable_share: float | None
    hold_seconds: float


@dataclass(frozen=True, slots=True)
class TrendPoint:
    at: datetime
    value: float
    session_id: str


@dataclass(frozen=True, slots=True)
class PeriodComparison:
    current: Overview
    previous: Overview
    comparable: bool
    warning: str


def _overview(rows: Sequence[SessionSummary]) -> Overview:
    frames = sum(r.frames_total for r in rows)
    grouped = {r.workout_session_id for r in rows if r.workout_session_id}
    single = sum(1 for r in rows if not r.workout_session_id)
    return Overview(
        len(rows),
        len(grouped) + single,
        sum(r.duration_s for r in rows),
        sum(r.completed_reps for r in rows if r.hold_seconds is None),
        sum(r.incomplete_reps for r in rows if r.hold_seconds is None),
        sum(r.deviations for r in rows),
        sum(r.frames_usable for r in rows) / frames if frames else None,
        sum(r.hold_seconds or 0.0 for r in rows),
    )


def mixed_configurations(rows: Sequence[SessionSummary]) -> list[str]:
    """Упражнения, сеансы которых посчитаны с разными порогами, детектором или фильтром."""
    seen: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for r in rows:
        seen[r.exercise_id].add((r.config_hash, r.detector))
    return sorted(ex for ex, configs in seen.items() if len(configs) > 1)


class AnalyticsService:
    def __init__(self, repo: Repository) -> None:
        self.repo = repo

    def sessions(self, flt: SessionFilter) -> list[SessionSummary]:
        return self.repo.summaries(flt)

    def overview(self, flt: SessionFilter) -> Overview:
        return _overview(self.repo.summaries(flt))

    def distribution(self, flt: SessionFilter) -> list[tuple[str, int]]:
        """Число завершённых повторений (для удержаний — интервалов) по упражнениям."""
        out: dict[str, int] = defaultdict(int)
        for r in self.repo.summaries(flt):
            out[r.exercise_id] += r.completed_reps
        return sorted(((k, v) for k, v in out.items() if v), key=lambda kv: (-kv[1], kv[0]))

    def deviations(self, flt: SessionFilter) -> list[tuple[str, int]]:
        return self.repo.event_counts(flt)

    def reps_per_day(self, flt: SessionFilter) -> list[tuple[date, int]]:
        """Повторения по календарным дням местного времени."""
        out: dict[date, int] = defaultdict(int)
        for r in self.repo.summaries(flt):
            if r.hold_seconds is None:
                out[r.started_at.astimezone().date()] += r.completed_reps
        return sorted(out.items())

    def _trend(self, flt: SessionFilter, pick: Callable[[SessionSummary], float | None]) -> list[TrendPoint]:
        points = [
            TrendPoint(r.started_at, value, r.id) for r in self.repo.summaries(flt) if (value := pick(r)) is not None
        ]
        return sorted(points, key=lambda p: p.at)

    def amplitude_trend(self, flt: SessionFilter) -> list[TrendPoint]:
        """Имеет смысл только для одного упражнения: у разных разные единицы."""
        if flt.exercise_id is None:
            return []
        return self._trend(flt, lambda r: r.mean_amplitude)

    def phase_trends(self, flt: SessionFilter) -> tuple[list[TrendPoint], list[TrendPoint]]:
        if flt.exercise_id is None:
            return [], []
        return (
            self._trend(flt, lambda r: r.mean_outbound_s),
            self._trend(flt, lambda r: r.mean_inbound_s),
        )

    def compare(self, flt: SessionFilter, *, days: int, now: datetime) -> PeriodComparison:
        """Последние ``days`` дней против предыдущих ``days`` дней."""
        middle = now - timedelta(days=days)
        current = self.repo.summaries(replace(flt, since=middle, until=now, limit=None))
        previous = self.repo.summaries(replace(flt, since=middle - timedelta(days=days), until=middle, limit=None))
        warning = ""
        if not current or not previous:
            warning = "В одном из периодов нет данных, сравнение невозможно."
        elif mixed_configurations([*current, *previous]):
            warning = (
                "Сеансы посчитаны с разными настройками анализа. Различие показателей может объясняться "
                "настройками, а не движением."
            )
        return PeriodComparison(
            _overview(current), _overview(previous), bool(current and previous and not warning), warning
        )
