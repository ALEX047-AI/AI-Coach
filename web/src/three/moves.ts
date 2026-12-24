/** Движения трёхмерной фигуры. Каждое задано положением таза, корпуса, кистей и стоп, остальное считает кинематика. */
import { Vector3 } from "three";
import { ANKLE_Y, bend, HIP_X, type Joints, LENGTH, SHOULDER_X, SIDES, type Side, STAND, TORSO } from "./rig";

const V = (x: number, y: number, z: number): Vector3 => new Vector3(x, y, z);
const rad = (deg: number): number => (deg * Math.PI) / 180;
const ease = (p: number): number => p * p * (3 - 2 * p);
const lerp = (a: number, b: number, k: number): number => a + (b - a) * k;
const sign = (s: Side): number => (s === "l" ? 1 : -1);

interface Spec {
  /** Середина тазобедренных суставов. */
  hips: Vector3;
  /** Наклон корпуса вперёд, градусы: 90 — лицом вниз, −90 — лёжа на спине. */
  lean?: number;
  ankle: (s: Side) => Vector3;
  /** Направление стопы. */
  toe?: (s: Side) => Vector3;
  knee?: (s: Side) => Vector3;
  wrist: (s: Side, shoulder: Vector3) => Vector3;
  elbow?: (s: Side) => Vector3;
  hand?: (s: Side) => Vector3;
  /** Подъём взгляда относительно корпуса, градусы. */
  look?: number;
}

export function figure(spec: Spec): Joints {
  const a = rad(spec.lean ?? 0);
  const up = V(0, Math.cos(a), Math.sin(a));
  const front = V(0, -Math.sin(a), Math.cos(a));
  const out = {} as Joints;
  const neck = spec.hips.clone().addScaledVector(up, TORSO);
  const g = rad(spec.look ?? 0);
  const gaze = front.clone().multiplyScalar(Math.cos(g)).addScaledVector(up, Math.sin(g));
  const crown = up.clone().multiplyScalar(Math.cos(g)).addScaledVector(front, -Math.sin(g));
  const skull = neck.clone().addScaledVector(up, 0.12).addScaledVector(crown, 0.13).addScaledVector(gaze, 0.02);
  out.nose = skull.clone().addScaledVector(gaze, 0.1).addScaledVector(crown, -0.02);
  for (const s of SIDES) {
    const k = sign(s);
    out[`ear_${s}`] = skull.clone().add(V(0.075 * k, 0, 0));
    const shoulder = (out[`shoulder_${s}`] = neck.clone().add(V(SHOULDER_X * k, 0, 0)));
    const hip = (out[`hip_${s}`] = spec.hips.clone().add(V(HIP_X * k, 0, 0)));
    const [elbow, wrist] = bend(shoulder, spec.wrist(s, shoulder), LENGTH.upperarm, LENGTH.forearm, spec.elbow?.(s) ?? front.clone().negate());
    const [knee, ankle] = bend(hip, spec.ankle(s), LENGTH.thigh, LENGTH.shin, spec.knee?.(s) ?? V(0.12 * k, 0, 1));
    const palm = spec.hand?.(s) ?? wrist.clone().sub(elbow);
    out[`elbow_${s}`] = elbow;
    out[`wrist_${s}`] = wrist;
    out[`hand_${s}`] = wrist.clone().addScaledVector(palm.normalize(), LENGTH.hand);
    out[`knee_${s}`] = knee;
    out[`ankle_${s}`] = ankle;
    out[`toe_${s}`] = ankle.clone().addScaledVector((spec.toe?.(s) ?? V(0.12 * k, -0.24, 1)).normalize(), LENGTH.foot);
  }
  return out;
}

const REACH = LENGTH.upperarm + LENGTH.forearm;
const feet = (width = 0.13) => (s: Side): Vector3 => V(width * sign(s), ANKLE_Y, 0);
/** Рука, отведённая от корпуса в сторону на угол: 0 — вниз, 180 — вверх. */
const sideways = (deg: number, front = 0.03) => (s: Side, shoulder: Vector3): Vector3 =>
  shoulder.clone().add(V(Math.sin(rad(deg)) * sign(s), -Math.cos(rad(deg)), front).multiplyScalar(REACH * 0.985));
