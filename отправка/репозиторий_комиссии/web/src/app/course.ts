/** Полигон: площадка, снаряды, маршрут, проверка расстановки и готовые трассы. Без графики, поэтому проверяется тестами. */
import { EXERCISES, getExercise, type Plan } from "../core/catalog";

export type Pass = "start" | "finish" | "over" | "under" | "crawl" | "climb" | "along" | "weave" | "step" | "stop";
export type SizeKey = "w" | "h" | "d";
/** Границы размера в метрах: наименьший, наибольший, обычный, шаг. */
export type Range = readonly [number, number, number, number];

export interface Kind {
  title: string;
  note: string;
  /** Ширина поперёк бега, высота, длина вдоль бега. */
  size: Record<SizeKey, Range>;
  /** Число повторяющихся частей: конусов, шин, ступеней. */
  count?: readonly [number, number, number];
  countTitle?: string;
  pass: Pass;
  color: string;
  exercise: string | null;
  goal: number;
}

const FIXED = (v: number): Range => [v, v, v, 0.1];

export const KINDS = {
  start: { title: "Старт", note: "Отсюда начинается маршрут.", size: { w: [1, 6, 2.4, 0.1], h: [2, 4, 2.6, 0.1], d: FIXED(0.3) }, pass: "start", color: "#C8FF4D", exercise: null, goal: 0 },
  finish: { title: "Финиш", note: "Здесь заканчивается круг.", size: { w: [1, 6, 2.4, 0.1], h: [2, 4, 2.6, 0.1], d: FIXED(0.3) }, pass: "finish", color: "#F2F3F8", exercise: null, goal: 0 },
  barrier: { title: "Барьер", note: "Перепрыгнуть, не задев планку.", size: { w: [0.6, 3, 1.2, 0.1], h: [0.15, 1.1, 0.5, 0.05], d: [0.05, 0.6, 0.5, 0.05] }, pass: "over", color: "#FF7A45", exercise: "knee_raise", goal: 10 },
  low_bar: { title: "Низкая перекладина", note: "Пройти под ней в глубоком приседе.", size: { w: [0.8, 3, 1.4, 0.1], h: [0.8, 1.7, 1.2, 0.05], d: FIXED(0.1) }, pass: "under", color: "#FFC53D", exercise: "squat", goal: 8 },
  wall: { title: "Стенка", note: "Запрыгнуть, подтянуться и перелезть.", size: { w: [1, 4, 2, 0.1], h: [0.8, 2.6, 1.5, 0.1], d: [0.1, 0.6, 0.2, 0.05] }, pass: "climb", color: "#B9875A", exercise: "push_up", goal: 6 },
  box: { title: "Тумба", note: "Запрыгнуть наверх и мягко спуститься.", size: { w: [0.4, 1.5, 0.8, 0.1], h: [0.2, 1.1, 0.5, 0.05], d: [0.4, 1.5, 0.8, 0.1] }, pass: "along", color: "#D9A066", exercise: "calf_raise", goal: 12 },
  tunnel: { title: "Тоннель", note: "Проползти на локтях и коленях.", size: { w: [0.7, 2, 1, 0.1], h: [0.6, 1.4, 0.85, 0.05], d: [1, 8, 3, 0.25] }, pass: "crawl", color: "#7C83FF", exercise: "plank", goal: 15 },
  net: { title: "Сетка", note: "Проползти под натянутой сеткой.", size: { w: [1, 4, 2, 0.1], h: [0.5, 1.2, 0.7, 0.05], d: [2, 10, 4, 0.25] }, pass: "crawl", color: "#36CFC9", exercise: "plank", goal: 20 },
  ladder: { title: "Координационная лестница", note: "Частые шаги: каждая стопа в каждую ячейку.", size: { w: [0.4, 0.8, 0.5, 0.05], h: FIXED(0.02), d: [2, 10, 4, 0.5] }, count: [4, 24, 10], countTitle: "Ячейки", pass: "step", color: "#FFE14D", exercise: "jumping_jack", goal: 10 },
  tires: { title: "Шины", note: "Наступать в центр каждой, высоко поднимая колени.", size: { w: [1, 2, 1.2, 0.1], h: [0.12, 0.35, 0.2, 0.01], d: [1.5, 8, 3.5, 0.25] }, count: [4, 16, 8], countTitle: "Шины", pass: "step", color: "#3A3D4A", exercise: "knee_raise", goal: 12 },
  beam: { title: "Бревно", note: "Пройти, удерживая равновесие.", size: { w: [0.1, 0.5, 0.2, 0.02], h: [0.1, 1.2, 0.35, 0.05], d: [1.5, 8, 4, 0.25] }, pass: "along", color: "#A9764A", exercise: "calf_raise", goal: 10 },
  ramp: { title: "Рампа", note: "Подъём, площадка и спуск.", size: { w: [0.8, 3, 1.4, 0.1], h: [0.2, 1.5, 0.7, 0.05], d: [2, 8, 4, 0.25] }, pass: "along", color: "#8C93B8", exercise: "lunge", goal: 8 },
  cones: { title: "Конусы", note: "Пробежать змейкой между ними.", size: { w: [0.2, 0.4, 0.28, 0.02], h: [0.2, 0.7, 0.4, 0.05], d: [2, 14, 6, 0.5] }, count: [3, 12, 5], countTitle: "Конусы", pass: "weave", color: "#FF5C39", exercise: null, goal: 0 },
  dumbbells: { title: "Гантели", note: "Станция с весом: сгибания или подъёмы рук.", size: { w: [0.8, 2.4, 1.4, 0.1], h: [0.5, 1.1, 0.8, 0.05], d: [0.3, 0.7, 0.45, 0.05] }, count: [1, 6, 4], countTitle: "Пары", pass: "stop", color: "#5B8CFF", exercise: "biceps_curl", goal: 10 },
  mat: { title: "Коврик", note: "Станция на полу: планка, отжимания, мостик.", size: { w: [0.5, 1.5, 0.7, 0.05], h: FIXED(0.02), d: [1.5, 2.5, 1.9, 0.1] }, pass: "stop", color: "#9254DE", exercise: "push_up", goal: 8 },
  rings: { title: "Кольца на стойке", note: "Станция: подъёмы рук над головой.", size: { w: [1, 2.4, 1.6, 0.1], h: [2, 3.2, 2.5, 0.1], d: FIXED(0.6) }, pass: "stop", color: "#F759AB", exercise: "overhead_raise", goal: 10 },
  platform: { title: "Круг для упражнения", note: "Свободная станция с любым упражнением.", size: { w: [1, 3, 1.6, 0.1], h: [0.04, 0.2, 0.06, 0.02], d: [1, 3, 1.6, 0.1] }, pass: "stop", color: "#C8FF4D", exercise: "squat", goal: 10 },
} as const satisfies Record<string, Kind>;
export type KindId = keyof typeof KINDS;
export const kindOf = (id: KindId): Kind => KINDS[id];

