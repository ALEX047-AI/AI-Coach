import { Vector3 } from "three";
import { expect, test } from "vitest";
import { awards, calendar, load, streakWeeks } from "../src/app/awards";
import { PRESETS, runPlan } from "../src/app/course";
import { validPlan } from "../src/app/db";
import { GOALS, harder, LEVELS, makeWeek, planMinutes, type Wish } from "../src/app/generator";
import { Tape, unpack } from "../src/app/motion";
import { MUSCLES, share, WORK } from "../src/app/muscles";
import { EXERCISES } from "../src/core/catalog";
import type { SessionRecord } from "../src/core/session";
import { toJoints } from "../src/three/mirror";
import { moveAt } from "../src/three/moves";
import { BODY } from "../src/three/rig";

const NOW = new Date("2026-12-24T18:00:00");
const session = (exercise_id: string, reps: number, daysAgo = 0, origin = "camera"): SessionRecord =>
  ({
    id: `${exercise_id}${daysAgo}${Math.random()}`, exercise_id, origin, started_at: new Date(NOW.getTime() - daysAgo * 86_400_000).toISOString(),
    reps: Array.from({ length: reps }, () => ({ status: "complete", started_at: 0, ended_at: 2 })),
  }) as unknown as SessionRecord;

test("у каждого упражнения указаны мышцы, и все они есть на фигуре", () => {
  const regions = new Set(BODY.pieces.map((p) => p.region));
  expect(Object.keys(WORK).sort()).toEqual([...EXERCISES.keys()].sort());
  for (const m of Object.keys(MUSCLES)) expect(regions.has(m), m).toBe(true);
  for (const m of Object.values(WORK).flat(2)) expect(MUSCLES[m], m).toBeDefined();
});

test("план на неделю укладывается во время, проходит проверку программ и растёт с уровнем", () => {
  for (const goal of Object.keys(GOALS) as Wish["goal"][]) for (const level of Object.keys(LEVELS) as Wish["level"][]) for (const days of [2, 6]) for (const minutes of [10, 20, 45]) {
    const week = makeWeek({ goal, level, days, minutes });
    expect(week).toHaveLength(days);
    for (const p of week) {
      expect(validPlan(p)).toBe(true);
      // Меньше двух упражнений в день не бывает, поэтому короткое занятие на высоком уровне может быть длиннее.
      if (p.exercises.length > 2) expect(planMinutes(p)).toBeLessThanOrEqual(minutes + 1);
      expect(new Set(p.exercises.map((e) => e.exercise_id)).size).toBe(p.exercises.length);
    }
  }
  const sum = (level: Wish["level"]) => makeWeek({ goal: "tone", level, days: 1, minutes: 45 })[0]!.exercises[0]!;
  expect(sum("3").reps!).toBeGreaterThan(sum("1").reps!);
});

test("план становится труднее только после двух полных подходов с камерой", () => {
  const plan = makeWeek({ goal: "tone", level: "1", days: 1, minutes: 10 })[0]!;
  const first = plan.exercises[0]!;
  expect(harder(plan, [session(first.exercise_id, first.reps!)])).toBeNull();
  expect(harder(plan, [session(first.exercise_id, 30, 0, "synthetic"), session(first.exercise_id, 30, 1, "synthetic")])).toBeNull();
  expect(harder(plan, [session(first.exercise_id, first.reps!), session(first.exercise_id, first.reps! - 1, 1)])).toBeNull();
  const next = harder(plan, [session(first.exercise_id, first.reps!), session(first.exercise_id, first.reps!, 1)])!;
  expect(next.exercises[0]!.reps).toBe(first.reps! + 1);
  expect(next.exercises.slice(1)).toEqual(plan.exercises.slice(1));
});

