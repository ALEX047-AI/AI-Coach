import { describe, expect, test } from "vitest";
import { validPlan } from "../src/app/db";
import { beaten, score, weekDays } from "../src/app/progress";
import { Runner } from "../src/app/runner";
import { DEFAULTS, parseSettings } from "../src/app/settings";
import { demoDuration, demoExpected, demoPose } from "../src/app/sources";
import { catalog, EXERCISES, getExercise, type Plan } from "../src/core/catalog";
import { AnalysisSession, type SessionRecord } from "../src/core/session";
import { niceTicks } from "../src/ui/charts";

const plan = (...items: Partial<Plan["exercises"][number]>[]): Plan => ({
  id: "p", title: "Проверка", description: "", origin: "user",
  exercises: items.map((e) => ({ exercise_id: "squat", sets: 1, reps: 5, hold_seconds: null, rest_seconds: 0, ...e })),
});

function toActive(r: Runner, now: number): number {
  r.observe(now, true);
  r.observe(now + 1, true);
  r.tick(now + 1 + 3);
  expect(r.stage).toBe("active");
  return now + 4;
}

describe("ход тренировки", () => {
  test("отсчёт начинается только после секунды непрерывной видимости", () => {
    const r = new Runner(plan({}), 3);
    r.observe(0, true);
    r.observe(0.9, false);
    r.observe(1, true);
    r.observe(1.9, true);
    expect(r.stage).toBe("check");
    r.observe(2, true);
    expect(r.stage).toBe("countdown");
    r.tick(4.9);
    expect(r.stage).toBe("countdown");
    r.tick(5);
    expect(r.stage).toBe("active");
  });

  test("после подхода идёт отдых, затем новая проверка положения", () => {
    const r = new Runner(plan({ sets: 2, rest_seconds: 30 }), 3);
    let now = toActive(r, 0);
    expect(r.reached(4, 0)).toBe(false);
    expect(r.reached(5, 0)).toBe(true);
    r.completeSet(now);
    expect(r.stage).toBe("rest");
    expect(r.remaining(now + 10)).toBe(20);
    r.tick(now + 30);
    expect([r.stage, r.current.index]).toEqual(["check", 2]);
    now = toActive(r, now + 30);
    r.completeSet(now);
    expect([r.stage, r.completed]).toEqual(["done", 2]);
  });

  test("пауза останавливает отдых и отсчёт", () => {
    const r = new Runner(plan({ sets: 2, rest_seconds: 30 }), 3);
    const now = toActive(r, 0);
    r.completeSet(now);
    r.pause(now + 10);
    r.tick(now + 1000);
    expect([r.stage, r.remaining(now + 1000)]).toEqual(["rest", 20]);
    r.resume(now + 1000);
    expect(r.remaining(now + 1005)).toBe(15);
  });

  test("цель статического упражнения — секунды", () => {
    const r = new Runner(plan({ exercise_id: "plank", reps: null, hold_seconds: 20 }), 0);
    expect([r.reached(99, 19.9), r.reached(0, 20)]).toEqual([false, true]);
  });
});

test("повреждённые настройки заменяются значениями по умолчанию", () => {
  expect(parseSettings(null)).toEqual(DEFAULTS);
  for (const bad of ["{", "null", "[]", '"x"', "7"]) expect(parseSettings(bad), bad).toEqual(DEFAULTS);
  const s = parseSettings(JSON.stringify({ language: "xx", theme: 1, model: "../evil", facing: "up", countdown: 900, voice: false, чужое: 1 }));
  expect(s).toEqual({ ...DEFAULTS, countdown: 15, voice: false });
});

