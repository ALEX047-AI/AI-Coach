import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type BrowserContext, type Page } from "@playwright/test";
import { FIXTURES } from "../playwright.config";

/** Каждая проверка заодно следит за двумя обещаниями: ошибок на странице нет, чужих адресов приложение не вызывает. */
const test = base.extend<{ watched: void }>({
  watched: [
    async ({ page, baseURL }, use) => {
      const problems: string[] = [];
      page.on("pageerror", (e) => problems.push(e.message));
      page.on("request", (r) => {
        if (!r.url().startsWith(baseURL!) && !/^(blob|data):/.test(r.url())) problems.push(`чужой адрес: ${r.url()}`);
      });
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

/**
 * MediaPipe по названию отказывается от программной графики llvmpipe, а другой в Firefox на сервере проверок нет.
 * Под другим названием она считает правильно, поэтому здесь проверяется всё остальное, что делает Firefox.
 */
async function nameGraphics(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const original = WebGL2RenderingContext.prototype.getParameter;
    WebGL2RenderingContext.prototype.getParameter = function (name) {
      const value = original.call(this, name) as unknown;
      return typeof value === "string" ? value.replace("llvmpipe", "software") : value;
    };
  });
}

/** Разрешает камеру. У Chromium и WebKit есть подставная, в Firefox её заменяет ролик, перерисованный на холст. */
async function giveCamera(page: Page, context: BrowserContext, browserName: string): Promise<void> {
  if (browserName === "firefox") await nameGraphics(page);
  if (browserName !== "firefox") return context.grantPermissions(["camera"]);
  const movie = readFileSync(join(FIXTURES, "squat.webm")).toString("base64");
  await page.addInitScript((data) => {
    MediaDevices.prototype.getUserMedia = async () => {
      const video = document.createElement("video");
      Object.assign(video, { muted: true, loop: true, playsInline: true, src: URL.createObjectURL(new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type: "video/webm" })) });
      video.style.cssText = "position:fixed;top:0;width:1px;height:1px;opacity:0.01";
      document.body.append(video);
      await video.play();
      const canvas = Object.assign(document.createElement("canvas"), { width: video.videoWidth, height: video.videoHeight });
      const context = canvas.getContext("2d")!;
      const paint = (): void => (context.drawImage(video, 0, 0), void requestAnimationFrame(paint));
      paint();
      return canvas.captureStream(30);
    };
  }, movie);
}

const button = (page: Page, name: string | RegExp) => page.getByRole("button", { name });
const count = async (page: Page): Promise<number> => Number(await page.locator(".counter strong").innerText());

async function demoSet(page: Page, reps: number): Promise<void> {
  await page.goto("#/train/squat");
  await button(page, "Посмотреть демонстрацию").click();
  await expect.poll(() => count(page).catch(() => 0), { timeout: 30_000 }).toBeGreaterThanOrEqual(reps);
  await button(page, "Завершить").click();
  await expect(page.getByRole("heading", { name: "Подход завершён" })).toBeVisible();
}

test("демонстрация: счёт, итог, отчёт, история без учёта в статистике", async ({ page }) => {
  await demoSet(page, 2);
  await button(page, "Открыть отчёт").click();
  await expect(page.locator(".chart .line")).toBeVisible();
  expect(await page.locator("tbody tr", { hasText: "завершено" }).count()).toBeGreaterThanOrEqual(2);
  await page.getByLabel("Заметка").fill("Проверка <b>заметки</b>");
  await button(page, "Сохранить").click();
  await page.reload();
  await expect(page.getByLabel("Заметка")).toHaveValue("Проверка <b>заметки</b>");
  await page.goto("#/history");
  await expect(page.getByRole("link", { name: /Приседания.*синтетические данные/ })).toBeVisible();
  await expect(page.locator(".metrics")).toHaveCount(0);
  await page.goto("#/home");
  await expect(page.getByText("Здесь появятся ваши тренировки")).toBeVisible();
});

