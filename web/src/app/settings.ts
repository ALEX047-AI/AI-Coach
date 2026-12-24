/** Настройки хранятся только на устройстве. */
import { signalStore } from "./store-signal";

export interface Settings {
  language: "ru" | "en";
  theme: "auto" | "dark" | "light";
  model: string;
  facing: "user" | "environment";
  voice: boolean;
  countdown: number;
  autoFinish: boolean;
  /** Тренировочных дней в неделю, 0 — без цели. */
  weekGoal: number;
  welcomed: boolean;
  /** Трёхмерный двойник рядом с изображением камеры. */
  twin: boolean;
}

export const DEFAULTS: Settings = {
  language: "ru",
  theme: "dark",
  model: "pose_landmarker_lite",
  facing: "user",
  voice: true,
  countdown: 3,
  autoFinish: true,
  weekGoal: 3,
  welcomed: false,
  twin: true,
};
const KEY = "ai-coach.settings";

/** Недоверенные данные: чужой тип или неизвестное поле заменяется значением по умолчанию. */
export function parseSettings(text: string | null): Settings {
  const out: Settings = { ...DEFAULTS };
  try {
    const raw = JSON.parse(text ?? "{}") as Record<string, unknown>;
    for (const key of Object.keys(DEFAULTS) as (keyof Settings)[]) {
      if (typeof raw?.[key] === typeof DEFAULTS[key]) Object.assign(out, { [key]: raw[key] });
    }
  } catch {
    return { ...DEFAULTS };
  }
  if (!["ru", "en"].includes(out.language)) out.language = DEFAULTS.language;
  if (!["auto", "dark", "light"].includes(out.theme)) out.theme = DEFAULTS.theme;
  if (!["user", "environment"].includes(out.facing)) out.facing = DEFAULTS.facing;
  if (!/^pose_landmarker_(lite|full)$/.test(out.model)) out.model = DEFAULTS.model;
  out.countdown = Math.min(15, Math.max(0, Math.round(out.countdown)));
  out.weekGoal = Math.min(7, Math.max(0, Math.round(out.weekGoal)));
  return out;
}

function read(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null; // хранилище запрещено в приватном режиме
  }
}

export const settings = signalStore(parseSettings(typeof localStorage === "undefined" ? null : read()));

export function update(changes: Partial<Settings>): void {
  settings.set({ ...settings.value, ...changes });
  try {
    localStorage.setItem(KEY, JSON.stringify(settings.value));
  } catch {
    // без постоянного хранилища настройка действует до закрытия вкладки
  }
}
