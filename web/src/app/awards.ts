/** Достижения, календарь и условная карта нагрузки. Считаются только настоящие тренировки, демонстрации не входят. */
import { EXERCISES, getExercise } from "../core/catalog";
import type { SessionRecord } from "../core/session";
import type { CourseRun } from "./db";
import { MUSCLES, share } from "./muscles";
import { score } from "./progress";

export interface Award { id: string; icon: string; title: string; text: string; have: number; need: number }

const day = (iso: string | Date): string => new Date(iso).toDateString();
const monday = (d: Date): number => new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)).getTime();

/** Недель подряд с тренировкой, считая текущую или прошлую. */
export function streakWeeks(rows: SessionRecord[], now = new Date()): number {
  const weeks = new Set(rows.filter((r) => r.origin === "camera").map((r) => monday(new Date(r.started_at))));
  const back = (n: number): number => monday(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 7 * n));
  let n = weeks.has(back(0)) ? 0 : 1;
  let found = 0;
  while (weeks.has(back(n))) {
    n += 1;
    found += 1;
  }
  return found;
}

export function awards(rows: SessionRecord[], runs: CourseRun[]): Award[] {
  const real = rows.filter((r) => r.origin === "camera");
  const reps = real.filter((r) => getExercise(r.exercise_id).kind !== "hold").reduce((n, r) => n + score(r), 0);
  const holds = Math.max(0, ...real.filter((r) => getExercise(r.exercise_id).kind === "hold").map(score));
  const passed = runs.filter((r) => !r.demo && r.stations === r.planned);
  const best = Math.max(0, ...real.filter((r) => getExercise(r.exercise_id).kind !== "hold").map(score));
  return [
    { id: "first", icon: "spark", title: "Первый подход", text: "Закончить один подход с камерой.", have: real.length, need: 1 },
    { id: "hundred", icon: "flame", title: "Сотня", text: "100 засчитанных повторений.", have: reps, need: 100 },
    { id: "thousand", icon: "flame", title: "Тысяча", text: "1000 засчитанных повторений.", have: reps, need: 1000 },
    { id: "twenty", icon: "up", title: "Двадцать подряд", text: "20 повторений в одном подходе.", have: best, need: 20 },
    { id: "minute", icon: "timer", title: "Минута в планке", text: "Удержать планку 60 секунд.", have: holds, need: 60 },
    { id: "weeks", icon: "history", title: "Месяц без пропусков", text: "Тренироваться четыре недели подряд.", have: streakWeeks(rows), need: 4 },
    { id: "all", icon: "body", title: "Все упражнения", text: "Попробовать каждое из двенадцати.", have: new Set(real.map((r) => r.exercise_id)).size, need: EXERCISES.size },
    { id: "course", icon: "arena", title: "Первый полигон", text: "Пройти любую трассу полностью.", have: passed.length, need: 1 },
    { id: "courses", icon: "trophy", title: "Знаток полигонов", text: "Пройти три разные трассы.", have: new Set(passed.map((r) => r.course_id)).size, need: 3 },
  ];
}

/** Подходов в день за последние недели, столбцы — недели с понедельника. null — день ещё не наступил. */
export function calendar(rows: SessionRecord[], weeks = 12, now = new Date()): { date: Date; sets: number | null }[] {
  const count = new Map<string, number>();
  for (const r of rows) if (r.origin === "camera") count.set(day(r.started_at), (count.get(day(r.started_at)) ?? 0) + 1);
  const first = new Date(monday(now));
  return Array.from({ length: weeks * 7 }, (_, i) => {
    const date = new Date(first.getFullYear(), first.getMonth(), first.getDate() - 7 * (weeks - 1) + i);
    return { date, sets: date > now ? null : (count.get(date.toDateString()) ?? 0) };
  });
}

/** Условная нагрузка мышц за дни: повторения, а у удержаний — каждые три секунды. Помогающим мышцам идёт 0,4. Наибольшая принята за единицу. */
export function load(rows: SessionRecord[], days = 7, now = Date.now()): Record<string, number> {
  const sum: Record<string, number> = {};
  for (const r of rows) {
    if (r.origin === "synthetic" || now - Date.parse(r.started_at) > days * 86_400_000) continue;
    const work = getExercise(r.exercise_id).kind === "hold" ? score(r) / 3 : score(r);
    for (const m of Object.keys(MUSCLES)) {
      const part = share(r.exercise_id, m) * work;
      if (part) sum[m] = (sum[m] ?? 0) + part;
    }
  }
  const top = Math.max(0, ...Object.values(sum));
  return Object.fromEntries(Object.entries(sum).map(([m, v]) => [m, v / top]));
}