export interface Item {
  id: string;
  kind: KindId;
  x: number;
  z: number;
  /** Направление прохождения, градусы: 0 — вдоль длины площадки. */
  turn: number;
  w: number;
  h: number;
  d: number;
  count: number;
  color: string;
  exercise: string | null;
  /** Повторения, а для удержаний — секунды. */
  goal: number;
}

export const SURFACES = { rubber: "Резина", grass: "Газон", sand: "Песок", wood: "Паркет", asphalt: "Асфальт" } as const;
export const LIGHTS = { day: "День", evening: "Закат", night: "Прожекторы", hall: "Зал" } as const;

export interface Course {
  id: string;
  title: string;
  /** Размеры площадки в метрах: x — ширина, z — длина. */
  width: number;
  length: number;
  surface: keyof typeof SURFACES;
  light: keyof typeof LIGHTS;
  fence: boolean;
  laps: number;
  /** Скорость бега между снарядами, метров в секунду. */
  speed: number;
  /** Порядок в списке — порядок прохождения. */
  items: Item[];
  updated: string;
}

export const LIMITS = { width: [4, 40], length: [6, 80], laps: [1, 10], speed: [1, 6], items: 40 } as const;
const newId = (): string => crypto.randomUUID().replaceAll("-", "").slice(0, 12);
export const clamp = (v: number, a: number, b: number): number => Math.min(b, Math.max(a, v));
export const snap = (v: number, step: number): number => Math.round(Math.round(v / step) * step * 1000) / 1000;

