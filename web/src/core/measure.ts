/** Именованные измерения по позе. Порт biomechanics/measurements.py. */
import type { Side, Unit } from "./catalog";
import * as g from "./geometry";
import type { Maybe, Point } from "./geometry";
import { confidence, joint, LM, type PoseFrame } from "./pose";

export interface Measurement {
  value: Maybe<number>;
  /** Точки были видны достаточно уверенно. */
  valid: boolean;
  confidence: number;
  side: Side;
}

export type Sample = { t: number; values: Map<string, Measurement> };

/** Значение, пригодное для правил, либо null. */
export function get(sample: Sample, name: string): Maybe<number> {
  const m = sample.values.get(name);
  return m && m.valid ? m.value : null;
}

type P = Record<string, Maybe<Point>>;
interface SideSpec {
  name: string;
  unit: Unit;
  joints: string[];
  compute: (p: P) => Maybe<number>;
}

function footPitch(p: P): Maybe<number> {
  const { heel, foot_index: toe } = p;
  if (!g.finite(heel) || !g.finite(toe)) return null;
  const dx = Math.abs(toe[0] - heel[0]);
  const dy = toe[1] - heel[1];
  return Math.hypot(dx, dy) < g.EPS ? null : (Math.atan2(dy, dx) * 180) / Math.PI;
}

function heelLift(p: P): Maybe<number> {
  const { heel, foot_index: toe } = p;
  return heel && toe ? g.relative(toe[1] - heel[1], g.distance(p.knee, p.ankle)) : null;
}

function kneeLift(p: P): Maybe<number> {
  const { hip, knee } = p;
  return hip && knee ? g.relative(hip[1] - knee[1], g.distance(p.shoulder, hip)) : null;
}

function hipOffset(p: P): Maybe<number> {
  const { shoulder: s, hip: h, ankle: a } = p;
  if (!s || !h || !a) return null;
  const line = g.vector(s, a);
  const length = g.norm(line);
  if (length < g.EPS || !Number.isFinite(length)) return null;
  const offset = g.cross(line, g.vector(s, h)) / length;
  return line[0] > 0 ? -offset / length : offset / length;
}

const angle = (name: string, a: string, b: string, c: string): SideSpec => ({
  name,
  unit: "deg",
  joints: [a, b, c],
  compute: (p) => g.angleAt(p[a] ?? null, p[b] ?? null, p[c] ?? null),
});

export const SIDE_SPECS: SideSpec[] = [
  angle("knee", "hip", "knee", "ankle"),
  angle("hip", "shoulder", "hip", "knee"),
  angle("elbow", "shoulder", "elbow", "wrist"),
  angle("upper_arm", "hip", "shoulder", "elbow"),
  angle("arm", "hip", "shoulder", "wrist"),
  angle("body_line", "shoulder", "hip", "ankle"),
  { name: "hip_offset", unit: "ratio", joints: ["shoulder", "hip", "ankle"], compute: hipOffset },
  { name: "foot_pitch", unit: "deg", joints: ["heel", "foot_index"], compute: footPitch },
  { name: "heel_lift", unit: "ratio", joints: ["knee", "ankle", "heel", "foot_index"], compute: heelLift },
  { name: "knee_lift", unit: "ratio", joints: ["shoulder", "hip", "knee"], compute: kneeLift },
];

export function unitOf(name: string): Unit {
  if (name === "stance" || name === "view_ratio") return "ratio";
  const spec = SIDE_SPECS.find((s) => s.name === name || name.startsWith(`${s.name}_`) && !SIDE_SPECS.some((o) => o.name === name));
  return spec?.unit ?? "deg";
}

const SIDES = ["left", "right"] as const;
const UNAVAILABLE: Measurement = { value: null, valid: false, confidence: 0, side: "none" };

export class MeasurementEngine {
  private static readonly SWITCH_MARGIN = 0.12;
  private static readonly SMOOTHING = 0.2;
  private side: "left" | "right" | null = null;
  private scores = { left: 0, right: 0 };

  constructor(private readonly minConfidence = 0.5) {}

