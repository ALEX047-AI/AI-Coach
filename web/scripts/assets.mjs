/**
 * Готовит распознавание для работы без сети: WASM из пакета MediaPipe и модели с официального адреса.
 * Размер и SHA-256 моделей проверяются по каталогу, выгруженному из ядра.
 *
 *   node scripts/assets.mjs [--models ПАПКА]   взять уже загруженные модели из папки
 */
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const { models } = JSON.parse(readFileSync(join(root, "src/generated/catalog.json"), "utf-8"));
const out = join(root, "public", "vision");
const flag = process.argv.indexOf("--models");
const local = flag > 0 ? process.argv[flag + 1] : process.env.AI_COACH_TEST_MODELS;

mkdirSync(out, { recursive: true });
const pkg = join(root, "node_modules/@mediapipe/tasks-vision");
for (const name of ["vision_wasm_internal.js", "vision_wasm_internal.wasm"]) copyFileSync(join(pkg, "wasm", name), join(out, name));
copyFileSync(join(pkg, "LICENSE"), join(out, "MEDIAPIPE_LICENSE.txt"));

const valid = (bytes, m) => bytes.length === m.size && createHash("sha256").update(bytes).digest("hex") === m.sha256;

for (const m of Object.values(models)) {
  const file = join(out, `${m.id}.task`);
  if (existsSync(file) && valid(readFileSync(file), m)) continue;
  const copy = local && join(local, `${m.id}.task`);
  let bytes;
  if (copy && existsSync(copy)) bytes = readFileSync(copy);
  else {
    console.log(`Загрузка ${m.title}…`);
    const r = await fetch(m.url);
    if (!r.ok) throw new Error(`${m.id}: HTTP ${r.status}`);
    bytes = Buffer.from(await r.arrayBuffer());
  }
  if (!valid(bytes, m)) throw new Error(`${m.id}: размер или SHA-256 не совпали, файл не сохранён`);
  writeFileSync(file, bytes);
}
console.log(`Готово: ${out}`);