export function makeItem(kind: KindId, x: number, z: number, turn = 0, changes: Partial<Item> = {}): Item {
  const k = kindOf(kind);
  return { id: newId(), kind, x, z, turn, w: k.size.w[2], h: k.size.h[2], d: k.size.d[2], count: k.count?.[2] ?? 1, color: k.color, exercise: k.exercise, goal: k.goal, ...changes };
}

export function emptyCourse(title: string): Course {
  return {
    id: newId(), title, width: 12, length: 24, surface: "rubber", light: "evening", fence: true, laps: 1, speed: 3, updated: new Date().toISOString(),
    items: [makeItem("start", 0, -10), makeItem("finish", 0, 10)],
  };
}

const rad = (deg: number): number => (deg * Math.PI) / 180;
export interface Spot { x: number; z: number }
/** Точка снаряда: вперёд по ходу и вбок. */
export const local = (i: Item, along: number, side = 0): Spot => ({
  x: i.x + Math.sin(rad(i.turn)) * along + Math.cos(rad(i.turn)) * side,
  z: i.z + Math.cos(rad(i.turn)) * along - Math.sin(rad(i.turn)) * side,
});

/** Ширина и длина места, которое снаряд занимает на площадке. */
export function footprint(i: Item): { w: number; d: number } {
  const pad = i.kind === "barrier" || i.kind === "low_bar" || i.kind === "wall" ? 0.15 : 0;
  return { w: i.w + pad, d: i.d };
}
export function corners(i: Item): Spot[] {
  const { w, d } = footprint(i);
  return [local(i, d / 2, w / 2), local(i, d / 2, -w / 2), local(i, -d / 2, -w / 2), local(i, -d / 2, w / 2)];
}

/** Пересекаются ли два повёрнутых прямоугольника: проверка по разделяющей оси. */
export function overlap(a: Item, b: Item): boolean {
  const [p, q] = [corners(a), corners(b)];
  for (const turn of [a.turn, a.turn + 90, b.turn, b.turn + 90]) {
    const [sx, sz] = [Math.sin(rad(turn)), Math.cos(rad(turn))];
    const side = (c: Spot[]): [number, number] => {
      const v = c.map((s) => s.x * sx + s.z * sz);
      return [Math.min(...v), Math.max(...v)];
    };
    const [[a0, a1], [b0, b1]] = [side(p), side(q)];
    if (a1 <= b0 + 1e-6 || b1 <= a0 + 1e-6) return false;
  }
  return true;
}

export type Leg =
  | { type: "run"; from: Spot; to: Spot; distance: number; seconds: number; at: number }
  | { type: "pass"; item: Item; from: Spot; to: Spot; distance: number; seconds: number; at: number }
  | { type: "station"; item: Item; spot: Spot; seconds: number; distance: 0; at: number };

export interface Route { legs: Leg[]; distance: number; seconds: number }
/** Во сколько раз снаряд проходится медленнее бега. */
const SLOW: Record<Pass, number> = { start: 1, finish: 1, over: 1.15, under: 2, crawl: 4, climb: 3, along: 1.8, weave: 1.4, step: 1.8, stop: 1.5 };
/** Время на одно повторение для оценки длительности, секунды. */
const REP_S: Record<string, number> = { squat: 3, push_up: 2.8, lunge: 3.4, lateral_raise: 2.8, biceps_curl: 2.8, overhead_raise: 3, torso_bend: 3.2, knee_raise: 1.9, jumping_jack: 1.7, glute_bridge: 3, calf_raise: 2.2 };
export const isHoldId = (id: string): boolean => getExercise(id).kind === "hold";
export const stationSeconds = (i: Item): number => (i.exercise ? (isHoldId(i.exercise) ? i.goal : i.goal * (REP_S[i.exercise] ?? 3)) + 1.5 : 0);
const far = (a: Spot, b: Spot): number => Math.hypot(a.x - b.x, a.z - b.z);