const hang = sideways(9, 0.05);
export const straight = STAND - 0.004;

export interface Move {
  /** Длительность повторения, секунды. */
  period: number;
  /** Ракурс, с которого движение видно и считается. */
  view: "side" | "front";
  /** Положение при степени выполнения k от 0 до 1; n — номер повторения. */
  pose: (k: number, n: number) => Joints;
  /** Доля периода на движение туда, остановку и обратно; остальное — исходное положение. */
  hold?: boolean;
}

export const MOVES: Record<string, Move> = {
  squat: {
    period: 3, view: "side",
    pose: (k) => figure({
      hips: V(0, lerp(straight, 0.47, k), -0.27 * k), lean: 36 * k, ankle: feet(0.17), toe: (s) => V(0.3 * sign(s), -0.24, 1), knee: (s) => V(0.3 * sign(s), 0, 1), look: 18 * k,
      wrist: (s, p) => hang(s, p).lerp(p.clone().add(V(-0.05 * sign(s), 0.02, REACH * 0.97)), k), elbow: (s) => V(0.6 * sign(s), -1, -0.2),
    }),
  },
  push_up: {
    period: 2.8, view: "side",
    pose: (k) => {
      // Тело — прямая линия, которая поворачивается вокруг носков.
      const toe = V(0, 0.16, -0.78);
      const line = LENGTH.thigh + LENGTH.shin;
      const height = lerp(0.553, 0.29, k);
      const angle = Math.asin((height - toe.y) / (line + TORSO));
      const along = V(0, Math.sin(angle), Math.cos(angle));
      const hips = toe.clone().addScaledVector(along, line * 0.997);
      const reach = toe.z + (line + TORSO) * Math.cos(angle * 0.6);
      return figure({
        hips, lean: 90 - (angle * 180) / Math.PI, look: 25,
        ankle: (s) => V(0.07 * sign(s), toe.y, toe.z), toe: () => V(0, -1, 0.25), knee: () => V(0, -1, 0),
        wrist: (s) => V(0.24 * sign(s), 0.05, reach - 0.02), elbow: (s) => V(0.45 * sign(s), 0.25, -1), hand: (s) => V(-0.1 * sign(s), -0.12, 1),
      });
    },
  },
  lunge: {
    period: 3.4, view: "side",
    pose: (k, n) => {
      const lead: Side = n % 2 ? "r" : "l";
      const step = Math.min(1, k * 1.6);
      return figure({
        hips: V(0, lerp(straight, 0.53, ease(Math.max(0, (k - 0.25) / 0.75))) - 0.05 * Math.sin(Math.PI * Math.min(1, k)), 0.42 * step), lean: 4 * k,
        ankle: (s) => (s === lead ? V(0.1 * sign(s), ANKLE_Y + 0.09 * Math.sin(Math.PI * step), 0.86 * step) : V(0.1 * sign(s), ANKLE_Y + 0.1 * k, -0.02 + 0.06 * k)),
        toe: (s) => (s === lead ? V(0, -0.24, 1) : V(0, lerp(-0.24, -1.4, k), 1)), knee: () => V(0, 0, 1),
        wrist: (s, p) => p.clone().add(V(0.12 * sign(s), -0.4, 0.02)), elbow: (s) => V(0.7 * sign(s), 0, -1), hand: (s) => V(-1 * sign(s), -0.4, 0.3),
      });
    },
  },
  plank: {
    period: 4, view: "side", hold: true,
    pose: (k) => {
      const toe = V(0, 0.16, -0.8);
      const angle = 0.115 + 0.004 * k;
      const line = LENGTH.thigh + LENGTH.shin;
      const hips = toe.clone().add(V(0, Math.sin(angle), Math.cos(angle)).multiplyScalar(line * 0.997));
      return figure({
        hips, lean: 90 - (angle * 180) / Math.PI, look: 12, ankle: (s) => V(0.07 * sign(s), toe.y, toe.z), toe: () => V(0, -1, 0.25), knee: () => V(0, -1, 0),
        wrist: (s, p) => V(0.15 * sign(s), 0.05, p.z + 0.25), elbow: () => V(0, -1, -0.12), hand: () => V(0, -0.03, 1),
      });
    },
  },
  lateral_raise: {
    period: 2.8, view: "front",
    pose: (k) => figure({ hips: V(0, straight, 0), ankle: feet(), wrist: sideways(lerp(9, 91, k)), elbow: (s) => V(0.2 * sign(s), -0.4, -1) }),
  },
  biceps_curl: {
    period: 2.8, view: "side",
    pose: (k) => {
      const a = rad(lerp(8, 140, k));
      return figure({
        hips: V(0, straight, 0), ankle: feet(),
        wrist: (s, p) => p.clone().add(V(0.04 * sign(s), -LENGTH.upperarm, 0)).add(V(0, -Math.cos(a), Math.sin(a)).multiplyScalar(LENGTH.forearm)), elbow: () => V(0, 0, -1),
      });
    },
  },
  overhead_raise: {
    period: 3, view: "front",
    pose: (k) => figure({ hips: V(0, straight, 0), ankle: feet(), wrist: sideways(lerp(9, 172, k)), elbow: (s) => V(0.1 * sign(s), 0.1, -1), look: 6 * k }),
  },
  torso_bend: {
    period: 3.2, view: "side",
    pose: (k) => figure({
      hips: V(0, straight - 0.015 * k, -0.13 * k), lean: 74 * k, ankle: feet(), look: 10 * k,
      wrist: (s, p) => p.clone().add(V(0.03 * sign(s), -REACH * 0.985, 0.03)), elbow: () => V(0, 0, -1),
    }),
  },
  knee_raise: {
    period: 1.9, view: "side",
    pose: (k, n) => {
      const lead: Side = n % 2 ? "r" : "l";
      return figure({
        hips: V(0, straight, 0), ankle: (s) => (s === lead ? V(0.11 * sign(s), lerp(ANKLE_Y, 0.56, k), 0.3 * k) : V(0.1 * sign(s), ANKLE_Y, 0)),
        toe: (s) => V(0.05 * sign(s), s === lead ? lerp(-0.24, -0.5, k) : -0.24, 1), knee: () => V(0, 0, 1),
        wrist: (s, p) => p.clone().add(V(0.05 * sign(s), lerp(-0.42, s === lead ? -0.4 : -0.1, k), lerp(0.2, s === lead ? 0.05 : 0.34, k))), elbow: (s) => V(0.2 * sign(s), 0, -1),
      });
    },
  },
  jumping_jack: {
    period: 1.7, view: "front",
    pose: (k) => {
      const hop = 0.07 * Math.sin(Math.PI * Math.min(1, k * 1.0));
      const width = lerp(0.1, 0.42, k);
      const drop = Math.sqrt((LENGTH.thigh + LENGTH.shin) ** 2 - (width - HIP_X) ** 2);
      return figure({
        hips: V(0, ANKLE_Y + drop - 0.006 + hop, 0), ankle: (s) => V(width * sign(s), ANKLE_Y + hop, 0), toe: (s) => V(0.25 * sign(s), -0.24 - hop * 3, 1),
        wrist: sideways(lerp(10, 168, k)), elbow: (s) => V(0.1 * sign(s), 0.1, -1),
      });
    },
  },
  glute_bridge: {
    period: 3, view: "side",
    pose: (k) => {
      // Лопатки лежат на полу, таз поднимается до прямой линии от плеч к коленям.
      const shoulders = V(0, 0.14, -0.5);
      const angle = rad(lerp(-2, 34, k));
      const hips = shoulders.clone().add(V(0, Math.sin(angle), Math.cos(angle)).multiplyScalar(TORSO));
      return figure({
        hips, lean: -90 - (angle * 180) / Math.PI, look: -6 - 32 * k, ankle: (s) => V(0.14 * sign(s), ANKLE_Y, 0.42), toe: () => V(0, -0.24, 1), knee: (s) => V(0.06 * sign(s), 1, 0.2),
        wrist: (s) => V(0.34 * sign(s), 0.05, -0.02), elbow: (s) => V(sign(s), 0.1, 0), hand: () => V(0, 0, 1),
      });
    },
  },
  calf_raise: {
    period: 2.2, view: "side",
    pose: (k) => {
      const lift = 0.1 * k;
      const toe = V(0, lerp(-0.24, -1.02, k), 1).normalize();
      return figure({
        hips: V(0, straight + lift, 0.045 * k), ankle: (s) => V(0.12 * sign(s), ANKLE_Y + lift, 0.045 * k), toe: () => toe.clone(), wrist: hang,
      });
    },
  },
};

