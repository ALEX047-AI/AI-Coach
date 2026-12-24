/**
 * Проверяет собранную программу как пользователь: node check.js <исполняемый файл> <папка снимков> [запись для камеры].
 * Для проверки камеры вместо устройства подставляется запись: scripts/fixtures.py в папке web/scripts.
 */
import { createRequire } from "node:module";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

const require = createRequire(join(import.meta.dirname, "../web/package.json"));
const { _electron, expect } = require("@playwright/test");
const [exe, shots, camera] = process.argv.slice(2);
if (!exe || !shots) throw new Error("node check.js <исполняемый файл> <папка снимков> [запись для камеры]");
mkdirSync(shots, { recursive: true });
const data = mkdtempSync(join(tmpdir(), "ai-coach-data-"));
const args = camera ? ["--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${resolve(camera)}`] : [];
if (process.platform === "linux") args.push("--no-sandbox"); // проверка в контейнере идёт от администратора

const start = async () => {
  const program = await _electron.launch({ executablePath: resolve(exe), args, env: { ...process.env, AI_COACH_DATA: data }, timeout: 60_000 });
  const page = await program.firstWindow();
  page.setDefaultTimeout(30_000);
  page.on("pageerror", (e) => errors.push(e.message));
  await page.getByRole("navigation").first().waitFor();
  return { program, page };
};
const errors = [];
const go = (page, hash) => page.evaluate((h) => void (location.hash = h), hash);
const button = (page, name) => page.getByRole("button", { name });
const step = (text) => console.log(`${((performance.now()) / 1000).toFixed(0).padStart(4)} с  ${text}`);

let { program, page } = await start();
step(`окно открыто: «${await page.title()}», ${await page.evaluate(() => navigator.userAgent.match(/Electron\/\S+/)?.[0])}`);
await page.screenshot({ path: join(shots, "home.png") });

await go(page, "#/exercise/squat");
await expect(page.locator(".gauge strong")).toContainText("°");
await button(page, "Разобрать").click();
await page.waitForTimeout(1500);
await page.screenshot({ path: join(shots, "exercise.png") });
step("3D-человек показан и разобран");

await go(page, "#/course/ready-obstacles");
await expect(button(page, "Пройти")).toBeEnabled();
await page.waitForTimeout(1500);
await page.screenshot({ path: join(shots, "arena.png") });
await page.getByLabel("Название полигона").fill("Проверка сборки");
await button(page, "Сохранить").click();
await expect(page.getByText("Полигон сохранён на этом устройстве.")).toBeVisible();
step("полигон открыт и сохранён");

const blocked = await page.evaluate(() => fetch("https://example.com/").then(() => false, () => true));
if (!blocked) throw new Error("программа выпустила запрос в сеть");
step("запрос в сеть отклонён");

if (camera) {
  await go(page, "#/train/squat");
  await button(page, "Включить камеру и начать").click();
  await expect.poll(async () => Number(await page.locator(".counter strong").innerText()), { timeout: 120_000 }).toBeGreaterThanOrEqual(2);
  await page.screenshot({ path: join(shots, "camera.png") });
  await button(page, "Завершить").click();
  await expect(page.locator(".metric").first()).toBeVisible();
  step("подход с камерой посчитан");
}

await program.close();
({ program, page } = await start());
await go(page, "#/arena");
await expect(page.getByText("Проверка сборки")).toBeVisible();
step("после перезапуска данные на месте");
await program.close();
rmSync(data, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
if (errors.length) throw new Error(`ошибки на странице: ${errors.join("; ")}`);
