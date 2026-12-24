import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";

/** Собирает sw.js: список файлов сборки и версия кэша берутся из их содержимого. */
function serviceWorker(): Plugin {
  const dist = resolve(import.meta.dirname, "dist");
  return {
    name: "service-worker",
    apply: "build",
    closeBundle() {
      const walk = (dir: string): string[] =>
        readdirSync(dir).flatMap((n) => {
          const p = join(dir, n);
          return statSync(p).isDirectory() ? walk(p) : [p];
        });
      const files = walk(dist).filter((f) => !/sw\.js$|\.map$|\.txt$/.test(f));
      const hash = createHash("sha256");
      for (const f of files) hash.update(relative(dist, f)).update(readFileSync(f));
      const names = files.map((f) => relative(dist, f).replaceAll("\\", "/"));
      // Тяжёлые файлы распознавания кэшируются при первом использовании, а не при открытии страницы.
      const shell = names.filter((n) => !n.startsWith("vision/"));
      const source = readFileSync(resolve(import.meta.dirname, "src/sw.js"), "utf-8")
        .replace("__VERSION__", hash.digest("hex").slice(0, 12))
        .replace("__SHELL__", JSON.stringify(["./", ...shell.filter((n) => n !== "index.html")]));
      writeFileSync(join(dist, "sw.js"), source);
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [serviceWorker()],
  build: { target: "es2022", chunkSizeWarningLimit: 700 },
  test: { include: ["tests/**/*.test.ts"] },
} as Parameters<typeof defineConfig>[0]);