test("достижения, серия недель и календарь не учитывают демонстрации", () => {
  const demo = [session("squat", 100, 0, "synthetic")];
  expect(awards(demo, []).every((a) => a.have === 0)).toBe(true);
  expect(streakWeeks(demo, NOW)).toBe(0);
  expect(calendar(demo, 12, NOW).every((c) => !c.sets)).toBe(true);
  const real = [session("squat", 10), session("squat", 10), session("push_up", 10, 7), session("plank", 1, 14), session("squat", 5, 35)];
  expect(streakWeeks(real, NOW)).toBe(3);
  const cells = calendar(real, 12, NOW);
  expect(cells).toHaveLength(84);
  expect(cells.filter((c) => c.sets).map((c) => c.sets)).toEqual([1, 1, 1, 2]);
  expect(cells.filter((c) => c.sets === null)).toHaveLength(3);
  expect(awards(real, []).find((a) => a.id === "hundred")!.have).toBe(35);
});

test("карта нагрузки: наибольшая принята за единицу, старые подходы не входят", () => {
  const map = load([session("squat", 10), session("push_up", 5), session("biceps_curl", 50, 9)], 7, NOW.getTime());
  expect(map.quads).toBe(1);
  expect(map.chest).toBe(0.5);
  expect(map.hamstrings).toBeCloseTo(share("squat", "hamstrings"));
  expect(map.biceps).toBeUndefined();
});

test("тренировка по полигону: подход на каждую станцию, отдых равен времени бега", () => {
  for (const { course } of PRESETS) {
    const { plan, stops, first, route } = runPlan(course);
    expect(plan.exercises).toHaveLength(stops.length);
    expect(first).toBeGreaterThanOrEqual(3);
    const work = stops.reduce((n, s) => n + s.seconds, 0);
    const rest = plan.exercises.reduce((n, e) => n + e.rest_seconds, 0);
    const last = stops.at(-1)!;
    expect(stops[0]!.at + work + rest + route.seconds - last.at - last.seconds).toBeCloseTo(route.seconds, 0);
  }
});

test("объёмная запись: точность до миллиметра, пропуск кадров не сдвигает время", () => {
  const tape = new Tape();
  const world = (x: number) => Float32Array.from({ length: 99 }, (_, i) => x + i / 100);
  tape.add(5, world(0));
  tape.add(5.05, world(9)); // чаще двенадцати раз в секунду не пишется
  for (let i = 1; i < 12; i++) tape.add(5 + i / 12 + 0.001, world(i / 10));
  tape.add(6.5, world(-1));
  const frames = unpack(tape.toMotion("a")!);
  expect(frames).toHaveLength(19);
  expect(frames[3]![36]).toBeCloseTo(0.3 + 0.36, 3);
  expect(frames[18]![0]).toBeCloseTo(-1, 3);
  expect(new Tape().toMotion("a")).toBeNull();
});

test("двойник: точки распознавания собираются в ту же позу и ставятся на пол", () => {
  const j = moveAt("squat", 1.5).joints;
  const centre = j.hip_l.clone().add(j.hip_r).multiplyScalar(0.5);
  const world = new Float32Array(99);
  const put = (k: number, v: Vector3): void => void [v.x - centre.x, centre.y - v.y, centre.z - v.z].forEach((x, a) => (world[k * 3 + a] = x));
  const index = { nose: 0, ear_l: 7, ear_r: 8, shoulder_l: 11, shoulder_r: 12, elbow_l: 13, elbow_r: 14, wrist_l: 15, wrist_r: 16, hip_l: 23, hip_r: 24, knee_l: 25, knee_r: 26, ankle_l: 27, ankle_r: 28, toe_l: 31, toe_r: 32 };
  for (const [name, k] of Object.entries(index)) put(k, j[name as keyof typeof j]);
  for (const k of [17, 19]) put(k, j.hand_l);
  for (const k of [18, 20]) put(k, j.hand_r);
  const back = toJoints(world);
  // Стопы стоят на месте, как и у исходного движения, поэтому сдвиг один на все точки и почти нулевой.
  const shift = back.nose.clone().sub(j.nose);
  expect(shift.length()).toBeLessThan(0.06);
  for (const [name, v] of Object.entries(back)) expect(v.distanceTo(j[name as keyof typeof j].clone().add(shift)), name).toBeLessThan(1e-6);
});
