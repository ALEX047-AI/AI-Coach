/** Два графика веб-версии: столбцы повторений и линия основного измерения. Один ряд, одна ось. */
import { useState } from "preact/hooks";
import type { SessionRecord } from "../core/session";
import { shortDate, t, value } from "../app/i18n";
import type { Unit } from "../core/catalog";

/** На телефоне график уже, а подписи остаются того же размера. */
const W = typeof innerWidth === "number" && innerWidth < 600 ? 340 : 640;
const H = 200;
const L = 40;
const B = 24;

export function niceTicks(max: number, count = 4): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = Math.max(1, [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw)!);
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

export function DayBars({ rows, days }: { rows: SessionRecord[]; days: number }) {
  const [active, setActive] = useState<number | null>(null);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const bars = Array.from({ length: days }, (_, i) => {
    const day = new Date(today);
    day.setDate(day.getDate() - (days - 1 - i));
    const same = rows.filter((r) => new Date(r.started_at).toDateString() === day.toDateString());
    return { day, n: same.reduce((s, r) => s + r.reps.filter((x) => x.status === "complete" && x.rest_value !== null).length, 0) };
  });
  const ticks = niceTicks(Math.max(...bars.map((b) => b.n)));
  const top = ticks.at(-1)!;
  const slot = (W - L) / days;
  const y = (v: number): number => (H - B) * (1 - v / top) + 6;
  const width = Math.min(24, slot - 4);
  const every = Math.ceil(days / (W < 600 ? 5 : 7));
  const now = active === null ? null : bars[active]!;
  return (
    <figure class="chart">
      <figcaption>{t("Повторения по дням")}<span class="muted" aria-live="polite">{now ? `${shortDate(now.day)}: ${now.n}` : ""}</span></figcaption>
      <svg viewBox={`0 0 ${W} ${H + 8}`} role="img" aria-label={`${t("Повторения по дням")}: ${bars.map((b) => `${shortDate(b.day)} ${b.n}`).join(", ")}`} onPointerLeave={() => setActive(null)}>
        {ticks.map((v) => <g key={v}><path class="grid" d={`M${L} ${y(v)}H${W}`} /><text x={L - 8} y={y(v) + 4} text-anchor="end">{v}</text></g>)}
        {bars.map((b, i) => {
          const x = L + slot * i + (slot - width) / 2;
          const h = y(0) - y(b.n);
          return (
            <g key={i} onPointerEnter={() => setActive(i)} onPointerDown={() => setActive(i)}>
              <rect x={L + slot * i} y={0} width={slot} height={H} fill="transparent" />
              {b.n > 0 && <path class={`bar ${active === i ? "on" : ""}`} d={`M${x} ${y(0)}v${-Math.max(0, h - 4)}q0-4 4-4h${width - 8}q4 0 4 4v${Math.max(0, h - 4)}z`} />}
              {(days - 1 - i) % every === 0 && <text x={i === days - 1 ? W : L + slot * (i + 0.5)} y={H + 4} text-anchor={i === days - 1 ? "end" : "middle"}>{shortDate(b.day)}</text>}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

export function SeriesLine({ record, title, unit }: { record: SessionRecord; title: string; unit: Unit }) {
  const [at, setAt] = useState<number | null>(null);
  const rows = record.series;
  const values = rows.map((r) => r[1]).filter((v) => v !== null);
  if (values.length < 2) return null;
  const end = rows.at(-1)![0] || 1;
  const [lo, hi] = [Math.min(...values), Math.max(...values)];
  const pad = (hi - lo) * 0.08 || 1;
  const x = (s: number): number => L + 8 + ((W - L - 16) * s) / end;
  const y = (v: number): number => 6 + (H - B) * (1 - (v - lo + pad) / (hi - lo + 2 * pad));
  let d = "";
  let gap = true;
  for (const [s, v] of rows) {
    if (v === null) gap = true;
    else {
      d += `${gap ? "M" : "L"}${x(s).toFixed(1)} ${y(v).toFixed(1)}`;
      gap = false;
    }
  }
  const point = at === null ? null : rows[at]!;
  const pick = (e: PointerEvent): void => {
    const r = (e.currentTarget as SVGElement).getBoundingClientRect();
    const s = ((((e.clientX - r.left) / r.width) * W - L - 8) / (W - L - 16)) * end;
    let best = 0;
    rows.forEach((row, i) => {
      if (Math.abs(row[0] - s) < Math.abs(rows[best]![0] - s)) best = i;
    });
    setAt(best);
  };
  return (
    <figure class="chart">
      <figcaption>{title}<span class="muted">{point ? `${point[0].toFixed(1)} ${t("с")}: ${value(point[1], unit)}` : ""}</span></figcaption>
      <svg viewBox={`0 0 ${W} ${H + 8}`} role="img" aria-label={`${title}: ${value(lo, unit)} … ${value(hi, unit)}`} onPointerMove={pick} onPointerDown={pick} onPointerLeave={() => setAt(null)}>
        {record.reps.filter((r) => r.status === "complete").map((r) => (
          <rect key={r.index} class="region" x={x(r.started_at)} y={6} width={Math.max(1, x(r.ended_at) - x(r.started_at) - 2)} height={H - B} rx={4} />
        ))}
        {[lo, (lo + hi) / 2, hi].map((v) => <g key={v}><path class="grid" d={`M${L} ${y(v)}H${W}`} /><text x={L - 6} y={y(v) + 4} text-anchor="end">{value(v, unit)}</text></g>)}
        <path class="line" d={d} />
        {[0, 0.5, 1].map((p) => <text key={p} x={x(end * p)} y={H + 4} text-anchor={p === 0 ? "start" : p === 1 ? "end" : "middle"}>{(end * p).toFixed(0)} {t("с")}</text>)}
        {point && <path class="cursor" d={`M${x(point[0])} 6V${H - B + 6}`} />}
        {point && point[1] !== null && <circle class="dot" cx={x(point[0])} cy={y(point[1])} r="5" />}
      </svg>
      <p class="small muted">{t("Подсвечены завершённые повторения. Разрыв линии означает, что измерения не было.")}</p>
    </figure>
  );
}