test("камера: распознавание, счёт и сохранение", async ({ page, context, browserName }) => {
  test.skip(!existsSync(join(FIXTURES, "camera.mjpeg")), "нет записи для камеры");
  test.skip(browserName === "webkit", "подставная камера WebKit показывает таблицу, а не человека");
  await giveCamera(page, context, browserName);
  await page.goto("#/train/squat");
  await button(page, "Включить камеру и начать").click();
  await expect.poll(() => count(page).catch(() => 0), { timeout: 90_000 }).toBeGreaterThanOrEqual(2);
  await button(page, "Завершить").click();
  await page.goto("#/history");
  await expect(page.locator(".metrics")).toBeVisible();
  await expect(page.locator(".chart .bar")).toHaveCount(1);
  await page.goto("#/home");
  await expect(page.locator(".week .on")).toHaveCount(1);
  await expect(page.getByText("Тренировочные дни: 1 / 3")).toBeVisible();
});

test("отказ в доступе к камере объяснён и не мешает демонстрации", async ({ page }) => {
  await page.addInitScript(() => {
    MediaDevices.prototype.getUserMedia = () => Promise.reject(new DOMException("denied", "NotAllowedError"));
  });
  await page.goto("#/train");
  await button(page, "Включить камеру и начать").click();
  await expect(page.getByRole("heading", { name: "Нет доступа к камере" })).toBeVisible();
  await button(page, "Назад").click();
  await expect(button(page, "Посмотреть демонстрацию")).toBeVisible();
});

test("нет камеры и занятая камера различаются", async ({ page }) => {
  await page.addInitScript(() => {
    MediaDevices.prototype.getUserMedia = () => Promise.reject(new DOMException("start failed", "NotReadableError"));
    MediaDevices.prototype.enumerateDevices = async () => (sessionStorage.getItem("camera") ? [{ kind: "videoinput" } as MediaDeviceInfo] : []);
  });
  await page.goto("#/train");
  await button(page, "Включить камеру и начать").click();
  await expect(page.getByRole("heading", { name: "Камера не найдена" })).toBeVisible();
  await page.evaluate(() => sessionStorage.setItem("camera", "1"));
  await button(page, "Попробовать снова").click();
  await expect(page.getByRole("heading", { name: "Камера не отвечает" })).toBeVisible();
});

test("без WebGL: причина названа, демонстрация доступна", async ({ page, context, browserName }) => {
  await giveCamera(page, context, browserName);
  await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...rest: unknown[]) {
      return kind.startsWith("webgl") ? null : original.call(this, kind as never, ...(rest as []));
    } as never;
  });
  await page.goto("#/train");
  await button(page, "Включить камеру и начать").click();
  await expect(page.getByText("отключил графику WebGL")).toBeVisible();
});

test("уход со страницы выключает камеру", async ({ page, context, browserName }) => {
  await giveCamera(page, context, browserName);
  await page.addInitScript(() => {
    const original = MediaDevices.prototype.getUserMedia;
    MediaDevices.prototype.getUserMedia = async (c) => ((window as never as { cam: MediaStream }).cam = await original.call(navigator.mediaDevices, c));
  });
  const live = () => page.evaluate(() => (window as never as { cam?: MediaStream }).cam?.getTracks().map((t) => t.readyState));
  await page.goto("#/train");
  await button(page, "Включить камеру и начать").click();
  await expect.poll(live).toEqual(["live"]);
  await page.goto("#/home");
  await expect.poll(live).toEqual(["ended"]);
});

test("разбор видеофайла совпадает с программой для компьютера", async ({ page, browserName }) => {
  test.skip(browserName === "webkit", "в Linux у WebKit другой видеодекодер, Safari проверяется в симуляторе iPhone");
  const file = join(FIXTURES, "squat.webm");
  test.skip(!existsSync(file), "нет видеозаписи");
  if (browserName === "firefox") await nameGraphics(page);
  await page.goto("#/video");
  await page.locator("#video-file").setInputFiles(file);
  await button(page, "Сохранить в историю").click({ timeout: 130_000 });
  // Python на исходном MP4 даёт два завершённых повторения и третье, оборванное концом записи.
  await expect(page.locator(".metric", { hasText: "Повторения" })).toContainText("2");
  await page.getByRole("link", { name: "Открыть отчёт" }).click();
  await expect(page.locator("tbody tr")).toHaveCount(3);
  await expect(page.getByRole("heading", { name: "Подход в 3D" })).toBeVisible();
  await button(page, "Показать движение").click();
  await expect.poll(async () => Number(await page.getByRole("slider", { name: "Время" }).inputValue())).toBeGreaterThan(0.2);
});

