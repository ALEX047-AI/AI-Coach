/** Правила наблюдаемых отклонений. Порт exercises/rules.py. UNKNOWN никогда не показывается как ошибка. */
import type { Params, RuleSpec, Side, Unit } from "./catalog";
import type { Repetition } from "./fsm";
import type { Maybe } from "./geometry";
import type { Sample } from "./measure";

const MIN_COVERAGE = 0.6;

export interface Deviation {
  observed: Maybe<number>;
  expected_min: Maybe<number>;
  expected_max: Maybe<number>;
  unit: Unit;
  confidence: number;
  at: Maybe<number>;
  side: Side;
}

export interface RepContext {
  rep: Repetition;
  samples: Sample[];
  params: Params;
  previous: Maybe<Repetition>;
  viewOk: boolean;
}

type Series = { rows: [number, number][]; coverage: number; confidence: number };

function series(ctx: RepContext, name: string): Series {
  const rows: [number, number][] = [];
  let confidence = 1;
  for (const s of ctx.samples) {
    const m = s.values.get(name);
    if (m?.valid && m.value !== null) {
      rows.push([s.t, m.value]);
      confidence = Math.min(confidence, m.confidence);
    }
  }
  return { rows, coverage: ctx.samples.length ? rows.length / ctx.samples.length : 0, confidence };
}

function amplitude(r: RuleSpec, { rep, params, viewOk }: RepContext): Maybe<Deviation> {
  if (rep.status !== "complete" || rep.peak_value === null || !viewOk) return null;
  const target = params[r.param!]!;
  const increasing = rep.rest_value === null || rep.peak_value > rep.rest_value;
  if (increasing ? rep.peak_value >= target : rep.peak_value <= target) return null;
  return {
    observed: rep.peak_value,
    expected_min: increasing ? target : null,
    expected_max: increasing ? null : target,
    unit: r.unit, confidence: rep.confidence, at: rep.peak_time, side: rep.side,
  };
}

function symmetry(r: RuleSpec, ctx: RepContext): Maybe<Deviation> {
  if (ctx.rep.status === "interrupted" || !ctx.viewOk) return null;
  const left = series(ctx, `${r.measure}_left`);
  const right = series(ctx, `${r.measure}_right`);
  if (Math.min(left.coverage, right.coverage) < MIN_COVERAGE) return null;
  const top = (s: Series): number => Math.max(...s.rows.map(([, v]) => v));
  const [l, rr] = [top(left), top(right)];
  const limit = ctx.params[r.param!]!;
  if (Math.abs(l - rr) <= limit) return null;
  return {
    observed: Math.abs(l - rr), expected_min: null, expected_max: limit, unit: r.unit,
    confidence: Math.min(left.confidence, right.confidence), at: ctx.rep.peak_time, side: l < rr ? "left" : "right",
  };
}

function tempo(r: RuleSpec, { rep, params }: RepContext): Maybe<Deviation> {
  const limit = params[r.param!]!;
  if (rep.status !== "complete" || rep.return_s === null || rep.return_s >= limit) return null;
  return {
    observed: rep.return_s, expected_min: limit, expected_max: null, unit: r.unit,
    confidence: rep.confidence, at: rep.started_at, side: rep.side,
  };
}

function sustained(r: RuleSpec, ctx: RepContext): Maybe<Deviation> {
  if (!ctx.viewOk) return null;
  const s = series(ctx, r.measure!);
  if (s.coverage < MIN_COVERAGE) return null;
  const lo = r.min_param ? ctx.params[r.min_param]! : null;
  const hi = r.max_param ? ctx.params[r.max_param]! : null;
  const excess = (v: number): number => (lo !== null && v < lo ? lo - v : hi !== null && v > hi ? v - hi : 0);
  let worst = s.rows[0]!;
  let from: Maybe<number> = null;
  let long = false;
  for (const row of s.rows) {
    if (excess(row[1]) > excess(worst[1])) worst = row;
    if (excess(row[1]) > 0) {
      from ??= row[0];
      long ||= row[0] - from >= (r.sustain_s ?? 0.25);
    } else from = null;
  }
  if (!long) return null;
  return {
    observed: worst[1], expected_min: lo, expected_max: hi, unit: r.unit, confidence: s.confidence, at: worst[0],
    side: "none",
  };
}

function alternation(r: RuleSpec, { rep, previous }: RepContext): Maybe<Deviation> {
  if (rep.status !== "complete" || !previous || rep.side === "none" || rep.side !== previous.side) return null;
  return {
    observed: null, expected_min: null, expected_max: null, unit: r.unit, confidence: 1, at: rep.started_at,
    side: rep.side,
  };
}

function crossing(rows: [number, number][]): Maybe<number> {
  const values = rows.map(([, v]) => v);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  if (hi - lo < 1e-6) return null;
  const mid = (lo + hi) / 2;
  for (let i = 1; i < rows.length; i++) {
    const [t0, v0] = rows[i - 1]!;
    const [t1, v1] = rows[i]!;
    if (v0 < mid && mid <= v1) return t0 + ((t1 - t0) * (mid - v0)) / (v1 - v0);
  }
  return null;
}

function coordination(r: RuleSpec, ctx: RepContext): Maybe<Deviation> {
  if (ctx.rep.status !== "complete") return null;
  const a = series(ctx, r.first!);
  const b = series(ctx, r.second!);
  if (Math.min(a.coverage, b.coverage) < MIN_COVERAGE) return null;
  const ta = crossing(a.rows);
  const tb = crossing(b.rows);
  const limit = ctx.params[r.param!]!;
  if (ta === null || tb === null || Math.abs(ta - tb) <= limit) return null;
  return {
    observed: Math.abs(ta - tb), expected_min: null, expected_max: limit, unit: r.unit,
    confidence: Math.min(a.confidence, b.confidence), at: Math.min(ta, tb), side: "none",
  };
}

const RULES: Record<RuleSpec["type"], (r: RuleSpec, ctx: RepContext) => Maybe<Deviation>> = {
  AmplitudeRule: amplitude,
  SymmetryRule: symmetry,
  TempoRule: tempo,
  SustainedRangeRule: sustained,
  AlternationRule: alternation,
  CoordinationRule: coordination,
};

/** Отклонение либо null, если всё в порядке или данных недостаточно. */
export const evaluate = (r: RuleSpec, ctx: RepContext): Maybe<Deviation> => RULES[r.type](r, ctx);
