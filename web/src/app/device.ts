/** Возможности устройства: голос, экран, вибрация, файлы, установка приложения. */
import { isRu } from "./i18n";
import { settings } from "./settings";
import { signalStore } from "./store-signal";

/** Мост приложений Android (Host.java) и iPhone (Host.swift). В браузере его нет. */
interface Host {
  canSpeak(): boolean;
  speak(text: string, language: string): void;
  /** Картинка передаётся в base64, остальное текстом. */
  saveFile(name: string, data: string, type: string): void;
  keepAwake(on: boolean): void;
}
const host = (globalThis as { AiCoachHost?: Host }).AiCoachHost;

export const canSpeak = (): boolean => (host ? host.canSpeak() : "speechSynthesis" in window);

export function say(text: string): void {
  if (!settings.value.voice || !canSpeak()) return;
  if (host) return host.speak(text, isRu() ? "ru-RU" : "en-US");
  speechSynthesis.cancel(); // опоздавшая фраза хуже пропущенной
  const u = new SpeechSynthesisUtterance(text);
  u.lang = isRu() ? "ru-RU" : "en-US";
  u.rate = 1.1;
  speechSynthesis.speak(u);
}

/** Safari разрешает говорить, только если первая фраза началась от нажатия. */
export function unlockVoice(): void {
  if (!host && settings.value.voice && canSpeak()) speechSynthesis.speak(new SpeechSynthesisUtterance(""));
}

/** Просит браузер не удалять историю при нехватке места. Отказ ничего не ломает. */
export const keepData = (): void => void navigator.storage?.persist?.().catch(() => false);

/** Safari на iPhone не предлагает установку сам, поэтому приложение показывает подсказку. */
export const needsInstallHint = (): boolean =>
  !host && /iPhone|iPad|iPod/.test(navigator.userAgent) && !matchMedia("(display-mode: standalone)").matches;

export const buzz = (ms: number): void => void navigator.vibrate?.(ms);

/** Экран не гаснет во время подхода. */
export async function keepAwake(): Promise<() => void> {
  if (host) {
    host.keepAwake(true);
    return () => host.keepAwake(false);
  }
  let lock: WakeLockSentinel | null = null;
  const take = async (): Promise<void> => {
    try {
      if (document.visibilityState === "visible") lock = await navigator.wakeLock.request("screen");
    } catch {
      lock = null; // энергосбережение или старый браузер
    }
  };
  const again = (): void => void take();
  document.addEventListener("visibilitychange", again);
  await take();
  return () => {
    document.removeEventListener("visibilitychange", again);
    void lock?.release();
  };
}

/** В приложении для телефона место выбирает пользователь, в браузере телефона открывается «Поделиться», на компьютере файл скачивается. */
export async function giveFile(name: string, data: string | Blob, type: string): Promise<void> {
  if (host) return host.saveFile(name, typeof data === "string" ? data : await base64(data), type);
  const file = new File([data], name, { type });
  const mobile = matchMedia("(pointer: coarse)").matches;
  if (mobile && navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return;
    } catch (e) {
      if ((e as DOMException).name === "AbortError") return;
    }
  }
  const url = URL.createObjectURL(file);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function base64(data: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]!);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(data);
  });
}

interface InstallEvent extends Event {
  prompt(): Promise<void>;
}
export const installer = signalStore<InstallEvent | null>(null);
export const updateReady = signalStore<ServiceWorker | null>(null);

export function watchDevice(): void {
  addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    installer.set(e as InstallEvent);
  });
  addEventListener("appinstalled", () => installer.set(null));
  if (host || !location.protocol.startsWith("http") || !import.meta.env.PROD || !("serviceWorker" in navigator)) return;
  let reload = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (reload) location.reload();
    reload = true;
  });
  reload = Boolean(navigator.serviceWorker.controller);
  void navigator.serviceWorker.register("sw.js").then((r) => {
    const check = (w: ServiceWorker | null): void => {
      w?.addEventListener("statechange", () => {
        if (w.state === "installed" && navigator.serviceWorker.controller) updateReady.set(w);
      });
    };
    if (r.waiting && navigator.serviceWorker.controller) updateReady.set(r.waiting);
    r.addEventListener("updatefound", () => check(r.installing));
  });
}