test("готовые программы допустимы, испорченные отклоняются", () => {
  for (const p of catalog.plans) expect(validPlan(p), p.title).toBe(true);
  const bad = [
    plan(), plan({ exercise_id: "нет" }), plan({ sets: 0 }), plan({ sets: 1.5 }), plan({ reps: 0 }), plan({ reps: null }), plan({ hold_seconds: 5 }),
    plan({ exercise_id: "plank" }), plan({ rest_seconds: -1 }), { ...plan({}), title: "  " }, null as unknown as Plan,
  ];
  for (const p of bad) expect(Boolean(validPlan(p)), JSON.stringify(p)).toBe(false);
});

test.each([...EXERCISES.keys()])("демонстрация %s считается полностью", (id) => {
  const session = new AnalysisSession(getExercise(id));
  for (let i = 0; i / 30 < demoDuration(id) * 2; i++) session.process(demoPose(id, i / 30));
  session.finish();
  const reps = session.toRecord({ origin: "synthetic", detector: "synthetic", model_id: "", source_label: "" }).reps;
  if (getExercise(id).kind === "hold") expect(reps.reduce((s, r) => s + r.ended_at - r.started_at, 0)).toBeGreaterThan(demoDuration(id));
  else expect(reps.filter((r) => r.status === "complete").length).toBe(demoExpected(id) * 2);
});

test("поза демонстрации определена и до начала отсчёта", () => {
  // Метка requestAnimationFrame бывает раньше performance.now() того же кадра.
  expect(demoPose("squat", -0.01).points).toEqual(demoPose("squat", 0).points);
});

test("деления оси целые и накрывают наибольшее значение", () => {
  for (const max of [0, 1, 2, 3, 7, 10, 48, 101, 999]) {
    const ticks = niceTicks(max);
    expect(ticks.every(Number.isInteger)).toBe(true);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(max);
    expect(ticks.length).toBeLessThanOrEqual(6);
  }
});

describe("неделя и рекорды", () => {
  const row = (id: string, started_at: string, reps: number, changes = {}): SessionRecord =>
    ({ id, started_at, exercise_id: "squat", origin: "camera", events: [], reps: Array.from({ length: reps }, () => ({ status: "complete", started_at: 0, ended_at: 2 })), ...changes }) as unknown as SessionRecord;

  test("неделя начинается с понедельника, демонстрации и видео дней не добавляют", () => {
    const sunday = new Date(2026, 11, 27, 23, 0);
    const at = (day: number): string => new Date(2026, 11, day, 12).toISOString();
    const rows = [row("a", at(20), 5), row("b", at(21), 5), row("c", at(27), 5), row("d", at(23), 5, { origin: "synthetic" }), row("e", at(24), 5, { origin: "video" })];
    expect(weekDays(rows, sunday)).toEqual([true, false, false, false, false, false, true]);
  });

  test("рекорд сравнивается с прежними подходами того же упражнения", () => {
    const old = [row("a", "2026-12-20T10:00:00Z", 8), row("b", "2026-12-21T10:00:00Z", 12, { origin: "synthetic" }), row("c", "2026-12-21T10:00:00Z", 30, { exercise_id: "lunge" })];
    expect(beaten(old, row("n", "2026-12-22T10:00:00Z", 9))).toBe(8);
    expect(beaten(old, row("n", "2026-12-22T10:00:00Z", 8))).toBeNull();
    expect(beaten([], row("n", "2026-12-22T10:00:00Z", 9))).toBeNull();
    expect(beaten(old, row("n", "2026-12-22T10:00:00Z", 9, { origin: "synthetic" }))).toBeNull();
  });

  test("у планки считается самое долгое удержание", () => {
    expect(score(row("p", "2026-12-22T10:00:00Z", 0, { exercise_id: "plank", reps: [{ started_at: 0, ended_at: 12.7 }, { started_at: 20, ended_at: 25 }] }))).toBe(12);
  });

  test("цель недели из чужого файла настроек остаётся в пределах", () => {
    expect([parseSettings('{"weekGoal": 99}').weekGoal, parseSettings('{"weekGoal": "5"}').weekGoal]).toEqual([7, 3]);
  });
});
