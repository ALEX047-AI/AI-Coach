/**
 * Проверка установленного приложения для Android на телефоне или в эмуляторе.
 *   adb install app-debug.apk && node scripts/android.mjs ПАПКА_ДЛЯ_СНИМКОВ [РОЛИК.webm]
 * Playwright подключается к WebView отладочной сборки, снимки делает сама система.
 */
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { _android as android, expect } from "@playwright/test";

const APP = "com.aicoach.app";
const [out = "shots", movie] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const adb = (...args) => execFileSync("adb", args, { maxBuffer: 1 << 26 });
const [device] = await android.devices();
if (!device) throw new Error("устройство не найдено");
device.setDefaultTimeout(120_000);
console.log(`Android ${String(adb("shell", "getprop", "ro.build.version.release")).trim()}, ${device.model()}`);

// Рабочий стол медленного эмулятора «не отвечает», и окно системы закрывает экран. Своё зависание проверяется в конце по журналу.
adb("shell", "settings", "put", "global", "hide_error_dialogs", "1");
adb("shell", "am", "broadcast", "-a", "android.intent.action.CLOSE_SYSTEM_DIALOGS");
adb("logcat", "-c");
adb("shell", "pm", "clear", APP);
adb("shell", "pm", "grant", APP, "android.permission.CAMERA");
adb("shell", "am", "start", "-W", "-n", `${APP}/.MainActivity`);
const page = await (await device.webView({ pkg: APP })).page();
page.setDefaultTimeout(60_000);
const problems = [];
page.on("pageerror", (e) => problems.push(e.message));
page.on("console", (m) => m.type() === "error" && console.log("консоль:", m.text().slice(0, 300)));
const shot = async (name) => {
  await page.waitForTimeout(700);
  writeFileSync(join(out, `${name}.png`), adb("exec-out", "screencap", "-p"));
  console.log("снимок:", name);
};
const open = async (name, title) => {
  await page.evaluate((h) => void (location.hash = h), `#/${name}`);
  await expect(page.locator("h1")).toHaveText(title, { timeout: 30_000 });
};
const press = (name) => page.getByRole("button", { name }).click();

console.log(await page.evaluate(() => navigator.userAgent));
await open("home", "Главная");
await shot("01-home");
await open("train/squat", "Тренировка");
await shot("02-train");
await press("Посмотреть демонстрацию");
await page.waitForFunction(() => Number(document.querySelector(".counter strong")?.textContent) >= 3, null, { timeout: 90_000 });
await shot("03-demo");
await press("Завершить");
await expect(page.locator("h1")).toHaveText("Подход завершён");
await shot("04-result");
await open("history", "Прогресс");
await expect(page.getByText(/синтетические данные/)).toBeVisible();
await shot("05-history");

// Трёхмерная часть: фигура разбирается, полигон открывается в редакторе.
await open("exercise/squat", "Приседания");
await expect(page.locator(".gauge strong")).toContainText("°", { timeout: 60_000 });
await press("Разобрать");
await page.waitForTimeout(2500);
await shot("05-body");
await open("course/ready-obstacles", "Полоса препятствий");
await expect(page.getByRole("button", { name: "Пройти" })).toBeEnabled();
await page.waitForTimeout(8000); // процессор эмулятора рисует первый кадр полигона несколько секунд
await shot("05-arena");

// Камера: система отдала кадры, модель внутри приложения их обработала и назвала состояние наблюдения.
await open("train/squat", "Тренировка");
await press("Включить камеру и начать");
await expect(page.locator(".chip")).toBeVisible({ timeout: 120_000 });
console.log("камера:", await page.locator(".chip").innerText());
await shot("06-camera");
await press("Выйти");

if (movie) {
  await open("video/squat", "Разбор видео");
  const data = readFileSync(movie).toString("base64");
  await page.evaluate((text) => {
    const files = new DataTransfer();
    files.items.add(new File([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))], "squat.webm", { type: "video/webm" }));
    const input = document.getElementById("video-file");
    input.files = files.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }, data);
  await expect(page.getByRole("button", { name: "Сохранить в историю" })).toBeVisible({ timeout: 600_000 });
  await shot("07-video");
  await expect(page.locator(".metric", { hasText: "Повторения" })).toContainText("2");
  console.log("видео: 2 повторения, как в программе для компьютера");
}
// Кнопка «Назад» телефона возвращает на прошлый экран, а не закрывает приложение.
await open("exercises", "Упражнения");
await open("exercise/squat", "Приседания");
adb("shell", "input", "keyevent", "KEYCODE_BACK");
await expect(page.locator("h1")).toHaveText("Упражнения", { timeout: 30_000 });
expect(String(adb("logcat", "-d", "-b", "all")).split("\n").filter((x) => x.includes(`ANR in ${APP}`) || (x.includes("am_anr") && x.includes(APP)))).toEqual([]);
expect(problems).toEqual([]);
console.log("Все проверки прошли");
await device.close();
