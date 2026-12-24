/** Окно AI-Coach для Windows и Linux: показывает собранную веб-часть с диска и ничего не отправляет в сеть. */
import { app, BrowserWindow, Menu, net, protocol, session, shell } from "electron";
import { readFileSync, writeFileSync } from "node:fs";
import { join, normalize, sep } from "node:path";
import { pathToFileURL } from "node:url";

const ROOT = join(import.meta.dirname, "app");
const ORIGIN = "app://coach";
const ALLOWED = new Set(["media", "screen-wake-lock", "fullscreen", "persistent-storage"]);

protocol.registerSchemesAsPrivileged([{ scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, stream: true, codeCache: true } }]);
// Без видеокарты с рабочим драйвером графику считает процессор. Небезопасен этот режим для чужих страниц, а здесь открывается только своя.
app.commandLine.appendSwitch("enable-unsafe-swiftshader");
if (process.env.AI_COACH_DATA) app.setPath("userData", process.env.AI_COACH_DATA);

const stateFile = () => join(app.getPath("userData"), "window.json");

function readState() {
  try {
    const s = JSON.parse(readFileSync(stateFile(), "utf-8"));
    if (s.width >= 400 && s.height >= 400) return { width: s.width, height: s.height, maximized: s.maximized === true };
  } catch {
    // первый запуск или повреждённый файл: берём обычный размер
  }
  return { width: 1360, height: 860, maximized: false };
}

function createWindow() {
  const { width, height, maximized } = readState();
  const win = new BrowserWindow({
    width,
    height,
    minWidth: 400,
    minHeight: 560,
    show: false,
    backgroundColor: "#08090D",
    icon: join(import.meta.dirname, "icon.png"),
    webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: false, backgroundThrottling: false },
  });
  if (maximized) win.maximize();
  win.once("ready-to-show", () => win.show());
  win.on("close", () => {
    const { width, height } = win.getNormalBounds();
    try {
      writeFileSync(stateFile(), JSON.stringify({ width, height, maximized: win.isMaximized() }));
    } catch {
      // размер окна не запомнится, данные тренировок это не затрагивает
    }
  });
  const page = win.webContents;
  page.setWindowOpenHandler(({ url }) => {
    if (url.startsWith("https://")) void shell.openExternal(url);
    return { action: "deny" };
  });
  page.on("will-navigate", (event) => {
    if (!event.url.startsWith(`${ORIGIN}/`)) event.preventDefault();
  });
  page.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F11") win.setFullScreen(!win.isFullScreen());
    else if (input.control && (input.key === "=" || input.key === "+")) page.setZoomLevel(Math.min(4, page.getZoomLevel() + 0.5));
    else if (input.control && input.key === "-") page.setZoomLevel(Math.max(-3, page.getZoomLevel() - 0.5));
    else if (input.control && input.key === "0") page.setZoomLevel(0);
    else return;
    event.preventDefault();
  });
  void win.loadURL(`${ORIGIN}/index.html`);
  return win;
}

function ready() {
  Menu.setApplicationMenu(null);
  protocol.handle("app", (request) => {
    const { host, pathname } = new URL(request.url);
    const file = normalize(join(ROOT, decodeURIComponent(pathname)));
    if (host !== "coach" || !file.startsWith(ROOT + sep)) return new Response("", { status: 404 });
    return net.fetch(pathToFileURL(file).href).catch(() => new Response("", { status: 404 }));
  });
  const own = session.defaultSession;
  own.setPermissionRequestHandler((_page, permission, reply) => reply(ALLOWED.has(permission)));
  own.setPermissionCheckHandler((_page, permission) => ALLOWED.has(permission));
  // Программа работает без интернета: любые сетевые запросы страницы отклоняются.
  own.webRequest.onBeforeRequest({ urls: ["http://*/*", "https://*/*", "ws://*/*", "wss://*/*"] }, (_details, reply) => reply({ cancel: true }));
  createWindow();
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win?.isMinimized()) win.restore();
    win?.focus();
  });
  app.on("window-all-closed", () => app.quit());
  // await на верхнем уровне нельзя: Electron сообщает о готовности только после выполнения этого файла.
  void app.whenReady().then(ready);
}
