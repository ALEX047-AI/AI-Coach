import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { expect, test } from "vitest";
import EN from "../src/app/en.json";
import { catalog } from "../src/core/catalog";

const src = resolve(import.meta.dirname, "../src");
const walk = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]));

/** Все русские строковые литералы интерфейса, кроме комментариев. */
function literals(): Set<string> {
  const found = new Set<string>();
  for (const file of [...walk(join(src, "app")), ...walk(join(src, "ui"))].filter((f) => /\.tsx?$/.test(f))) {
    const code = readFileSync(file, "utf-8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|\s)\/\/.*$/gm, "");
    for (const m of code.matchAll(/"([^"\n]*[А-Яа-яЁё][^"\n]*)"/g)) found.add(m[1]!);
  }
  return found;
}

// Название языка пишется на нём самом, « с» заменяет value(), «пустая программа» видна только разработчику.
const KEPT = new Set(["Русский", "пустая программа", " с", "°/с"]);

test("у каждой строки интерфейса есть английский перевод", () => {
  const known: Record<string, string> = { ...catalog.en, ...EN };
  expect([...literals()].filter((s) => !KEPT.has(s) && !known[s])).toEqual([]);
});

test("в словаре веб-версии нет лишних строк", () => {
  const used = literals();
  expect(Object.keys(EN).filter((s) => !used.has(s))).toEqual([]);
});
