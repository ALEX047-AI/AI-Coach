/** Пригодность наблюдения по объяснимым признакам. Порт vision/quality.py. */
import type { Exercise, View } from "./catalog";
import { catalog } from "./catalog";
import * as g from "./geometry";
import type { Point } from "./geometry";
import { get, type Sample } from "./measure";
import { confidence, joint, LM, type PoseFrame } from "./pose";

export type Status =
  | "ok" | "no_person" | "out_of_frame" | "low_visibility" | "bad_view" | "unstable" | "tracking_lost";

export interface Quality {
  status: Status;
  score: number;
  view: View;
  /** Названия точек или ракурса на русском. Переводятся при показе. */
  detail: string[];
}

const SIDE_MAX = 0.36;
const FRONT_MIN = 0.52;
const MARGIN = 0.02;
const LOST_AFTER_S = 0.4;
const FORGET_AFTER_S = 4;
const JITTER_LIMIT = 0.045;
const BODY = [LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER, LM.LEFT_HIP, LM.RIGHT_HIP];

function classifyView(ratio: number | null): View {
  if (ratio === null) return "unknown";
  return ratio <= SIDE_MAX ? "side" : ratio >= FRONT_MIN ? "front" : "oblique";
}

type Checked = { low: number[]; out: number[]; score: number };

export class ObservationAssessor {
  private ratio: [number, number][] = [];
  private recent: { t: number; pts: Map<number, Point>; torso: number }[] = [];
  private lastSeen: number | null = null;

  constructor(
    private readonly exercise: Exercise,
    private readonly minConfidence = 0.5,
  ) {}

  assess(frame: PoseFrame, sample: Sample): Quality {
    const t = frame.t;
    if (this.lastSeen !== null && t < this.lastSeen) {
      this.ratio = [];
      this.recent = [];
      this.lastSeen = null;
    }
    if (!frame.points.size) {
      this.recent = [];
      const lost = this.lastSeen !== null && t - this.lastSeen < FORGET_AFTER_S;
      return { status: lost ? "tracking_lost" : "no_person", score: 0, view: "unknown", detail: [] };
    }
    this.lastSeen = t;
    const view = this.view(t, sample);
    const { low, out, score } = this.check(frame);
    const names = (keys: number[]): string[] => keys.slice(0, 3).map((k) => catalog.labels.landmark![k] ?? String(k));
    if (out.length) return { status: "out_of_frame", score, view, detail: names(out) };
    if (low.length) return { status: "low_visibility", score, view, detail: names(low) };
    if (this.jitter(frame) > JITTER_LIMIT) return { status: "unstable", score: score * 0.5, view, detail: [] };
    const views = this.exercise.views;
    if (view !== "unknown" && !views.includes(view) && !views.includes("any")) {
      return { status: "bad_view", score: score * 0.5, view, detail: [catalog.labels.view![view]!] };
    }
    return { status: "ok", score, view, detail: [] };
  }

  private view(t: number, sample: Sample): View {
    const last = this.ratio.at(-1);
    if (last && t < last[0]) this.ratio = [];
    const v = get(sample, "view_ratio");
    if (v !== null && Number.isFinite(v)) this.ratio.push([t, v]);
    while (this.ratio.length && t - this.ratio[0]![0] > 1.5) this.ratio.shift();
    return classifyView(this.ratio.length >= 3 ? g.median(this.ratio.map(([, x]) => x)) : null);
  }

  private check(frame: PoseFrame): Checked {
    const [left, right] = (["left", "right"] as const).map((side) => {
      const c: Checked = { low: [], out: [], score: 1 };
      for (const name of this.exercise.requirement.joints) {
        const key = joint(side, name);
        const p = frame.points.get(key);
        if (!p || !g.finite([p.x, p.y])) {
          c.low.push(key);
          c.score = 0;
          continue;
        }
        c.score = Math.min(c.score, confidence(p));
        const inFrame = [p.x, p.y].every((v) => v >= -MARGIN && v <= 1 + MARGIN);
        if (!inFrame) c.out.push(key);
        else if (confidence(p) < this.minConfidence) c.low.push(key);
      }
      return c;
    }) as [Checked, Checked];
    if (this.exercise.requirement.both) {
      return {
        low: [...left.low, ...right.low],
        out: [...left.out, ...right.out],
        score: Math.min(left.score, right.score),
      };
    }
    const bad = (c: Checked): number => c.low.length + c.out.length;
    if (bad(left) !== bad(right)) return bad(left) < bad(right) ? left : right;
    return right.score > left.score ? right : left;
  }

  /** Медиана второй разности точек корпуса: плавное движение даёт почти ноль, дрожание — нет. */
  private jitter(frame: PoseFrame): number {
    const aspect = frame.width / frame.height;
    const pts = new Map<number, Point>();
    for (const k of BODY) {
      const p = frame.points.get(k);
      if (p) pts.set(k, [p.x * aspect, p.y]);
    }
    const torso = g.distance(
      g.midpoint(pts.get(LM.LEFT_SHOULDER), pts.get(LM.RIGHT_SHOULDER)),
      g.midpoint(pts.get(LM.LEFT_HIP), pts.get(LM.RIGHT_HIP)),
    );
    if (torso === null || torso < 1e-6) return 0;
    const last = this.recent.at(-1);
    if (last && frame.t - last.t > LOST_AFTER_S) this.recent = [];
    this.recent.push({ t: frame.t, pts, torso });
    if (this.recent.length > 12) this.recent.shift();
    if (this.recent.length < 8) return 0;
    const jerks: number[] = [];
    for (let i = 2; i < this.recent.length; i++) {
      const [a, b, c] = [this.recent[i - 2]!, this.recent[i - 1]!, this.recent[i]!];
      for (const [k, pc] of c.pts) {
        const pa = a.pts.get(k);
        const pb = b.pts.get(k);
        if (pa && pb) jerks.push(Math.hypot(pc[0] - 2 * pb[0] + pa[0], pc[1] - 2 * pb[1] + pa[1]) / c.torso);
      }
    }
    return jerks.length ? g.median(jerks) : 0;
  }
}
