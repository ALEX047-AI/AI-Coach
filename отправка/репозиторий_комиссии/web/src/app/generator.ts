/** Личный план на неделю: понятные правила вместо «умного» подбора. Общий пример, а не назначение врача или тренера. */
import { getExercise, type Plan, type PlanItem } from "../core/catalog";
import type { SessionRecord } from "../core/session";
import { score } from "./progress";

export const GOALS = { tone: "Общая форма", strength: "Сила", endurance: "Выносливость", core: "Корпус и осанка" } as const;
export const LEVELS = { "1": "Начинаю", "2": "Занимаюсь иногда", "3": "Занимаюсь регулярно" } as const;
export interface Wish {
  goal: keyof typeof GOALS;
  level: keyof typeof LEVELS;
  days: number;
  minutes: number;
}
export const WISH: Wish = { goal: "tone", level: "1", days: 3, minutes: 20 };

/** Очередь упражнений каждой цели: дни берут их по кругу, поэтому соседние дни не повторяются. */
const QUEUE: Record<Wish["goal"], string[]> = {
  tone: ["squat", "push_up", "jumping_jack", "glute_bridge", "lateral_raise", "plank", "lunge", "biceps_curl", "knee_raise", "torso_bend", "overhead_raise", "calf_raise"],
  strength: ["squat", "push_up", "glute_bridge", "biceps_curl", "lunge", "overhead_raise", "plank", "lateral_raise", "calf_raise"],
  endurance: ["jumping_jack", "squat", "knee_raise", "push_up", "lunge", "plank", "calf_raise"],
  core: ["plank", "glute_bridge", "torso_bend", "knee_raise", "push_up", "lateral_raise", "overhead_raise"],
};
const REPS: Record<Wish["goal"], number> = { tone: 8, strength: 6, endurance: 12, core: 8 };
const REST: Record<Wish["goal"], number> = { tone: 40, strength: 60, endurance: 25, core: 35 };
const REP_S = 3.2;
/** Подход вместе с отдыхом и подготовкой, секунды. */
const setSeconds = (e: PlanItem): number => (e.hold_seconds ?? (e.reps ?? 0) * REP_S) + e.rest_seconds + 5;
export const planMinutes = (p: Plan): number => Math.max(1, Math.round(p.exercises.reduce((n, e) => n + e.sets * setSeconds(e), 0) / 60));

export function makeWeek(w: Wish): Plan[] {
  const level = Number(w.level);
  const queue = QUEUE[w.goal];
  let at = 0;
  return Array.from({ length: w.days }, (_, day) => {
    const items: PlanItem[] = [];
    let left = w.minutes * 60;
    while (items.length < queue.length) {
      const id = queue[at % queue.length]!;
      const hold = getExercise(id).kind === "hold";
      const item: PlanItem = { exercise_id: id, sets: 1 + level, reps: hold ? null : REPS[w.goal] + (level - 1) * 3, hold_seconds: hold ? 15 + level * 10 : null, rest_seconds: REST[w.goal] };
      const cost = item.sets * setSeconds(item);
      if (items.length >= 2 && cost > left) break;
      items.push(item);
      left -= cost;
      at += 1;
    }
    return { id: `week-${day + 1}`, title: `День ${day + 1}`, description: "", origin: "week", exercises: items };
  });
}

/** Сколько последних подходов с целью должно получиться, чтобы план стал труднее. */
const ENOUGH = 2;
/** План с увеличенной целью для упражнений, которые уже выполнены полностью; null — увеличивать рано. */
export function harder(p: Plan, rows: SessionRecord[]): Plan | null {
  let grown = false;
  const exercises = p.exercises.map((e) => {
    const goal = e.hold_seconds ?? e.reps!;
    const last = rows.filter((r) => r.exercise_id === e.exercise_id && r.origin === "camera").sort((a, b) => b.started_at.localeCompare(a.started_at)).slice(0, ENOUGH);
    const top = e.hold_seconds !== null ? 180 : 30;
    if (last.length < ENOUGH || goal >= top || !last.every((r) => score(r) >= goal)) return e;
    grown = true;
    return e.hold_seconds !== null ? { ...e, hold_seconds: Math.min(top, goal + 5) } : { ...e, reps: Math.min(top, goal + Math.max(1, Math.round(goal * 0.1))) };
  });
  return grown ? { ...p, exercises } : null;
}
