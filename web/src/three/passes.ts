/** Прохождение полигона: где спортсмен в момент t и в какой позе. Высоты и время берутся из размеров снарядов. */
import { Vector3 } from "three";
import { type Course, type Item, kindOf, type Leg, local, type Route, type Spot } from "../app/course";
import { figure, idle, moveAt, run, straight } from "./moves";
import { ANKLE_Y, type Joints, LENGTH, mix } from "./rig";

type Side = "l" | "r";
const V = (x: number, y: number, z: number): Vector3 => new Vector3(x, y, z);
const sign = (s: Side): number => (s === "l" ? 1 : -1);
const lerp = (a: number, b: number, k: number): number => a + (b - a) * k;
const ease = (p: number): number => p * p * (3 - 2 * p);
const part = (v: number, a: number, b: number): number => Math.min(1, Math.max(0, (v - a) / (b - a)));
const REACH = LENGTH.upperarm + LENGTH.forearm;
/** Шагов на метр при беге и ходьбе. */
const STRIDE = 0.95;

/** Поджатые ноги в верхней точке прыжка. */
const tuck = (deep: number): Joints => figure({
  hips: V(0, straight, 0), lean: 18 + 16 * deep, ankle: (s) => (s === "l" ? V(0.1, 0.34 + 0.22 * deep, 0.34) : V(-0.1, 0.42 + 0.16 * deep, -0.22)), toe: (s) => V(0, s === "l" ? -0.05 : -0.9, 1), knee: () => V(0, 0, 1),
  wrist: (s, p) => p.clone().add(V(0.28 * sign(s), s === "l" ? -0.2 : 0.05, s === "l" ? -0.12 : 0.34)), elbow: (s) => V(sign(s), -0.4, -0.4),
});

/** Бег в приседе под перекладиной: чем ниже проход, тем ниже таз. */
function crouch(phase: number, height: number): Joints {
  const hips = Math.min(0.82, Math.max(0.46, height - 0.55));
  const lean = lerp(66, 26, part(hips, 0.46, 0.82));
  const step = (s: Side): number => (((phase + (s === "l" ? 0 : 1)) % 2) + 2) % 2;
  return figure({
    hips: V(0, hips, -0.12), lean, look: lean * 0.55, knee: (s) => V(0.25 * sign(s), 0, 1),
    ankle: (s) => (step(s) < 1 ? V(0.13 * sign(s), ANKLE_Y, lerp(0.26, -0.3, step(s))) : V(0.13 * sign(s), ANKLE_Y + 0.13 * Math.sin(Math.PI * (step(s) - 1)), lerp(-0.3, 0.26, ease(step(s) - 1)))),
    wrist: (s, p) => p.clone().add(V(0.05 * sign(s), -0.26, 0.24 + 0.08 * Math.sin(phase * Math.PI + (s === "l" ? 0 : Math.PI)))), elbow: (s) => V(0.5 * sign(s), -0.4, -1),
  });
}

/** Ползком на локтях и коленях. */
function crawl(phase: number, height: number): Joints {
  const hips = Math.min(0.4, Math.max(0.2, height - 0.32));
  const swing = (s: Side): number => Math.sin(phase * Math.PI + (s === "l" ? 0 : Math.PI));
  return figure({
    hips: V(0, hips, -0.25), lean: 88, look: 38, knee: (s) => V(0.75 * sign(s), -0.7, 0.45),
    ankle: (s) => V(0.17 * sign(s), 0.07, -0.72 - 0.16 * swing(s)), toe: () => V(0, -0.35, -1),
    wrist: (s, p) => V(0.17 * sign(s), 0.05, p.z + 0.32 - 0.13 * swing(s)), elbow: (s) => V(0.6 * sign(s), -1, -0.2), hand: () => V(0, -0.02, 1),
  });
}

/** Ходьба с разведёнными руками: бревно и рампа. */
function balance(phase: number, narrow: boolean): Joints {
  const wide = narrow ? 0.045 : 0.1;
  const p = (s: Side): number => (((phase + (s === "l" ? 0 : 1)) % 2) + 2) % 2;
  return figure({
    hips: V(0, straight - 0.035, 0), lean: 5, knee: () => V(0, 0, 1),
    ankle: (s) => (p(s) < 1 ? V(wide * sign(s), ANKLE_Y, lerp(0.27, -0.27, p(s))) : V((wide + 0.05 * Math.sin(Math.PI * (p(s) - 1))) * sign(s), ANKLE_Y + 0.12 * Math.sin(Math.PI * (p(s) - 1)), lerp(-0.27, 0.27, ease(p(s) - 1)))),
    wrist: (s, q) => (narrow ? q.clone().add(V(REACH * 0.95 * sign(s), 0.02 + 0.09 * Math.sin(phase * 2.4) * sign(s), 0.04)) : q.clone().add(V(0.14 * sign(s), -0.44, 0.2 * Math.cos(phase * Math.PI) * sign(s)))), elbow: () => V(0, -1, -0.6),
  });
}

