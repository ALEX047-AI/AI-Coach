/** Конечные автоматы повторений и удержаний. Порт exercises/fsm.py. */
import type { Params, Side, Unit } from "./catalog";
import type { Maybe } from "./geometry";

export type Phase = "setup" | "start" | "outbound" | "peak" | "inbound" | "hold" | "broken" | "lost";
export type RepStatus = "complete" | "incomplete" | "interrupted";

export interface Signal {
  /** По нему проверяется достижение крайней точки. */
  toward: number;
  /** По нему проверяется возврат. */
  back: number;
  confidence: number;
  side: Side;
}

export interface Repetition {
  index: number;
  status: RepStatus;
  side: Side;
  started_at: number;
  ended_at: number;
  peak_time: Maybe<number>;
  peak_value: Maybe<number>;
  rest_value: Maybe<number>;
  unit: Unit;
  outbound_s: Maybe<number>;
  peak_s: Maybe<number>;
  inbound_s: Maybe<number>;
  /** Время возврата, приведённое к полной амплитуде. */
  return_s: Maybe<number>;
  confidence: number;
  extra: Record<string, number>;
}

export const duration = (r: Repetition): number => r.ended_at - r.started_at;
export const amplitude = (r: Repetition): Maybe<number> =>
  r.peak_value === null || r.rest_value === null ? null : Math.abs(r.peak_value - r.rest_value);

export interface Machine {
  readonly phase: Phase;
  readonly repStartedAt: Maybe<number>;
  update(t: number, signal: Maybe<Signal>): Repetition[];
  finish(t: number): Repetition[];
  progress(signal: Maybe<Signal>): Maybe<number>;
}

/** Условие должно выполняться непрерывно заданное время и не меньше двух кадров. */
class Dwell {
  key: string | null = null;
  since = 0;
  private count = 0;

  reset(): void {
    this.key = null;
    this.since = 0;
    this.count = 0;
  }

  confirmed(key: string, t: number, seconds: number): boolean {
    if (this.key !== key) {
      this.key = key;
      this.since = t;
      this.count = 1;
      return false;
    }
    this.count += 1;
    return this.count >= 2 && t - this.since >= seconds - 1e-9;
  }
}

function blank(status: RepStatus, start: number, end: number, unit: Unit): Repetition {
  return {
    index: 0, status, side: "none", started_at: start, ended_at: end, peak_time: null, peak_value: null,
    rest_value: null, unit, outbound_s: null, peak_s: null, inbound_s: null, return_s: null, confidence: 0, extra: {},
  };
}

const SETUP_S = 0.2;
const MIN_EXCURSION = 0.35;
const PARTIAL_RETURN = 0.6;

export class CycleMachine implements Machine {
  phase: Phase = "setup";
  private readonly rest: number;
  private readonly leave: number;
  private readonly count: number;
  private readonly peakExit: number;
  private readonly confirmS: number;
  private readonly minRepS: number;
  private readonly lostTimeout: number;
  private readonly d: number;
  private dwell = new Dwell();
  private lastT: Maybe<number> = null;
  private lastValid: Maybe<number> = null;
  private restValue: Maybe<number> = null;
  private start = 0;
  private peak: Maybe<[number, number]> = null;
  private peakIn: Maybe<number> = null;
  private peakOut: Maybe<number> = null;
  private turn: Maybe<[number, number]> = null;
  private history: [number, number][] = [];
  private confSum = 0;
  private confN = 0;
  private side: Side = "none";

  constructor(
    p: Params,
    private readonly unit: Unit,
  ) {
    this.rest = p.rest!;
    this.leave = p.leave!;
    this.count = p.count!;
    this.peakExit = p.peak_exit!;
    this.confirmS = p.confirm_s!;
    this.minRepS = p.min_rep_s!;
    this.lostTimeout = p.lost_timeout!;
    this.d = this.count > this.rest ? 1 : -1;
    const [a, b, c, e] = [this.rest, this.leave, this.peakExit, this.count].map((v) => v * this.d) as [
      number, number, number, number,
    ];
    if (!(a < b && b < e && b <= c && c < e)) throw new Error("Пороги упражнения противоречат друг другу.");
  }

  private reset(): void {
    this.phase = "setup";
    this.dwell.reset();
    this.lastT = this.lastValid = this.restValue = null;
    this.clearRep();
  }

  private clearRep(): void {
    this.start = 0;
    this.peak = this.turn = null;
    this.peakIn = this.peakOut = null;
    this.history = [];
    this.confSum = this.confN = 0;
    this.side = "none";
  }

  private get active(): boolean {
    return this.phase === "outbound" || this.phase === "peak" || this.phase === "inbound";
  }

  get repStartedAt(): Maybe<number> {
    return this.active ? this.start : null;
  }

