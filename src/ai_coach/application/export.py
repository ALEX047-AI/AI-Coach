"""Экспорт результатов: JSON, CSV и самодостаточный HTML-отчёт."""

from __future__ import annotations

import csv
import html
import io
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from ai_coach import __version__
from ai_coach.biomechanics.measurements import measurement_label
from ai_coach.domain.enums import RepStatus, Side, Unit
from ai_coach.domain.models import ExerciseSession
from ai_coach.domain.motion import MotionSample
from ai_coach.exercises.library import EXERCISES
from ai_coach.feedback.catalog import event_title
from ai_coach.feedback.engine import format_value
from ai_coach.infrastructure.fileio import atomic_write

DISCLAIMER = (
    "AI-Coach не является медицинским изделием и не заменяет тренера. Углы измерены в плоскости кадра с одной "
    "камеры; пороги — инженерные параметры прототипа."
)


def session_json(session: ExerciseSession) -> str:
    data = {"schema": "ai-coach/session", "version": 1, "session": session.model_dump(mode="json")}
    # Полный путь к видео раскрывает имя пользователя компьютера, поэтому в файл попадает только имя.
    path = data["session"]["video_path"]  # type: ignore[index]
    if path:
        data["session"]["video_path"] = Path(str(path)).name  # type: ignore[index]
    return json.dumps(data, ensure_ascii=False, indent=2)


def _cell(value: object) -> object:
    """Значение, начинающееся с =, +, -, @, табличный редактор исполнил бы как формулу."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return "" if value is None else value


def reps_csv(session: ExerciseSession) -> str:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\n")
    w.writerow(
        [
            "index",
            "status",
            "side",
            "start_s",
            "end_s",
            "duration_s",
            "peak_time_s",
            "peak_value",
            "rest_value",
            "amplitude",
            "unit",
            "outbound_s",
            "peak_s",
            "inbound_s",
            "confidence",
        ]
    )
    for r in session.reps:
        numbers = [r.started_at, r.ended_at, r.duration, r.peak_time, r.peak_value, r.rest_value, r.amplitude]
        tail = [r.outbound_s, r.peak_s, r.inbound_s, r.confidence]
        w.writerow(
            [r.index, r.status, r.side]
            + ["" if v is None else round(v, 4) for v in numbers]
            + [r.unit]
            + ["" if v is None else round(v, 4) for v in tail]
        )
    return out.getvalue()


def measurements_csv(samples: Sequence[MotionSample], names: Sequence[str]) -> str:
    """Ряд измерений. Недоступное значение остаётся пустой ячейкой, рядом указан статус."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\n")
    w.writerow(["time_s", *[c for n in names for c in (n, f"{n}_validity", f"{n}_confidence")]])
    for s in samples:
        row: list[object] = [round(s.media_time, 4)]
        for n in names:
            m = s.values.get(n)
            if m is None or m.value is None:
                row += ["", "unavailable", ""]
            else:
                row += [round(m.value, 4), m.validity.value, round(m.confidence, 3)]
        w.writerow([_cell(c) for c in row])
    return out.getvalue()


def _svg_chart(samples: Sequence[MotionSample], measure: str, session: ExerciseSession) -> str:
    """График основного измерения встроенным SVG; разрывы данных остаются разрывами линии."""
    pts = [(s.media_time, s.get(measure)) for s in samples]
    values = [v for _, v in pts if v is not None]
    if len(values) < 2:
        return "<p>Для графика недостаточно измерений.</p>"
    t0, t1 = pts[0][0], pts[-1][0]
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.08 or 1.0
    lo, hi = lo - pad, hi + pad
    w, h, left, bottom = 960, 260, 48, 24

    def x(t: float) -> float:
        return left + (t - t0) / max(t1 - t0, 1e-9) * (w - left - 8)

    def y(v: float) -> float:
        return 8 + (hi - v) / (hi - lo) * (h - bottom - 8)

    path, pen = [], False
    step = max(1, len(pts) // 2400)
    for t, v in pts[::step]:
        if v is None:
            pen = False
            continue
        path.append(f"{'L' if pen else 'M'}{x(t):.1f},{y(v):.1f}")
        pen = True
    bands = "".join(
        f'<rect x="{x(r.started_at):.1f}" y="8" width="{max(1.0, x(r.ended_at) - x(r.started_at)):.1f}" '
        f'height="{h - bottom - 8}" class="{"ok" if r.status == "complete" else "bad"}"/>'
        for r in session.reps
    )
    ticks = "".join(
        f'<text x="{left - 6}" y="{y(v):.1f}" text-anchor="end">{v:.4g}</text>'
        f'<line x1="{left}" x2="{w - 8}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/>'
        for v in (lo + (hi - lo) * k / 4 for k in range(5))
    )
    times = "".join(
        f'<text x="{x(t):.1f}" y="{h - 6}" text-anchor="middle">{t:.1f} с</text>'
        for t in (t0 + (t1 - t0) * k / 6 for k in range(7))
    )
    label = html.escape(measurement_label(measure))
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{label}">{bands}{ticks}{times}'
        f'<path d="{" ".join(path)}" class="line"/></svg>'
    )