test("не видео: понятное сообщение", async ({ page }) => {
  await page.goto("#/video");
  await page.locator("#video-file").setInputFiles({ name: "a.mp4", mimeType: "video/mp4", buffer: Buffer.from("это не видео") });
  await expect(page.getByRole("alert")).toContainText("не смог прочитать");
  await expect(button(page, "Выбрать видео")).toBeEnabled();
});

test("своя программа: создание, выполнение с отдыхом, удаление", async ({ page }) => {
  await page.goto("#/plan/new");
  await button(page, "Сохранить").click();
  await expect(page.getByRole("alert")).toContainText("название");
  await page.getByLabel("Название программы").fill("Утро");
  await page.getByLabel("Подходы").fill("2");
  await page.getByLabel("Повторения").fill("1");
  await page.getByLabel("Отдых, с").fill("60");
  await button(page, "Сохранить").click();
  const mine = page.locator(".card", { hasText: "Утро" });
  await expect(mine).toContainText("2 × 1");
  await mine.getByRole("link", { name: "Запустить" }).click();
  await button(page, "Посмотреть демонстрацию").click();
  await button(page, "Пропустить отдых").click({ timeout: 30_000 });
  await expect(page.getByText("подход 2/2")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Программа выполнена" })).toBeVisible({ timeout: 30_000 });
  await page.goto("#/plans");
  await button(page, "Удалить программу").click();
  await page.getByRole("dialog").getByRole("button", { name: "Удалить" }).click();
  await expect(page.getByText("Утро")).toHaveCount(0);
});

test("резервная копия: сохранение, удаление всего, восстановление, повреждённый файл", async ({ page }) => {
  await demoSet(page, 1);
  await page.goto("#/settings");
  const [download] = await Promise.all([page.waitForEvent("download"), button(page, "Сохранить копию").click()]);
  const text = readFileSync(await download.path(), "utf-8");
  const load = (body: string) => page.locator('input[type="file"]').setInputFiles({ name: "b.json", mimeType: "application/json", buffer: Buffer.from(body) });
  await button(page, "Удалить всё").click();
  await page.getByRole("dialog").getByRole("button", { name: "Удалить всё" }).click();
  await expect(page.getByText("Данные удалены.")).toBeVisible();
  await load(text.replace('"squat"', '"evil"'));
  await expect(page.getByRole("alert")).toContainText("Данные не изменены");
  await load(text);
  await expect(page.getByText("Восстановлено: 1 подход, 0 программ")).toBeVisible();
  await page.goto("#/history");
  await expect(page.getByRole("link", { name: /Приседания/ })).toBeVisible();
});

test("без сети: приложение открывается, распознавание работает после первого запуска", async ({ page, context, browserName }) => {
  test.skip(!existsSync(join(FIXTURES, "camera.mjpeg")), "нет записи для камеры");
  await giveCamera(page, context, browserName);
  await page.goto("#/train");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  const start = async (): Promise<void> => {
    await button(page, "Включить камеру и начать").click();
    await expect(page.locator(".chip")).toBeVisible({ timeout: 40_000 });
  };
  await start();
  await context.setOffline(true);
  await page.goto("#/home");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Главная" })).toBeVisible();
  await page.goto("#/train");
  await start();
});

test("приложение для телефона: голос, файл и экран идут через мост, service worker не ставится", async ({ page }) => {
  await page.addInitScript(() => {
    const calls: unknown[][] = [];
    const log = (name: string) => (...args: unknown[]) => void calls.push([name, ...args]);
    Object.assign(window, { calls, AiCoachHost: { canSpeak: () => true, speak: log("speak"), saveFile: log("saveFile"), keepAwake: log("keepAwake") } });
  });
  const calls = (name: string) => page.evaluate((n) => (window as never as { calls: unknown[][] }).calls.filter((c) => c[0] === n), name);
  await demoSet(page, 1);
  expect(await calls("speak")).toContainEqual(["speak", "1", "ru-RU"]);
  expect((await calls("keepAwake")).map((c) => c[1])).toEqual([true, false]);
  await page.goto("#/settings");
  await button(page, "Сохранить копию").click();
  await expect.poll(async () => (await calls("saveFile")).length).toBe(1);
  const [[, name, text, type]] = (await calls("saveFile")) as [string[]];
  expect([/^ai-coach-.*\.json$/.test(name!), JSON.parse(text!).sessions.length, type]).toEqual([true, 1, "application/json"]);
  await page.goto("#/history");
  await page.getByRole("link", { name: /Приседания/ }).click();
  await button(page, "Картинка с итогом").click();
  await expect.poll(async () => (await calls("saveFile")).length).toBe(2);
  const picture = (await calls("saveFile"))[1] as string[];
  expect([/^ai-coach-squat-.*\.png$/.test(picture[1]!), picture[3]]).toEqual([true, "image/png"]);
  expect(Buffer.from(picture[2]!, "base64").subarray(1, 4).toString()).toBe("PNG");
  expect(await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)).toBe(0);
});