  progress(s: Maybe<Signal>): Maybe<number> {
    if (!s) return null;
    return Math.min(1, Math.max(0, (s.toward - this.rest) / (this.count - this.rest)));
  }

  private go(phase: Phase): void {
    this.phase = phase;
    this.dwell.reset();
  }

  private close(status: RepStatus, t: number): Repetition {
    const rep = blank(status, this.start, t, this.unit);
    rep.side = this.side;
    rep.peak_time = this.peak ? this.peak[0] : null;
    rep.peak_value = this.peak ? this.peak[1] : null;
    rep.rest_value = this.restValue;
    rep.confidence = this.confN ? this.confSum / this.confN : 0;
    if (this.peakIn !== null) {
      rep.outbound_s = this.peakIn - this.start;
      if (this.peakOut !== null) {
        rep.peak_s = this.peakOut - this.peakIn;
        rep.inbound_s = t - this.peakOut;
        rep.return_s = this.returnTime(rep, t);
      }
    }
    return rep;
  }

  private returnTime(rep: Repetition, end: number): Maybe<number> {
    if (rep.peak_value === null || rep.rest_value === null) return null;
    const rest = rep.rest_value;
    const span = rep.peak_value - rest;
    if (Math.abs(span) < 1e-9) return null;
    const rows = this.history.filter(([t]) => t <= end + 1e-9).map(([t, v]) => [t, (v - rest) / span] as const);
    let from = -1;
    rows.forEach(([, part], i) => {
      if (part >= 0.9) from = i;
    });
    if (from < 0 || from + 1 >= rows.length) return null;
    const a = rows[from]!;
    const b = rows[rows.length - 1]!;
    const travelled = a[1] - b[1];
    return travelled > 0.2 ? (b[0] - a[0]) / travelled : null;
  }

  update(t: number, s: Maybe<Signal>): Repetition[] {
    const out: Repetition[] = [];
    if (this.lastT !== null && t < this.lastT) this.reset();
    this.lastT = t;
    const gap = this.lastValid !== null && t - this.lastValid > this.lostTimeout;
    if (gap && this.phase !== "lost" && this.phase !== "setup") {
      if (this.active) out.push(this.close("interrupted", this.lastValid || t));
      this.go("lost");
      this.clearRep();
    }
    if (!s || !Number.isFinite(s.toward) || !Number.isFinite(s.back)) {
      this.dwell.reset();
      return out;
    }
    this.lastValid = t;
    if (this.phase === "lost") this.go("setup");
    this.step(t, s, out);
    return out;
  }

  private step(t: number, s: Signal, out: Repetition[]): void {
    const d = this.d;
    const atRest = d * (this.rest - s.back) >= 0;
    const leftRest = d * (s.back - this.leave) > 0;
    const atPeak = d * (s.toward - this.count) >= 0;
    const leftPeak = d * (this.peakExit - s.toward) > 0;
    if (this.phase === "setup") {
      if (!atRest) this.dwell.reset();
      else if (this.dwell.confirmed("rest", t, SETUP_S)) {
        this.restValue = s.back;
        this.go("start");
      }
      return;
    }
    if (this.phase === "start") {
      if (this.restValue === null || d * (this.restValue - s.back) > 0) this.restValue = s.back;
      if (!leftRest) {
        this.dwell.reset();
        return;
      }
      if (this.dwell.key !== "leave") {
        this.clearRep();
        this.start = t;
      }
      this.track(t, s);
      if (this.dwell.confirmed("leave", t, this.confirmS)) this.go("outbound");
      return;
    }
    this.track(t, s);
    if (this.phase === "outbound") this.outbound(t, atPeak, atRest, out);
    else if (this.phase === "peak") {
      if (!leftPeak) this.dwell.reset();
      else if (this.dwell.confirmed("exit", t, this.confirmS)) {
        this.peakOut = this.dwell.since;
        this.turn = [t, s.back];
        this.go("inbound");
      }
    } else if (this.phase === "inbound") this.inbound(t, s, atPeak, atRest, out);
  }

  private track(t: number, s: Signal): void {
    if (!this.peak || this.d * (s.toward - this.peak[1]) > 0) {
      this.peak = [t, s.toward];
      if (s.side !== "none") this.side = s.side;
    }
    this.history.push([t, s.toward]);
    this.confSum += s.confidence;
    this.confN += 1;
  }

