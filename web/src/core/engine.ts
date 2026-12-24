/** Измерения → фазы, повторения и события. Порт exercises/engine.py. */
import type { ChannelSpec, Exercise, Params, Side, Unit } from "./catalog";
import { CycleMachine, duration, HoldMachine, type Machine, type Phase, type Repetition, type Signal } from "./fsm";
import type { Maybe } from "./geometry";
import { get, type Sample } from "./measure";
import { evaluate, type RepContext } from "./rules";

const BUFFER_S = 60;
const HOLD_CHECK_S = 2;

export interface TechniqueEvent {
  code: string;
  category: "deviation" | "observation";
  media_time: number;
  ended_at: Maybe<number>;
  observed: Maybe<number>;
  expected_min: Maybe<number>;
  expected_max: Maybe<number>;
  unit: Maybe<Unit>;
  confidence: number;
  rep_index: Maybe<number>;
  side: Side;
}

export interface EngineUpdate {
  phase: Phase;
  progress: Maybe<number>;
  newReps: Repetition[];
  events: TechniqueEvent[];
}

function signalOf(c: ChannelSpec, s: Sample, p: Params): Maybe<Signal> {
  if (c.kind === "measure") {
    const m = s.values.get(c.measure!);
    return m?.valid && m.value !== null
      ? { toward: m.value, back: m.value, confidence: m.confidence, side: m.side }
      : null;
  }
  if (c.kind === "plank") {
    const line = s.values.get("body_line");
    const tilt = get(s, "torso_inclination");
    if (!line?.valid || line.value === null || tilt === null) return null;
    const v = tilt < p.min_tilt! ? 0 : line.value; // тело не горизонтально: это не планка
    return { toward: v, back: v, confidence: line.confidence, side: "none" };
  }
  const arms = s.values.get("arm_mean");
  const stance = s.values.get("stance");
  if (!arms?.valid || !stance?.valid || arms.value === null || stance.value === null) return null;
  const a = ((arms.value - p.arms_down!) / (p.arms_up! - p.arms_down!)) * 100;
  const f = ((stance.value - p.feet_together!) / (p.feet_apart! - p.feet_together!)) * 100;
  return {
    toward: Math.min(a, f), back: Math.max(a, f), confidence: Math.min(arms.confidence, stance.confidence), side: "both",
  };
}

function leadLeg(s: Sample): Side {
  const left = get(s, "knee_lift_left");
  const right = get(s, "knee_lift_right");
  if (left === null || right === null || Math.abs(left - right) < 0.08) return "none";
  return left > right ? "left" : "right";
}

export class ExerciseEngine {
  readonly reps: Repetition[] = [];
  readonly events: TechniqueEvent[] = [];
  private readonly machines: Machine[];
  private buffer: { sample: Sample; ok: boolean }[] = [];
  private lastT = 0;
  private holdCheck: Maybe<number> = null;

  constructor(
    readonly exercise: Exercise,
    readonly params: Params,
  ) {
    const Type = exercise.machine.type === "hold" ? HoldMachine : CycleMachine;
    this.machines = exercise.channels.map(() => new Type(params, exercise.machine.unit));
  }

  get completed(): number {
    return this.reps.filter((r) => r.status === "complete").length;
  }

  get incomplete(): number {
    return this.reps.filter((r) => r.status === "incomplete").length;
  }

  get holdSeconds(): number {
    let total = this.reps.reduce((sum, r) => sum + duration(r), 0);
    for (const m of this.machines) {
      if (m.phase === "hold" && m.repStartedAt !== null) total += Math.max(0, this.lastT - m.repStartedAt);
    }
    return total;
  }

  private get phase(): Phase {
    const moving = this.machines.find((m) => ["outbound", "peak", "inbound"].includes(m.phase));
    return (moving ?? this.machines[0]!).phase;
  }

  update(sample: Sample, viewOk: boolean): EngineUpdate {
    const t = sample.t;
    const last = this.buffer[this.buffer.length - 1];
    if (last && t < last.sample.t) this.buffer = [];
    this.buffer.push({ sample, ok: viewOk });
    let old = 0;
    while (t - this.buffer[old]!.sample.t > BUFFER_S) old++;
    if (old) this.buffer.splice(0, old);
    this.lastT = t;
    const out: EngineUpdate = { phase: "setup", progress: null, newReps: [], events: [] };
    this.exercise.channels.forEach((channel, i) => {
      const signal = signalOf(channel, sample, this.params);
      const machine = this.machines[i]!;
      this.collect(machine.update(t, signal), channel.side, out);
      const p = machine.progress(signal);
      if (p !== null) out.progress = Math.max(out.progress ?? 0, p);
    });
    this.checkHold(t, out);
    out.phase = this.phase;
    return out;
  }

  finish(): EngineUpdate {
    const out: EngineUpdate = { phase: "setup", progress: null, newReps: [], events: [] };
    this.exercise.channels.forEach((c, i) => this.collect(this.machines[i]!.finish(this.lastT), c.side, out));
    return out;
  }

