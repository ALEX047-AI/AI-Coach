/** История и программы в IndexedDB этого устройства. На сервер ничего не отправляется: сервера нет. */
import { EXERCISES, type Plan } from "../core/catalog";
import type { SessionRecord } from "../core/session";

const VERSION = 1;
export const BACKUP_SCHEMA = "ai-coach/web-backup";
let opened: Promise<IDBDatabase> | null = null;

function open(): Promise<IDBDatabase> {
  opened ??= new Promise((resolve, reject) => {
    const r = indexedDB.open("ai-coach", VERSION);
    r.onupgradeneeded = () => {
      r.result.createObjectStore("sessions", { keyPath: "id" });
      r.result.createObjectStore("plans", { keyPath: "id" });
    };
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => {
      opened = null;
      reject(r.error ?? new Error("IndexedDB"));
    };
  });
  return opened;
}

type StoreName = "sessions" | "plans";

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
export const deleteSession = (id: string): Promise<unknown> => run("sessions", "readwrite", (o) => o.delete(id));
export async function sessions(): Promise<SessionRecord[]> {
  const rows = await run<SessionRecord[]>("sessions", "readonly", (o) => o.getAll());
  return rows.sort((a, b) => b.started_at.localeCompare(a.started_at));
}

export const savePlan = (p: Plan): Promise<unknown> => run("plans", "readwrite", (o) => o.put(p));
export const deletePlan = (id: string): Promise<unknown> => run("plans", "readwrite", (o) => o.delete(id));
export const plans = (): Promise<Plan[]> => run("plans", "readonly", (o) => o.getAll());

export async function wipe(): Promise<void> {
  await run("sessions", "readwrite", (o) => void o.clear());
  await run("plans", "readwrite", (o) => void o.clear());
}

export async function backup(): Promise<string> {
  return JSON.stringify({ schema: BACKUP_SCHEMA, version: 1, sessions: await sessions(), plans: await plans() });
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

/** Файл проверяется целиком до записи: повреждённая копия ничего не меняет. */
export async function restore(text: string): Promise<{ sessions: number; plans: number }> {
  let data: { schema?: string; version?: number; sessions?: SessionRecord[]; plans?: Plan[] };
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("not-json");
  }
  const rows = data?.sessions;
  const programs = data?.plans;
  if (data?.schema !== BACKUP_SCHEMA || data.version !== 1 || !Array.isArray(rows) || !Array.isArray(programs)) throw new Error("schema");
  if (!rows.every(validSession) || !programs.every(validPlan)) throw new Error("content");
  for (const s of rows) await saveSession(s);
  for (const p of programs) await savePlan(p);
  return { sessions: rows.length, plans: programs.length };
}