_CSS = """body{font:15px/1.5 "Segoe UI",Inter,system-ui,sans-serif;color:#0f172a;background:#fff;max-width:1000px;
margin:32px auto;padding:0 20px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:28px 0 8px}
table{border-collapse:collapse;width:100%}td,th{padding:6px 10px;border-bottom:1px solid #e2e8f0;text-align:left}
.meta{color:#475569}.note{background:#fef3c7;border-left:4px solid #b45309;padding:10px 14px;margin:16px 0}
svg{width:100%;height:auto}svg text{font-size:11px;fill:#475569;dominant-baseline:middle}.grid{stroke:#e2e8f0}
.line{fill:none;stroke:#0369a1;stroke-width:2}.ok{fill:#d9f99d66}.bad{fill:#fecaca66}"""


def html_report(session: ExerciseSession, samples: Sequence[MotionSample] | None = None) -> str:
    ex = EXERCISES.get(session.exercise_id)
    name = html.escape(ex.name if ex else session.exercise_id)

    def value(v: float | None, unit: str) -> str:
        return "—" if v is None else html.escape(format_value(v, Unit(unit)))

    reps = "".join(
        f"<tr><td>{r.index}</td><td>{RepStatus(r.status).label}</td><td>{Side(r.side).label}</td>"
        f"<td>{r.started_at:.2f} с</td><td>{r.duration:.2f} с</td><td>{value(r.peak_value, r.unit)}</td>"
        f"<td>{value(r.amplitude, r.unit)}</td></tr>"
        for r in session.reps
    )
    counts = Counter(e.code for e in session.events if e.category == "deviation")
    events = "".join(f"<tr><td>{html.escape(event_title(c))}</td><td>{n}</td></tr>" for c, n in counts.most_common())
    synthetic = (
        '<p class="note">Синтетические данные: последовательность создана программой, это не запись реальной '
        "тренировки.</p>"
        if not session.origin.is_real
        else ""
    )
    limits = "".join(f"<li>{html.escape(x)}</li>" for x in (ex.limitations if ex else ()))
    chart = _svg_chart(samples, ex.primary, session) if samples and ex else "<p>Подробный ряд не сохранён.</p>"
    share = session.usable_share
    config = "".join(
        f"<tr><td>{html.escape(p.label)}</td><td>"
        f"{html.escape(format_value(session.config_values.get(p.name, p.default), p.unit))}</td></tr>"
        for p in (ex.parameters if ex else ())
    )
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>AI-Coach: {name}</title>
<style>{_CSS}</style><h1>{name}</h1>
<p class="meta">{session.started_at.astimezone():%d.%m.%Y %H:%M} · {html.escape(session.origin.label)} ·
{html.escape(session.source_label)}</p>{synthetic}
<table><tr><th>Завершено</th><th>Не завершено</th><th>Длительность</th><th>Пригодных кадров</th></tr>
<tr><td>{session.completed_reps}</td><td>{session.incomplete_reps}</td><td>{session.duration_s:.1f} с</td>
<td>{"—" if share is None else f"{share:.0%}"}</td></tr></table>
<h2>{html.escape(measurement_label(ex.primary)) if ex else "Измерения"}</h2>{chart}
<h2>Повторения</h2><table><tr><th>№</th><th>Статус</th><th>Сторона</th><th>Начало</th><th>Длительность</th>
<th>Крайнее значение</th><th>Амплитуда</th></tr>{reps or '<tr><td colspan="7">Повторений нет</td></tr>'}</table>
<h2>Наблюдаемые отклонения</h2><table>{events or "<tr><td>Не зарегистрированы</td></tr>"}</table>
<h2>Конфигурация анализа</h2><p class="meta">Детектор: {html.escape(session.detector)}
{html.escape(session.model_id)} · фильтр: {session.filter_kind.label} · профиль:
{html.escape(session.config_profile)} · {session.config_hash} · AI-Coach {html.escape(session.app_version)}</p>
<table>{config}</table><h2>Ограничения</h2><ul>{limits}</ul><p class="note">{DISCLAIMER}</p>
<p class="meta">Отчёт создан AI-Coach {__version__}</p></html>"""


def export_session(
    session: ExerciseSession, target: Path, fmt: str, samples: Sequence[MotionSample] | None = None
) -> Path:
    """Форматы: ``json``, ``csv`` (повторения), ``series`` (ряд измерений), ``html``."""
    ex = EXERCISES.get(session.exercise_id)
    if fmt == "json":
        text = session_json(session)
    elif fmt == "csv":
        text = "\ufeff" + reps_csv(session)  # BOM: Excel иначе откроет кириллицу в неверной кодировке
    elif fmt == "series":
        text = measurements_csv(samples or [], ex.measurements if ex else [])
    elif fmt == "html":
        text = html_report(session, samples)
    else:
        raise ValueError(f"неизвестный формат {fmt}")
    return atomic_write(target, text)
