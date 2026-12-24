/** Ключ перевода — русская строка, как в программе для компьютера. */
import { catalog, type Unit } from "../core/catalog";
import { formatValue } from "../core/feedback";
import EN from "./en.json";
import { settings } from "./settings";

const english: Record<string, string> = { ...catalog.en, ...EN };

export const isRu = (): boolean => settings.value.language === "ru";
export const t = (text: string): string => (isRu() ? text : (english[text] ?? text));

export function plural(n: number, one: string, few: string, many: string): string {
  if (!isRu()) return `${n} ${t(n === 1 ? one : many)}`;
  const d = n % 10;
  const h = n % 100;
  return `${n} ${d === 1 && h !== 11 ? one : d >= 2 && d <= 4 && !(h >= 12 && h <= 14) ? few : many}`;
}

export function clock(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = String(total % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

const locale = (): string => (isRu() ? "ru-RU" : "en-GB");
export const dateTime = (iso: string): string =>
  new Date(iso).toLocaleString(locale(), { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
export const shortDate = (d: Date): string => d.toLocaleDateString(locale(), { day: "2-digit", month: "2-digit" });

export function value(v: number | null, unit: Unit | null): string {
  if (v === null) return "—";
  const text = formatValue(v, unit);
  return isRu() ? text : text.replace(" с", " s").replace("°/с", "°/s");
}

export const percent = (part: number): string => `${Math.round(part * 100)}%`;
export const decimal = (v: number): string => (isRu() ? String(v).replace(".", ",") : String(v));