/** Сколько места нужно перед снарядом и после него, чтобы оттолкнуться и приземлиться. */
const margin = (i: Item): number => ({ over: 0.75, climb: 0.7, under: 0.5, crawl: 0.5, along: 0.45, weave: 0.4, step: 0.3, stop: 0, start: 0, finish: 0 })[kindOf(i.kind).pass];

/** Путь спортсмена: бег по прямой от снаряда к снаряду, прохождение и упражнение на каждом. */
export function route(c: Course): Route {
  const legs: Leg[] = [];
  let [at, distance] = [0, 0];
  let here: Spot | null = null;
  const add = (leg: Omit<Leg, "at">): void => {
    legs.push({ ...leg, at } as Leg);
    at += leg.seconds;
    distance += leg.distance;
  };
  const go = (to: Spot): void => {
    if (here) {
      const d = far(here, to);
      if (d > 0.05) add({ type: "run", from: here, to, distance: d, seconds: d / c.speed } as Omit<Leg, "at">);
    }
    here = to;
  };
  const middle = c.items.filter((i) => i.kind !== "start" && i.kind !== "finish");
  const start = c.items.find((i) => i.kind === "start");
  const finish = c.items.find((i) => i.kind === "finish");
  for (let lap = 0; lap < c.laps; lap++) {
    if (start) go({ x: start.x, z: start.z });
    for (const i of middle) {
      const pass = kindOf(i.kind).pass;
      const station = i.exercise ? ({ type: "station", item: i, seconds: stationSeconds(i), distance: 0 } as const) : null;
      if (pass === "stop") {
        // Перед стойкой останавливаются, на коврик и круг заходят.
        const spot = i.kind === "dumbbells" ? local(i, -i.d / 2 - 0.55) : { x: i.x, z: i.z };
        go(spot);
        if (station) add({ ...station, spot } as Omit<Leg, "at">);
        continue;
      }
      const half = i.d / 2 + margin(i);
      const [from, to] = [local(i, -half), local(i, half)];
      go(from);
      if (station) add({ ...station, spot: from } as Omit<Leg, "at">);
      add({ type: "pass", item: i, from, to, distance: half * 2, seconds: (half * 2 * SLOW[pass]) / c.speed } as Omit<Leg, "at">);
      here = to;
    }
    if (finish) go({ x: finish.x, z: finish.z });
  }
  return { legs, distance, seconds: at };
}

export const stations = (c: Course): Item[] => c.items.filter((i) => i.exercise && i.goal > 0);

export interface Problem { level: "error" | "warning"; text: string; items: string[] }

export function check(c: Course): Problem[] {
  const out: Problem[] = [];
  const add = (level: Problem["level"], text: string, ...items: Item[]): void => void out.push({ level, text, items: items.map((i) => i.id) });
  if (c.items.filter((i) => i.kind === "start").length !== 1) add("error", "Нужен ровно один старт.");
  if (c.items.filter((i) => i.kind === "finish").length !== 1) add("error", "Нужен ровно один финиш.");
  if (!stations(c).length) add("error", "Ни на одном снаряде нет упражнения: камере нечего считать.");
  for (const i of c.items) {
    if (corners(i).some((p) => Math.abs(p.x) > c.width / 2 + 1e-6 || Math.abs(p.z) > c.length / 2 + 1e-6)) add("error", "Снаряд выходит за край площадки.", i);
  }
  const solid = c.items.filter((i) => i.kind !== "start" && i.kind !== "finish");
  solid.forEach((a, n) => solid.slice(n + 1).forEach((b) => {
    if (overlap(a, b)) add("error", "Снаряды стоят друг на друге.", a, b);
  }));
  const views = new Set(stations(c).map((i) => getExercise(i.exercise!).views[0]!));
  if (views.size > 1) add("warning", "Часть упражнений снимается сбоку, часть спереди: на этих станциях нужно повернуться к камере.");
  const middle = solid.filter((i) => margin(i) > 0);
  middle.forEach((a, n) => {
    const b = middle[n + 1];
    if (!b || overlap(a, b)) return;
    const gap = far(local(a, a.d / 2), local(b, -b.d / 2));
    if (gap < 1.2) add("warning", "Между снарядами меньше 1,2 м: для разбега и приземления тесно.", a, b);
  });
  return out;
}