  private updateSide(frame: PoseFrame): void {
    const joints = ["shoulder", "elbow", "hip", "knee", "ankle"];
    for (const side of SIDES) {
      let total = 0;
      for (const name of joints) {
        const p = frame.points.get(joint(side, name));
        total += p ? confidence(p) : 0;
      }
      const score = total / joints.length;
      if (this.side === null) this.scores[side] = score;
      else this.scores[side] += MeasurementEngine.SMOOTHING * (score - this.scores[side]);
    }
    const { left, right } = this.scores;
    if (this.side === null) this.side = left >= right ? "left" : "right";
    else if (this.side === "left" && right > left + MeasurementEngine.SWITCH_MARGIN) this.side = "right";
    else if (this.side === "right" && left > right + MeasurementEngine.SWITCH_MARGIN) this.side = "left";
  }

  measure(frame: PoseFrame): Sample {
    const values = new Map<string, Measurement>();
    if (!frame.points.size) return { t: frame.t, values };
    this.updateSide(frame);
    const aspect = frame.height ? frame.width / frame.height : 1;
    const pts = new Map<number, Point>();
    const conf = new Map<number, number>();
    for (const [key, p] of frame.points) {
      const iso: Point = [p.x * aspect, p.y];
      if (g.finite(iso)) {
        pts.set(key, iso);
        conf.set(key, confidence(p));
      }
    }
    const build = (name: string, needed: number[], value: Maybe<number>, side: Side): void => {
      if (value === null || !Number.isFinite(value) || needed.some((k) => !pts.has(k))) {
        values.set(name, { ...UNAVAILABLE, side });
        return;
      }
      const c = Math.min(...needed.map((k) => conf.get(k) ?? 0));
      values.set(name, { value, valid: c >= this.minConfidence, confidence: c, side });
    };
    for (const spec of SIDE_SPECS) {
      for (const side of SIDES) {
        const needed = spec.joints.map((j) => joint(side, j));
        const local: P = {};
        spec.joints.forEach((j, i) => (local[j] = pts.get(needed[i]!) ?? null));
        build(`${spec.name}_${side}`, needed, spec.compute(local), side);
      }
      this.aggregate(spec.name, values);
    }
    this.global(pts, build);
    return { t: frame.t, values };
  }

  private aggregate(name: string, values: Map<string, Measurement>): void {
    const left = values.get(`${name}_left`)!;
    const right = values.get(`${name}_right`)!;
    values.set(name, { ...(this.side === "left" ? left : right) });
    const both = [left, right].filter((m) => m.valid && m.value !== null);
    const c = both.length ? Math.min(...both.map((m) => m.confidence)) : 0;
    const put = (suffix: string, value: Maybe<number>, side: Side): void => {
      values.set(`${name}_${suffix}`, { value, valid: value !== null, confidence: value !== null ? c : 0, side });
    };
    const pair = both.length === 2;
    const [a, b] = both;
    put("mean", pair ? (a!.value! + b!.value!) / 2 : null, "both");
    put("asym", pair ? Math.abs(a!.value! - b!.value!) : null, "both");
    const low = pair && b!.value! < a!.value! ? b : a;
    const high = pair && b!.value! > a!.value! ? b : a;
    put("min", low?.value ?? null, low?.side ?? "none");
    put("max", high?.value ?? null, high?.side ?? "none");
  }

  private global(
    pts: Map<number, Point>,
    build: (name: string, needed: number[], value: Maybe<number>, side: Side) => void,
  ): void {
    const at = (k: number): Maybe<Point> => pts.get(k) ?? null;
    const torsoPoints = [LM.LEFT_SHOULDER, LM.RIGHT_SHOULDER, LM.LEFT_HIP, LM.RIGHT_HIP];
    const ls = at(LM.LEFT_SHOULDER);
    const rs = at(LM.RIGHT_SHOULDER);
    const shoulders = g.midpoint(ls, rs);
    const hips = g.midpoint(at(LM.LEFT_HIP), at(LM.RIGHT_HIP));
    const torso = g.distance(shoulders, hips);
    build("torso_inclination", torsoPoints, g.inclinationFromVertical(hips, shoulders), "none");
    build("view_ratio", torsoPoints, g.relative(g.distance(ls, rs), torso), "none");
    build(
      "stance",
      [...torsoPoints, LM.LEFT_ANKLE, LM.RIGHT_ANKLE],
      g.relative(g.distance(at(LM.LEFT_ANKLE), at(LM.RIGHT_ANKLE)), torso),
      "both",
    );
  }
}