test("стенд упражнения: разборка фигуры, выбор мышцы, скорость", async ({ page }) => {
  await page.goto("#/exercise/squat");
  await expect(page.locator(".gauge strong")).toContainText("°");
  await button(page, "Разобрать").and(page.locator("button")).click();
  await expect(button(page, "Собрать")).toBeVisible();
  await expect(page.getByRole("slider", { name: "Разборка" })).toHaveValue("1");
  await button(page, /Квадрицепсы/).click();
  await expect(page.locator(".tag")).toHaveText("Квадрицепсы");
  await expect(page.getByText("Разгибают ногу в колене.")).toBeVisible();
  await button(page, /^Скорость/).click();
  await expect(button(page, "Скорость: 0.25×")).toBeVisible();
  await page.getByRole("slider", { name: "Движение" }).fill("0.5");
  await expect(button(page, "Показать движение")).toBeVisible();
});

test("редактор полигона: снаряд, размер, отмена, проверка, сохранение, файл", async ({ page }) => {
  await page.goto("#/course/new");
  await expect(button(page, "Пройти")).toBeDisabled();
  await page.locator(".palette").getByRole("button", { name: "Стенка" }).click();
  await expect(button(page, "Пройти")).toBeEnabled();
  const height = page.getByRole("slider", { name: "Высота" });
  await height.fill("2.4");
  await expect(height).toHaveAttribute("aria-valuetext", "2,4 м");
  await button(page, "Отменить действие").click();
  await expect(height).toHaveValue("1.5");
  await button(page, "Вернуть действие").click();
  await expect(height).toHaveValue("2.4");
  await page.getByRole("slider", { name: "Место поперёк" }).fill("6");
  await expect(page.getByText("Снаряд выходит за край площадки.")).toBeVisible();
  await expect(button(page, "Пройти")).toBeDisabled();
  await button(page, "Отменить действие").click();
  await button(page, "Дублировать").click();
  await expect(page.getByText("10 станций").or(page.getByText("2 станции"))).toBeVisible();
  await height.focus(); // клавиши работают и тогда, когда фокус остался на ползунке
  await page.keyboard.press("Delete");
  await expect(page.getByText("1 станция")).toBeVisible();
  await page.getByLabel("Название полигона").fill("Двор");
  await button(page, "Сохранить").click();
  await expect(page.getByText("Полигон сохранён на этом устройстве.")).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent("download"), button(page, "Файл").click()]);
  const text = readFileSync(await download.path(), "utf-8");
  await page.goto("#/arena");
  await expect(page.locator(".card", { hasText: "Двор" })).toBeVisible();
  const load = (body: string) => page.locator("#course-file").setInputFiles({ name: "c.json", mimeType: "application/json", buffer: Buffer.from(body) });
  await load(text.replace('"wall"', '"lava"'));
  await expect(page.getByRole("alert")).toContainText("Это не файл полигона");
  await load(text);
  await expect(page.getByLabel("Название полигона")).toHaveValue("Двор");
});

