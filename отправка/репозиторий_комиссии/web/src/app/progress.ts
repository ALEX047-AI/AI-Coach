/** Неделя и личные рекорды. Демонстрации не учитываются. */
import { getExercise } from "../core/catalog";
import { duration } from "../core/fsm";
import type { SessionRecord } from "../core/session";

/** Дни текущей недели с понедельника, в которые была тренировка с камерой. */
export function weekDays(rows: SessionRecord[], now = new Date()): boolean[] {
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));
  const days = Array.from({ length: 7 }, (_, i) => new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + i).toDateString());
  const trained = new Set(rows.filter((r) => r.origin === "camera").map((r) => new Date(r.started_at).toDateString()));
  return days.map((d) => trained.has(d));
}

/** Повторения за подход, а у планки — самое долгое удержание в секундах. */
export function score(r: SessionRecord): number {
  if (getExercise(r.exercise_id).kind === "hold") return Math.floor(Math.max(0, ...r.reps.map(duration)));
  return r.reps.filter((x) => x.status === "complete").length;
}

/** Прежний лучший результат, если новый его превзошёл. Первый подход рекордом не считается. */
export function beaten(rows: SessionRecord[], fresh: SessionRecord): number | null {
  if (fresh.origin === "synthetic") return null;
  const before = rows.filter((r) => r.id !== fresh.id && r.exercise_id === fresh.exercise_id && r.origin !== "synthetic" && r.started_at <= fresh.started_at);
  const top = Math.max(0, ...before.map(score));
  return top > 0 && score(fresh) > top ? top : null;
}