const num = (v: unknown, a: number, b: number): v is number => typeof v === "number" && Number.isFinite(v) && v >= a - 1e-6 && v <= b + 1e-6;
const HEX = /^#[0-9a-f]{6}$/i;

/** Файл или запись из хранилища: принимается только то, что редактор мог создать сам. */
export function validCourse(c: Course): boolean {
  return (
    typeof c?.id === "string" && /^[\w-]{1,40}$/.test(c.id) && typeof c.title === "string" && c.title.trim().length > 0 && c.title.length <= 80 &&
    num(c.width, ...LIMITS.width) && num(c.length, ...LIMITS.length) && num(c.speed, ...LIMITS.speed) && num(c.laps, ...LIMITS.laps) && Number.isInteger(c.laps) &&
    Object.hasOwn(SURFACES, c.surface) && Object.hasOwn(LIGHTS, c.light) && typeof c.fence === "boolean" && !Number.isNaN(Date.parse(c.updated)) &&
    Array.isArray(c.items) && c.items.length <= LIMITS.items && new Set(c.items.map((i) => i?.id)).size === c.items.length &&
    c.items.every((i) => {
      if (typeof i?.id !== "string" || !Object.hasOwn(KINDS, i.kind)) return false;
      const k = kindOf(i.kind);
      return (
        num(i.x, -LIMITS.width[1], LIMITS.width[1]) && num(i.z, -LIMITS.length[1], LIMITS.length[1]) && num(i.turn, -360, 360) &&
        (["w", "h", "d"] as const).every((s) => num(i[s], k.size[s][0], k.size[s][1])) && num(i.count, k.count?.[0] ?? 1, k.count?.[1] ?? 1) && Number.isInteger(i.count) &&
        typeof i.color === "string" && HEX.test(i.color) && (i.exercise === null || EXERCISES.has(i.exercise)) && num(i.goal, 0, 600) && Number.isInteger(i.goal)
      );
    })
  );
}

