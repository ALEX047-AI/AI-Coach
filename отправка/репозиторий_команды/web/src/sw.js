/** Работа без сети. Запросы на чужие адреса не перехватываются: приложение их не делает. */
const SHELL = "shell-__VERSION__";
const VISION = "vision-1.5.0"; // WASM и модели меняются только вместе с версией MediaPipe
const FILES = __SHELL__;

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(FILES)));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== VISION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("message", (e) => {
  if (e.data === "update") self.skipWaiting();
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.includes("/vision/")) {
    e.respondWith(
      caches.open(VISION).then(async (cache) => {
        const hit = await cache.match(e.request, { ignoreVary: true });
        if (hit) return hit;
        const response = await fetch(e.request);
        if (response.ok) await cache.put(e.request, response.clone());
        return response;
      }),
    );
    return;
  }
  // Содержимое от заголовков запроса не зависит, а сервер может прислать Vary: Origin.
  const key = e.request.mode === "navigate" ? "./" : e.request;
  e.respondWith(caches.match(key, { cacheName: SHELL, ignoreVary: true }).then((hit) => hit ?? fetch(e.request)));
});
