/** История и программы в IndexedDB этого устройства. На сервер ничего не отправляется: сервера нет. */
import { EXERCISES, type Plan } from "../core/catalog";
import type { SessionRecord } from "../core/session";
import { type Course, validCourse } from "./course";
import type { Motion } from "./motion";

const VERSION = 2;
export const BACKUP_SCHEMA = "ai-coach/web-backup";
/** courses — полигоны, runs — их прохождения, motions — объёмные записи подходов. */
const STORES = ["sessions", "plans", "courses", "runs", "motions"] as const;
type StoreName = (typeof STORES)[number];
let opened: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  opened ??= new Promise((resolve, reject) => {
    const r = indexedDB.open("ai-coach", VERSION);
    r.onupgradeneeded = () => {
      for (const name of STORES) if (!r.result.objectStoreNames.contains(name)) r.result.createObjectStore(name, { keyPath: "id" });
    };
    r.onsuccess = () => {
      // Другая вкладка с новой версией приложения обновляет хранилище: эта его отпускает.
      r.result.onversionchange = () => {
        r.result.close();
        opened = null;
      };
      resolve(r.result);
    };
    r.onerror = () => {
      opened = null;
      reject(r.error ?? new Error("IndexedDB"));
    };
  });
  return opened;
}


async function run<T>(store: StoreName, mode: IDBTransactionMode, work: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T> {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, mode);
    const request = work(tx.objectStore(store));
    // Запись считается сохранённой после завершения транзакции, а не запроса.
    tx.oncomplete = () => resolve(request ? request.result : (undefined as T));
    tx.onerror = tx.onabort = () => reject(tx.error ?? new Error("IndexedDB"));
  });
}

export const saveSession = (s: SessionRecord): Promise<unknown> => run("sessions", "readwrite", (o) => o.put(s));
export const getSession = (id: string): Promise<SessionRecord | undefined> => run("sessions", "readonly", (o) => o.get(id));
export async function deleteSession(id: string): Promise<void> {
  await run("sessions", "readwrite", (o) => o.delete(id));
  await run("motions", "readwrite", (o) => o.delete(id));
}
export async function sessions(): Promise<SessionRecord[]> {
  const rows = await run<SessionRecord[]>("sessions", "readonly", (o) => o.getAll());
  return rows.sort((a, b) => b.started_at.localeCompare(a.started_at));
}

export const savePlan = (p: Plan): Promise<unknown> => run("plans", "readwrite", (o) => o.put(p));
export const deletePlan = (id: string): Promise<unknown> => run("plans", "readwrite", (o) => o.delete(id));
export const plans = (): Promise<Plan[]> => run("plans", "readonly", (o) => o.getAll());

/** Прохождение полигона. */
export interface CourseRun {
  id: string;
  course_id: string;
  title: string;
  started_at: string;
  seconds: number;
  stations: number;
  planned: number;
  distance: number;
  demo: boolean;
}
export const saveCourse = (c: Course): Promise<unknown> => run("courses", "readwrite", (o) => o.put(c));
export const deleteCourse = (id: string): Promise<unknown> => run("courses", "readwrite", (o) => o.delete(id));
export async function courses(): Promise<Course[]> {
  const rows = await run<Course[]>("courses", "readonly", (o) => o.getAll());
  return rows.sort((a, b) => b.updated.localeCompare(a.updated));
}
export const saveRun = (r: CourseRun): Promise<unknown> => run("runs", "readwrite", (o) => o.put(r));
export async function runs(): Promise<CourseRun[]> {
  const rows = await run<CourseRun[]>("runs", "readonly", (o) => o.getAll());
  return rows.sort((a, b) => b.started_at.localeCompare(a.started_at));
}
export const saveMotion = (m: Motion): Promise<unknown> => run("motions", "readwrite", (o) => o.put(m));
export const getMotion = (id: string): Promise<Motion | undefined> => run("motions", "readonly", (o) => o.get(id));

export async function wipe(): Promise<void> {
  for (const name of STORES) await run(name, "readwrite", (o) => void o.clear());
}

export async function backup(): Promise<string> {
  return JSON.stringify({ schema: BACKUP_SCHEMA, version: 2, sessions: await sessions(), plans: await plans(), courses: await courses(), runs: await runs() });
}

const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function validSession(s: SessionRecord): boolean {
  return (
    typeof s?.id === "string" && EXERCISES.has(s.exercise_id) && !Number.isNaN(Date.parse(s.started_at)) &&
    ["camera", "video", "synthetic"].includes(s.origin) &&
    [s.duration_s, s.frames_total, s.frames_usable].every((v) => isNumber(v) && v >= 0) &&
    Array.isArray(s.reps) && s.reps.every((r) => isNumber(r.started_at) && isNumber(r.ended_at) && typeof r.status === "string") &&
    Array.isArray(s.events) && s.events.every((e) => typeof e.code === "string") &&
    Array.isArray(s.series) && s.series.every((p) => isNumber(p?.[0]) && (p[1] === null || isNumber(p[1])))
  );
}

export function validPlan(p: Plan): boolean {
  return (
    typeof p?.id === "string" && typeof p.description === "string" && typeof p.title === "string" && p.title.trim().length > 0 && p.title.length <= 80 &&
    Array.isArray(p.exercises) && p.exercises.length > 0 && p.exercises.length <= 30 &&
    p.exercises.every((e) => {
      const ex = EXERCISES.get(e.exercise_id);
      const [goal, other] = ex?.kind === "hold" ? [e.hold_seconds, e.reps] : [e.reps, e.hold_seconds];
      return ex && other === null && isNumber(goal) && goal > 0 && Number.isInteger(e.sets) && e.sets > 0 && e.sets <= 20 && isNumber(e.rest_seconds) && e.rest_seconds >= 0;
    })
  );
}

const validRun = (r: CourseRun): boolean =>
  typeof r?.id === "string" && typeof r.course_id === "string" && typeof r.title === "string" && r.title.length <= 80 && !Number.isNaN(Date.parse(r.started_at)) &&
  [r.seconds, r.stations, r.planned, r.distance].every((v) => isNumber(v) && v >= 0) && typeof r.demo === "boolean";

/** Файл проверяется целиком до записи: повреждённая копия ничего не меняет. */
export async function restore(text: string): Promise<{ sessions: number; plans: number; courses: number }> {
  let data: { schema?: string; version?: number; sessions?: SessionRecord[]; plans?: Plan[]; courses?: Course[]; runs?: CourseRun[] };
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("not-json");
  }
  const rows = data?.sessions;
  const programs = data?.plans;
  // В копиях прежней версии полигонов нет.
  const [yards, passed] = data?.version === 1 ? [[], []] : [data?.courses, data?.runs];
  if (data?.schema !== BACKUP_SCHEMA || ![1, 2].includes(data.version!) || !Array.isArray(yards) || !Array.isArray(passed) || !Array.isArray(rows) || !Array.isArray(programs)) throw new Error("schema");
  if (!rows.every(validSession) || !programs.every(validPlan) || !yards.every(validCourse) || !passed.every(validRun)) throw new Error("content");
  for (const s of rows) await saveSession(s);
  for (const p of programs) await savePlan(p);
  for (const c of yards) await saveCourse(c);
  for (const r of passed) await saveRun(r);
  return { sessions: rows.length, plans: programs.length, courses: yards.length };
}