  private outbound(t: number, atPeak: boolean, atRest: boolean, out: Repetition[]): void {
    if (atPeak) {
      if (this.dwell.confirmed("peak", t, this.confirmS)) {
        this.peakIn = this.dwell.since;
        this.go("peak");
      }
    } else if (atRest) {
      if (this.dwell.confirmed("back", t, this.confirmS)) {
        const end = this.dwell.since;
        const peak = this.peak ? this.peak[1] : this.rest;
        const excursion = (peak - this.rest) / (this.count - this.rest);
        if (excursion >= MIN_EXCURSION && end - this.start >= this.minRepS / 2) out.push(this.close("incomplete", end));
        this.go("start");
        this.clearRep();
        this.restValue = null;
      }
    } else this.dwell.reset();
  }

  private inbound(t: number, s: Signal, atPeak: boolean, atRest: boolean, out: Repetition[]): void {
    if (!this.turn || this.d * (this.turn[1] - s.back) > 0) this.turn = [t, s.back];
    if (atRest) {
      if (this.dwell.confirmed("rest", t, this.confirmS)) {
        const end = this.dwell.since;
        if (end - this.start >= this.minRepS) out.push(this.close("complete", end));
        this.go("start");
        this.clearRep();
        this.restValue = null;
      }
    } else if (atPeak) {
      if (this.dwell.confirmed("peak", t, this.confirmS)) {
        const again = this.dwell.since;
        const [turnT, turnV] = this.turn;
        if ((this.count - turnV) / (this.count - this.rest) >= PARTIAL_RETURN) {
          // Человек не вернулся полностью, но начал новое движение.
          const rep = this.close("incomplete", turnT);
          rep.extra.no_full_return = 1;
          out.push(rep);
          const side = this.side;
          this.clearRep();
          this.start = turnT;
          this.side = side;
          this.restValue = turnV;
          this.peakIn = again;
          this.peak = [t, s.toward];
        }
        this.go("peak");
      }
    } else this.dwell.reset();
  }

  finish(t: number): Repetition[] {
    const out = this.active ? [this.close("interrupted", t)] : [];
    this.go("setup");
    this.clearRep();
    return out;
  }
}

export class HoldMachine implements Machine {
  phase: Phase = "setup";
  private dwell = new Dwell();
  private lastT: Maybe<number> = null;
  private lastValid: Maybe<number> = null;
  private start = 0;
  private sum = 0;
  private n = 0;
  private confSum = 0;

  constructor(
    private readonly p: Params,
    private readonly unit: Unit,
  ) {}

  get repStartedAt(): Maybe<number> {
    return this.phase === "hold" ? this.start : null;
  }

  private inside(s: Signal): boolean {
    return this.p.break_angle! <= s.toward && s.toward <= 180.001;
  }

  progress(s: Maybe<Signal>): Maybe<number> {
    return s ? Number(this.inside(s)) : null;
  }

  private go(phase: Phase): void {
    this.phase = phase;
    this.dwell.reset();
  }

  private close(status: RepStatus, t: number): Repetition[] {
    if (t <= this.start) return [];
    const short = status === "complete" && t - this.start < this.p.min_hold_s!;
    const rep = blank(short ? "incomplete" : status, this.start, t, this.unit);
    rep.peak_value = this.n ? this.sum / this.n : null;
    rep.peak_s = t - this.start;
    rep.confidence = this.n ? this.confSum / this.n : 0;
    return [rep];
  }

  update(t: number, s: Maybe<Signal>): Repetition[] {
    const out: Repetition[] = [];
    if (this.lastT !== null && t < this.lastT) {
      this.phase = "setup";
      this.dwell.reset();
      this.lastValid = null;
      this.start = this.sum = this.n = this.confSum = 0;
    }
    this.lastT = t;
    if (this.lastValid !== null && t - this.lastValid > this.p.lost_timeout!) {
      if (this.phase === "hold") out.push(...this.close("interrupted", this.lastValid));
      if (this.phase !== "lost" && this.phase !== "setup") this.go("lost");
    }
    if (!s || !Number.isFinite(s.toward)) {
      this.dwell.reset();
      return out;
    }
    this.lastValid = t;
    const inside = this.inside(s);
    if (this.phase === "hold") {
      if (inside) {
        this.sum += s.toward;
        this.n += 1;
        this.confSum += s.confidence;
        this.dwell.reset();
      } else if (this.dwell.confirmed("out", t, this.p.exit_s!)) {
        out.push(...this.close("complete", this.dwell.since));
        this.go("broken");
      }
    } else {
      if (this.phase === "lost") this.go("setup");
      if (!inside) this.dwell.reset();
      else if (this.dwell.confirmed("in", t, this.p.enter_s!)) {
        this.start = this.dwell.since;
        this.sum = s.toward;
        this.n = 1;
        this.confSum = s.confidence;
        this.go("hold");
      }
    }
    return out;
  }

  finish(t: number): Repetition[] {
    const out = this.phase === "hold" ? this.close("complete", t) : [];
    this.go("setup");
    return out;
  }
}