/** Готовые трассы. Расстояния и состав — общие примеры, а не нормативы. */
function preset(id: string, title: string, note: string, shape: Partial<Course>, items: Item[]): Preset {
  const course = { ...emptyCourse(title), ...shape, id, items: items.map((i, n) => ({ ...i, id: `${id}-${n}` })), updated: "2026-12-24T00:00:00.000Z" };
  return { note, course };
}
export interface Preset { note: string; course: Course }
const m = makeItem;
export const PRESETS: Preset[] = [
  preset("ready-room", "Комната", "Пять станций на девяти метрах: хватит коврика и места перед камерой.", { width: 6, length: 9, surface: "wood", light: "hall", fence: false, laps: 2, speed: 2 }, [
    m("start", 0, -4, 0, { w: 1.6 }), m("platform", -1.6, -2.2, 0, { exercise: "squat", goal: 10 }), m("mat", 1.6, -1, 0, { exercise: "push_up", goal: 6 }),
    m("dumbbells", -1.9, 0.6, 0, { w: 1.2, goal: 8 }), m("mat", 1.6, 2, 0, { exercise: "glute_bridge", goal: 10, color: "#36CFC9" }), m("platform", -1.5, 2.8, 0, { exercise: "jumping_jack", goal: 12, color: "#FFC53D" }), m("finish", 0, 4.1, 0, { w: 1.6 }),
  ]),
  preset("ready-obstacles", "Полоса препятствий", "Барьеры, стенка, тоннель и бревно: у каждого снаряда своё упражнение.", { width: 14, length: 34, surface: "rubber", light: "evening", laps: 1, speed: 3.2 }, [
    m("start", -4, -15.5), m("barrier", -4, -12), m("barrier", -4, -9, 0, { h: 0.65, exercise: null, goal: 0 }), m("low_bar", -4, -5.6), m("tunnel", -4, 0), m("box", -4, 5, 0), m("wall", -4, 9.5),
    m("tires", 0.5, 13, 90), m("beam", 4.2, 7.5, 180), m("cones", 4.2, 0, 180), m("ramp", 4.2, -7, 180), m("mat", 4.2, -11.6, 180), m("finish", 4.2, -14.8, 180),
  ]),
  preset("ready-legs", "Ноги и прыжки", "Лестница, барьеры и тумбы: много шагов и приседаний.", { width: 12, length: 28, surface: "grass", light: "day", laps: 2, speed: 3 }, [
    m("start", -3, -12.5), m("ladder", -3, -8.6), m("barrier", -3, -4, 0, { h: 0.4 }), m("barrier", -3, -1.6, 0, { h: 0.5, exercise: null, goal: 0 }), m("box", -3, 2, 0, { h: 0.45, exercise: "squat", goal: 10 }), m("ramp", -3, 7.5, 0),
    m("platform", 3, 11, 180, { exercise: "calf_raise", goal: 15 }), m("cones", 3, 5, 180), m("tires", 3, -3, 180), m("finish", 3, -11, 180),
  ]),
  preset("ready-core", "Корпус и руки", "Станции на ковриках, гантели и кольца. Бега мало.", { width: 12, length: 16, surface: "wood", light: "hall", laps: 2, speed: 2.4, fence: false }, [
    m("start", -3.5, -7), m("mat", -3.5, -4, 0, { exercise: "plank", goal: 30 }), m("dumbbells", -3.5, 0, 0), m("rings", -3.5, 4, 0), m("mat", 0, 6, 90, { exercise: "glute_bridge", goal: 12, color: "#36CFC9" }),
    m("platform", 3.5, 3, 180, { exercise: "torso_bend", goal: 10 }), m("dumbbells", 3.5, -0.8, 180, { exercise: "lateral_raise", goal: 10, color: "#F759AB" }), m("mat", 3.5, -4, 180, { goal: 8 }), m("finish", 3.5, -7, 180),
  ]),
  preset("ready-night", "Ночной марафон", "Большая площадка под прожекторами: все виды снарядов и три круга.", { width: 24, length: 48, surface: "asphalt", light: "night", laps: 3, speed: 3.6 }, [
    m("start", -8, -22), m("ladder", -8, -17, 0, { d: 5, count: 12 }), m("barrier", -8, -11.5, 0, { h: 0.6 }), m("net", -8, -6), m("wall", -8, 0, 0, { h: 1.8 }), m("beam", -8, 6.5, 0, { h: 0.6, d: 5 }), m("low_bar", -8, 12, 0, { h: 1.1 }),
    m("tires", -4, 19, 90, { count: 10, d: 4.5 }), m("ramp", 3, 19, 90, { h: 1 }), m("dumbbells", 8, 14, 180), m("cones", 8, 8, 180, { count: 7, d: 8 }), m("box", 8, 0.5, 180, { h: 0.6 }), m("rings", 8, -4, 180), m("tunnel", 8, -10, 180, { d: 4 }), m("mat", 8, -16, 180, { exercise: "push_up", goal: 10 }), m("finish", 8, -21.5, 180),
  ]),
];

/** Тренировка по полигону: каждая станция — подход, отдых между подходами — время бега до следующей станции. */
export function runPlan(c: Course): { plan: Plan; first: number; stops: Extract<Leg, { type: "station" }>[]; route: Route } {
  const r = route(c);
  const stops = r.legs.filter((l) => l.type === "station");
  const exercises = stops.map((l, n) => {
    const hold = isHoldId(l.item.exercise!);
    const next = stops[n + 1];
    return { exercise_id: l.item.exercise!, sets: 1, reps: hold ? null : l.item.goal, hold_seconds: hold ? l.item.goal : null, rest_seconds: next ? Math.max(0.5, next.at - l.at - l.seconds) : 0 };
  });
  return { plan: { id: `course-${c.id}`, title: c.title, description: "", origin: "course", exercises }, first: Math.max(3, stops[0]?.at ?? 0), stops, route: r };
}