/** Степень выполнения внутри повторения: исходное положение, движение, короткая остановка, возврат. */
export function amount(part: number): number {
  if (part < 0.14 || part > 0.9) return 0;
  if (part < 0.46) return ease((part - 0.14) / 0.32);
  if (part < 0.56) return 1;
  return 1 - ease((part - 0.56) / 0.34);
}

export function moveAt(id: string, t: number): { joints: Joints; k: number; rep: number } {
  const m = MOVES[id]!;
  const rep = Math.floor(t / m.period);
  const part = t / m.period - rep;
  const k = m.hold ? (1 - Math.cos(part * 2 * Math.PI)) / 2 : amount(part);
  return { joints: m.pose(k, rep), k, rep };
}

/** Спокойная стойка с дыханием. */
export function idle(t: number): Joints {
  const b = Math.sin(t * 1.6);
  return figure({ hips: V(0, straight - 0.002 + 0.002 * b, 0), ankle: feet(0.14), toe: (s) => V(0.25 * sign(s), -0.24, 1), lean: 0.6 + 0.5 * b, wrist: (s, p) => p.clone().add(V((0.1 + 0.006 * b) * sign(s), -REACH * 0.96, 0.05)) });
}

/** Бег: фаза в шагах, скорость меняет только частоту. */
export function run(phase: number): Joints {
  const leg = (s: Side): { ankle: Vector3; toe: Vector3 } => {
    const p = (((phase + (s === "l" ? 0 : 1)) % 2) + 2) % 2;
    if (p < 0.8) {
      const q = p / 0.8;
      return { ankle: V(0.07 * sign(s), ANKLE_Y + (q > 0.6 ? 0.12 * (q - 0.6) : 0), lerp(0.3, -0.42, q)), toe: V(0, lerp(-0.1, -0.9, Math.max(0, (q - 0.5) * 2)), 1) };
    }
    const q = (p - 0.8) / 1.2;
    return { ankle: V(0.08 * sign(s), ANKLE_Y + 0.05 + 0.44 * Math.sin(Math.PI * Math.min(1, q * 1.05)), lerp(-0.42, 0.3, ease(q))), toe: V(0, lerp(-1.4, -0.1, q), 1) };
  };
  const swing = (s: Side): number => Math.cos((phase + (s === "l" ? 0.1 : 1.1)) * Math.PI);
  return figure({
    hips: V(0, straight - 0.05 + 0.03 * Math.cos((phase - 0.2) * 2 * Math.PI), 0), lean: 9, ankle: (s) => leg(s).ankle, toe: (s) => leg(s).toe, knee: () => V(0, 0, 1),
    wrist: (s, p) => p.clone().add(V(0.02 * sign(s), -0.24 - 0.04 * swing(s), 0.12 - 0.24 * swing(s))), elbow: (s) => V(0.25 * sign(s), -0.3, -1),
  });
}