/** Высокие колени в лестнице и шинах. */
function highKnees(phase: number, lift: number): Joints {
  const p = (s: Side): number => (((phase + (s === "l" ? 0 : 1)) % 2) + 2) % 2;
  const up = (s: Side): number => (p(s) < 1 ? 0 : Math.sin(Math.PI * (p(s) - 1)));
  return figure({
    hips: V(0, straight - 0.02, 0), lean: 7, knee: () => V(0, 0, 1), ankle: (s) => V(0.1 * sign(s), ANKLE_Y + lift * up(s), lerp(0.06, 0.24, up(s)) - 0.1), toe: (s) => V(0.05 * sign(s), -0.24 - 0.3 * up(s), 1),
    wrist: (s, q) => q.clone().add(V(0.04 * sign(s), -0.2, 0.2 + 0.16 * Math.cos(phase * Math.PI) * sign(s))), elbow: (s) => V(0.25 * sign(s), -0.4, -1),
  });
}

/** Стенка: руки на верх, перенос таза, мягкий спуск. Высота таза отсчитывается от верха. */
const hangUp = (h: number): Joints => figure({
  hips: V(0, straight, 0), ankle: (s) => V(0.12 * sign(s), ANKLE_Y + (s === "l" ? 0.34 : 0.05), s === "l" ? 0.22 : -0.04), toe: () => V(0, 0.2, 1), knee: () => V(0, 0.2, 1), lean: 4, look: 18,
  wrist: (s, p) => V(0.22 * sign(s), Math.min(p.y + REACH * 0.95, h + 0.04), 0.3), elbow: (s) => V(0.5 * sign(s), -0.6, -0.4),
});
const vault = (): Joints => figure({
  hips: V(0, straight, 0), lean: 62, look: 20, ankle: (s) => V(0.26 * sign(s) + 0.1, 0.62, s === "l" ? -0.02 : -0.4), toe: () => V(0, -0.4, 1), knee: (s) => V(0.8 * sign(s), 0, 1),
  wrist: (s, p) => p.clone().add(V(0.06 * sign(s), -REACH * 0.9, 0.05)), elbow: (s) => V(0.6 * sign(s), 0, -0.8),
});
const land = (): Joints => figure({
  hips: V(0, 0.62, -0.16), lean: 34, look: 14, ankle: (s) => V(0.15 * sign(s), ANKLE_Y, 0), knee: (s) => V(0.25 * sign(s), 0, 1), wrist: (s, p) => p.clone().add(V(0.22 * sign(s), -0.3, 0.26)), elbow: (s) => V(sign(s), -0.5, -0.4),
});

/** Высота опоры на снаряде на расстоянии вперёд от его середины. */
export function elevation(i: Item, along: number): number {
  const half = i.d / 2;
  if (Math.abs(along) > half) return 0;
  if (i.kind === "ramp") return i.h * Math.min(1, (half - Math.abs(along)) / (i.d * 0.34));
  return i.h;
}

export interface Shot {
  joints: Joints;
  position: Vector3;
  /** Направление взгляда, радианы. */
  heading: number;
  leg: number;
  station: Item | null;
}

const heading = (a: Spot, b: Spot, before: number): number => (Math.hypot(b.x - a.x, b.z - a.z) < 1e-3 ? before : Math.atan2(b.x - a.x, b.z - a.z));

