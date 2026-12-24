/** Собирает программу: node pack.js win32|linux. Перед этим нужна сборка веб-части (npm run build в web). */
import { packager } from "@electron/packager";
import { cpSync, existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const platform = process.argv[2];
if (!["win32", "linux"].includes(platform)) throw new Error("Укажите win32 или linux");
const here = import.meta.dirname;
const dist = resolve(here, "../web/dist");
if (!existsSync(join(dist, "index.html"))) throw new Error("Сначала соберите веб-часть: npm run build в папке web");

const pkg = JSON.parse(readFileSync(join(here, "package.json"), "utf-8"));
const stage = mkdtempSync(join(tmpdir(), "ai-coach-"));
const { name, productName, version, description, author, type, main } = pkg;
writeFileSync(join(stage, "package.json"), JSON.stringify({ name, productName, version, description, author, type, main }));
cpSync(join(here, "main.js"), join(stage, "main.js"));
cpSync(resolve(here, "../packaging/ai-coach.png"), join(stage, "icon.png"));
cpSync(dist, join(stage, "app"), { recursive: true });

const [out] = await packager({
  dir: stage,
  name: productName,
  executableName: platform === "linux" ? "ai-coach" : "AI-Coach",
  platform,
  arch: "x64",
  electronVersion: pkg.devDependencies.electron,
  out: resolve(here, "../dist/app"),
  overwrite: true,
  asar: true,
  prune: false,
  icon: resolve(here, "../packaging/ai-coach.ico"),
  appCopyright: `© 2026 ${author}`,
  win32metadata: { CompanyName: author, FileDescription: "AI-Coach", ProductName: productName },
});
rmSync(stage, { recursive: true });
// Программа говорит на русском и английском, остальные языки Chromium добавили бы 45 МБ.
for (const file of readdirSync(join(out, "locales"))) if (!/^(ru|en-US)\.pak/.test(file)) rmSync(join(out, "locales", file));
for (const file of ["LICENSE", "THIRD_PARTY_NOTICES.md"]) cpSync(resolve(here, "..", file), join(out, file === "LICENSE" ? "LICENSE-AI-Coach.txt" : file));
if (platform === "linux") for (const f of ["ai-coach.desktop", "ai-coach.png"]) cpSync(resolve(here, "../packaging", f), join(out, f));
console.log(out);
