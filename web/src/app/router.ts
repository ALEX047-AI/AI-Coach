/** Адрес после # — страница и её параметр. Работает без настройки сервера и в приложении Android. */
import { signalStore } from "./store-signal";

export interface Route {
  page: string;
  id: string;
}

function parse(): Route {
  const [page = "", id = ""] = location.hash.replace(/^#\/?/, "").split("/");
  try {
    return { page: page || "home", id: decodeURIComponent(id) };
  } catch {
    return { page: "home", id: "" };
  }
}

export const route = signalStore<Route>(parse());
addEventListener("hashchange", () => {
  route.set(parse());
  scrollTo(0, 0);
});

export const href = (page: string, id = ""): string => `#/${page}${id ? `/${encodeURIComponent(id)}` : ""}`;
export function go(page: string, id = ""): void {
  const target = href(page, id);
  if (location.hash === target) route.set(parse());
  else location.hash = target;
}