function pass(i: Item, leg: Extract<Leg, { type: "pass" }>, k: number): Pick<Shot, "joints" | "position"> {
  const total = leg.distance;
  const along = (k - 0.5) * total;
  const phase = k * total * STRIDE;
  const at = (a: number, side: number, y: number): Vector3 => {
    const p = local(i, a, side);
    return V(p.x, y, p.z);
  };
  switch (kindOf(i.kind).pass) {
    case "over": {
      // Дуга прыжка проходит над планкой с запасом: стопы поджаты на 0,3 м.
      const air = Math.sin(Math.PI * k);
      return { joints: mix(run(phase + 0.4), tuck(Math.min(1, i.h)), Math.min(1, air * 1.5)), position: at(along, 0, Math.max(0, i.h - 0.22) * air + 0.1 * air) };
    }
    case "under": {
      const low = Math.sin(Math.PI * Math.min(1, Math.max(0, k))) ** 0.5;
      return { joints: mix(run(phase), crouch(phase, i.h), Math.min(1, low * 1.3)), position: at(along, 0, 0) };
    }
    case "crawl": {
      const down = Math.min(1, part(k, 0, 0.1), 1 - part(k, 0.9, 1));
      return { joints: mix(crouch(phase, 1), crawl(phase * 1.6, i.h), ease(down)), position: at(along, 0, 0) };
    }
    case "climb": {
      const top = Math.max(0, i.h - 0.62);
      const [a, b, c] = [part(k, 0, 0.35), part(k, 0.35, 0.62), part(k, 0.62, 0.86)];
      const y = k < 0.62 ? Math.max(0, i.h - 1.25) * ease(a) + (top - Math.max(0, i.h - 1.25)) * ease(b) : top * (1 - c * c);
      const joints = k < 0.35 ? mix(idle(0), hangUp(i.h - Math.max(0, i.h - 1.25) * ease(a)), Math.min(1, a * 3)) : k < 0.62 ? mix(hangUp(1.25), vault(), ease(b)) : k < 0.86 ? mix(vault(), land(), ease(c)) : mix(land(), run(0.4), part(k, 0.86, 1));
      const edge = i.d / 2 + 0.34;
      const z = k < 0.35 ? lerp(-total / 2, -edge, part(k, 0, 0.12)) : k < 0.62 ? lerp(-edge, 0, ease(b)) : k < 0.86 ? lerp(0, edge + 0.1, c) : lerp(edge + 0.1, total / 2, part(k, 0.86, 1));
      return { joints, position: at(z, 0, y) };
    }
    case "along": {
      if (i.kind === "ramp") return { joints: mix(run(phase), balance(phase, false), 0.35), position: at(along, 0, elevation(i, along)) };
      const edge = 0.3;
      const [up, down] = [part(along, -i.d / 2 - edge, -i.d / 2 + 0.12), part(along, i.d / 2 - 0.12, i.d / 2 + edge)];
      const hop = Math.sin(Math.PI * up) + Math.sin(Math.PI * down);
      const y = i.h * (ease(up) - ease(down)) + (0.12 + 0.1 * i.h) * hop;
      const walk = balance(phase * 1.15, i.kind === "beam");
      return { joints: hop > 0.01 ? mix(walk, tuck(0.35), Math.min(1, hop * 0.9) * Math.min(1, 0.4 + i.h)) : walk, position: at(along, 0, y) };
    }
    case "weave": {
      const gap = i.d / Math.max(1, i.count - 1);
      const inside = Math.min(part(k, 0, 0.12), 1 - part(k, 0.88, 1));
      return { joints: run(phase * 1.15), position: at(along, Math.cos(((along + i.d / 2) / gap) * Math.PI) * (i.w / 2 + 0.38) * inside, 0) };
    }
    case "step":
      return { joints: highKnees(((along + i.d / 2) / (i.d / i.count)) * 1, i.kind === "tires" ? i.h + 0.2 : 0.22), position: at(along, 0, 0) };
    default:
      return { joints: run(phase), position: at(along, 0, 0) };
  }
}

/** Состояние в момент t. На станции время упражнения задаёт stationTime: при работе с камерой его ведёт человек. */
export function shotAt(c: Course, r: Route, t: number, stationTime?: number): Shot {
  const legs = r.legs;
  const start = c.items.find((i) => i.kind === "start");
  if (!legs.length) return { joints: idle(t), position: V(start?.x ?? 0, 0, start?.z ?? 0), heading: 0, leg: 0, station: null };
  let n = legs.findIndex((l) => t < l.at + l.seconds);
  if (n < 0) n = legs.length - 1;
  const leg = legs[n]!;
  const inside = Math.min(leg.seconds, Math.max(0, t - leg.at));
  if (t >= r.seconds) {
    const end = leg.type === "station" ? leg.spot : leg.to;
    const turn = leg.type === "station" ? (leg.item.turn * Math.PI) / 180 : heading(leg.from, leg.to, 0);
    return { joints: mix(idle(t), figure({ hips: V(0, straight, 0), ankle: (s) => V(0.16 * sign(s), ANKLE_Y, 0), wrist: (s, p) => p.clone().add(V(0.3 * sign(s), REACH * 0.8, 0.02)), elbow: (s) => V(sign(s), 0, -0.3), look: 12 }), Math.min(1, (t - r.seconds) * 2)), position: V(end.x, 0, end.z), heading: turn, leg: n, station: null };
  }
  if (leg.type === "station") {
    const i = leg.item;
    const own = stationTime ?? inside - 0.75;
    const y = kindOf(i.kind).pass === "stop" && i.kind !== "dumbbells" && i.kind !== "rings" ? i.h : 0;
    const working = own >= 0 && (stationTime !== undefined || inside < leg.seconds - 0.75);
    return { joints: working && i.exercise ? moveAt(i.exercise, own).joints : idle(t), position: V(leg.spot.x, y, leg.spot.z), heading: (i.turn * Math.PI) / 180, leg: n, station: i };
  }
  const k = leg.seconds ? inside / leg.seconds : 1;
  if (leg.type === "pass") return { ...pass(leg.item, leg, k), heading: (leg.item.turn * Math.PI) / 180, leg: n, station: null };
  const p = V(lerp(leg.from.x, leg.to.x, k), 0, lerp(leg.from.z, leg.to.z, k));
  const phase = k * leg.distance * STRIDE;
  // Первые и последние полметра — разгон из стойки и остановка.
  const soft = Math.min(1, (k * leg.distance) / 0.5, ((1 - k) * leg.distance) / 0.4);
  return { joints: soft < 1 ? mix(idle(t), run(phase), soft) : run(phase), position: p, heading: heading(leg.from, leg.to, 0), leg: n, station: null };
}