test("перетаскивание снаряда по площадке меняет его место", async ({ page }) => {
  test.skip(!(await page.evaluate(() => Boolean(document.createElement("canvas").getContext("webgl2")))), "в этом браузере нет WebGL");
  await page.goto("#/course/new");
  await page.locator(".palette").getByRole("button", { name: "Тумба" }).click();
  await button(page, "Вид сверху").click();
  await page.waitForTimeout(1500);
  const box = (await page.locator(".yard canvas").boundingBox())!;
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2 - 26];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 30, y + 40, { steps: 4 });
  await page.mouse.move(x + 60, y + 60, { steps: 4 });
  await page.mouse.up();
  const place = async () => [await page.getByRole("slider", { name: "Место поперёк" }).inputValue(), await page.getByRole("slider", { name: "Место вдоль" }).inputValue()].map(Number);
  await expect.poll(async () => (await place()).some((v) => v !== 0)).toBe(true);
  await button(page, "Отменить действие").click();
  await expect.poll(place).toEqual([0, 0]);
});

test("прохождение полигона: бег, станции со счётом, финиш, запись в прогрессе", async ({ page }) => {
  const item = (id: string, kind: string, z: number, changes = {}) => ({ id, kind, x: 0, z, turn: 0, w: 1.6, h: 0.06, d: 1.6, count: 1, color: "#C8FF4D", exercise: null, goal: 0, ...changes });
  const gate = { w: 2.4, h: 2.6, d: 0.3 };
  const course = {
    id: "e2e", title: "Проба", width: 6, length: 12, surface: "wood", light: "hall", fence: false, laps: 1, speed: 6, updated: "2026-12-24T00:00:00.000Z",
    items: [item("a", "start", -5, gate), item("b", "platform", -2, { exercise: "squat", goal: 1 }), item("c", "platform", 2, { exercise: "jumping_jack", goal: 2 }), item("d", "finish", 5, gate)],
  };
  await page.goto("#/arena");
  await page.locator("#course-file").setInputFiles({ name: "c.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({ schema: "ai-coach/course", course })) });
  await expect(page.getByLabel("Название полигона")).toHaveValue("Проба");
  await button(page, "Пройти").click();
  await button(page, "Посмотреть демонстрацию").click();
  await expect(page.getByText("станция 2/2")).toBeVisible({ timeout: 40_000 });
  await expect(page.getByRole("heading", { name: "Полигон пройден" })).toBeVisible({ timeout: 40_000 });
  await expect(page.locator(".metric", { hasText: "Станции" })).toContainText("2/2");
  await page.goto("#/history");
  await expect(page.getByRole("link", { name: /Проба.*Демонстрация/ })).toBeVisible();
  await expect(page.getByText("Достижения: 0/9")).toBeVisible();
});

test("личный план: составляется, виден на главной, запускается", async ({ page }) => {
  await page.goto("#/plans");
  await page.getByRole("slider", { name: "Дней в неделю" }).fill("4");
  await button(page, "Составить план").click();
  await expect(page.getByRole("heading", { name: /^День \d$/ })).toHaveCount(4);
  await page.goto("#/home");
  await expect(page.getByRole("heading", { name: "По плану: День 1" })).toBeVisible();
  await page.getByRole("link", { name: "Запустить" }).click();
  await expect(page.getByRole("heading", { name: "День 1" })).toBeVisible();
});

const PAGES = ["home", "train", "arena", "course/ready-obstacles", "course/new", "run/ready-room", "exercises", "exercise/squat", "plans", "plan/new", "video", "history", "settings", "help"];
for (const [theme, language, width] of [["dark", "ru", 320], ["light", "ru", 390], ["light", "en", 1280], ["dark", "en", 768]] as const) {
  test(`доступность и вёрстка: ${theme}, ${language}, ${width}`, async ({ page }) => {
    await page.addInitScript((s) => localStorage.setItem("ai-coach.settings", s), JSON.stringify({ theme, language }));
    await page.setViewportSize({ width, height: 800 });
    await page.emulateMedia({ reducedMotion: "reduce" }); // контраст измеряется у готового цвета, а не посреди перехода
    for (const name of PAGES) {
      await page.goto(`#/${name}`);
      await expect(page.locator("h1")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), name).toBeLessThanOrEqual(0);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(violations.map((v) => `${name}: ${v.id} ${v.nodes[0]!.target}`)).toEqual([]);
      if (language === "en") expect((await page.locator("body").innerText()).match(/[А-Яа-я]+/g)?.filter((w) => w !== "Русский") ?? [], name).toEqual([]);
    }
  });
}