  private collect(reps: Repetition[], side: Side, out: EngineUpdate): void {
    for (const rep of reps) {
      if (side !== "none") rep.side = side;
      if (this.merge(rep)) continue;
      const [samples, viewOk] = this.samples(rep.started_at, rep.ended_at);
      if (this.exercise.lead_leg) rep.side = this.vote(samples);
      let previous: Maybe<Repetition> = this.reps.filter((r) => r.status !== "incomplete").at(-1) ?? null;
      if (previous?.status === "interrupted") previous = null; // порядок сторон неизвестен
      rep.index = this.reps.length + 1;
      this.reps.push(rep);
      out.newReps.push(rep);
      const events = this.evaluate({ rep, samples, params: this.params, previous, viewOk });
      this.events.push(...events);
      out.events.push(...events);
    }
  }

  /** Одновременное движение двух рук — одно повторение с пометкой «обе». */
  private merge(rep: Repetition): boolean {
    if (!this.exercise.merge_sides) return false;
    for (const other of this.reps.slice(-3).reverse()) {
      if (other.side === rep.side || other.side === "both" || other.status !== rep.status) continue;
      const overlap = Math.min(rep.ended_at, other.ended_at) - Math.max(rep.started_at, other.started_at);
      if (overlap >= 0.5 * Math.min(duration(rep), duration(other))) {
        other.extra[`peak_${other.side}`] = other.peak_value ?? 0;
        other.extra[`peak_${rep.side}`] = rep.peak_value ?? 0;
        other.side = "both";
        other.started_at = Math.min(other.started_at, rep.started_at);
        other.ended_at = Math.max(other.ended_at, rep.ended_at);
        return true;
      }
    }
    return false;
  }

  private samples(start: number, end: number): [Sample[], boolean] {
    const rows = this.buffer.filter((r) => start - 1e-9 <= r.sample.t && r.sample.t <= end + 1e-9);
    const good = rows.filter((r) => r.ok).length;
    return [rows.map((r) => r.sample), rows.length > 0 && good >= 0.5 * rows.length];
  }

  private vote(samples: Sample[]): Side {
    const votes = { left: 0, right: 0 };
    let first: Side = "none";
    for (const s of samples) {
      const side = leadLeg(s);
      if (side !== "left" && side !== "right") continue;
      if (first === "none") first = side;
      votes[side] += 1;
    }
    const total = votes.left + votes.right;
    if (!total || first === "none") return "none";
    const side = votes.left === votes.right ? first : votes.left > votes.right ? "left" : "right";
    return votes[side as "left" | "right"] >= 0.6 * total ? side : "none";
  }

  private evaluate(ctx: RepContext): TechniqueEvent[] {
    const { rep } = ctx;
    const hold = this.exercise.kind === "hold";
    const events: TechniqueEvent[] = [];
    if (rep.status === "interrupted") {
      events.push({
        code: "REP_INTERRUPTED", category: "observation", media_time: rep.ended_at, ended_at: null, observed: null,
        expected_min: null, expected_max: null, unit: null, confidence: 1, rep_index: rep.index, side: rep.side,
      });
    } else if (rep.status === "incomplete") {
      const code = hold ? "HOLD_SHORT" : rep.extra.no_full_return ? "REP_NO_RETURN" : "REP_INCOMPLETE";
      const limit = this.params.count ?? null;
      const increasing = limit !== null && limit > (this.params.rest ?? limit);
      const short = code === "REP_INCOMPLETE";
      events.push({
        code, category: "deviation", media_time: rep.peak_time ?? rep.ended_at, ended_at: null,
        observed: rep.peak_value, expected_min: short && increasing ? limit : null,
        expected_max: short && !increasing ? limit : null, unit: rep.unit, confidence: rep.confidence,
        rep_index: rep.index, side: rep.side,
      });
    }
    if (!hold) events.push(...this.runRules(ctx));
    return events;
  }

  private runRules(ctx: RepContext): TechniqueEvent[] {
    const out: TechniqueEvent[] = [];
    for (const rule of this.exercise.rules) {
      const r = evaluate(rule, ctx);
      if (!r) continue;
      out.push({
        code: rule.code, category: "deviation", media_time: r.at ?? ctx.rep.ended_at, ended_at: null,
        observed: r.observed, expected_min: r.expected_min, expected_max: r.expected_max, unit: r.unit,
        confidence: r.confidence, rep_index: ctx.rep.index, side: r.side !== "none" ? r.side : ctx.rep.side,
      });
    }
    return out;
  }

  /** Правила удержания проверяются каждые две секунды, пока удержание идёт. */
  private checkHold(t: number, out: EngineUpdate): void {
    if (this.exercise.kind !== "hold" || this.machines[0]!.phase !== "hold") {
      this.holdCheck = null;
      return;
    }
    if (this.holdCheck === null || t < this.holdCheck) this.holdCheck = t;
    if (t - this.holdCheck < HOLD_CHECK_S) return;
    const [samples, viewOk] = this.samples(this.holdCheck, t);
    const rep: Repetition = {
      index: this.reps.length + 1, status: "complete", side: "none", started_at: this.holdCheck, ended_at: t,
      peak_time: null, peak_value: null, rest_value: null, unit: "deg", outbound_s: null, peak_s: null,
      inbound_s: null, return_s: null, confidence: 1, extra: {},
    };
    this.holdCheck = t;
    const events = this.runRules({ rep, samples, params: this.params, previous: null, viewOk });
    this.events.push(...events);
    out.events.push(...events);
  }
}
