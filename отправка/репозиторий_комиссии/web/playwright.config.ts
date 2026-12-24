import { join, resolve } from "node:path";
import { defineConfig } from "@playwright/test";

/** Записи для «камеры» и разбора файла готовит scripts/fixtures.py. */
export const FIXTURES = process.env.AI_COACH_FIXTURES ?? resolve(import.meta.dirname, "tests/fixtures");

export default defineConfig({
  testDir: "e2e",
  outputDir: "reports/e2e",
  timeout: 150_000,
  fullyParallel: true,
  workers: 3,
  reporter: [["list"], ["json", { outputFile: "reports/e2e.json" }]],
  webServer: { command: "npx vite preview --port 4173 --strictPort", port: 4173, reuseExistingServer: true },
  use: { baseURL: "http://localhost:4173/", viewport: { width: 390, height: 844 }, locale: "ru-RU" },
  projects: [
    {
      name: "chromium",
      use: {
        browserName: "chromium",
        launchOptions: {
          ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
          args: [
            "--use-fake-device-for-media-stream",
            "--use-fake-ui-for-media-stream",
            `--use-file-for-fake-video-capture=${join(FIXTURES, "camera.mjpeg")}`,
          ],
        },
      },
    },
    // Движки Safari и Firefox.
    { name: "webkit", use: { browserName: "webkit" } },
    { name: "firefox", use: { browserName: "firefox", launchOptions: { firefoxUserPrefs: { "webgl.force-enabled": true } } } },
  ],
});
