import { useEffect } from "preact/hooks";
import { updateReady } from "../app/device";
import { t } from "../app/i18n";
import { href, route } from "../app/router";
import { settings } from "../app/settings";
import { useStore } from "../app/store-signal";
import { Button, Icon, Logo } from "./kit";
import { ArenaScreen, CourseScreen } from "./screens/arena";
import { RunScreen } from "./screens/run";
import { HistoryScreen, SessionScreen } from "./screens/history";
import { ExerciseScreen, ExercisesScreen, HelpScreen, HomeScreen, VideoScreen } from "./screens/pages";
import { PlanScreen, PlansScreen } from "./screens/plans";
import { SettingsScreen } from "./screens/settings";
import { TrainScreen } from "./screens/train";

const NAV: [string, string, string][] = [
  ["home", "Главная", "home"],
  ["train", "Тренировка", "live"],
  ["arena", "Полигон", "arena"],
  ["exercises", "Упражнения", "body"],
  ["plans", "План", "plan"],
  ["history", "Прогресс", "chart"],
  ["video", "Видео", "film"],
  ["settings", "Настройки", "settings"],
];
const PARENT: Record<string, string> = { exercise: "exercises", plan: "plans", session: "history", help: "settings", course: "arena", run: "arena" };

export function App() {
  const { page, id } = useStore(route);
  const s = useStore(settings);
  const fresh = useStore(updateReady);
  useEffect(() => {
    const dark = matchMedia("(prefers-color-scheme: dark)");
    const apply = (): void => {
      const theme = s.theme === "auto" ? (dark.matches ? "dark" : "light") : s.theme;
      document.documentElement.dataset.theme = theme;
      document.documentElement.lang = s.language;
      document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#08090D" : "#F2F3F7");
    };
    apply();
    dark.addEventListener("change", apply);
    return () => dark.removeEventListener("change", apply);
  }, [s.theme, s.language]);
  const current = PARENT[page] ?? page;
  return (
    <div class="app">
      <a class="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>{t("К содержанию")}</a>
      <nav aria-label={t("Разделы")}>
        <a class="brand" href={href("home")}><Logo /><b>AI-Coach</b></a>
        {NAV.map(([key, title, icon]) => (
          <a key={key} class={`tab ${key}`} href={href(key)} aria-current={current === key ? "page" : undefined}><Icon name={icon} /><span>{t(title)}</span></a>
        ))}
      </nav>
      <div class="content">
        {fresh && <div class="notice info banner" role="status"><span class="grow">{t("Готова новая версия приложения.")}</span><Button onClick={() => fresh.postMessage("update")}>{t("Обновить")}</Button></div>}
        <Screen key={`${page}/${id}/${s.language}`} page={page} id={id} />
      </div>
    </div>
  );
}

function Screen({ page, id }: { page: string; id: string }) {
  switch (page) {
    case "train": return <TrainScreen id={id} />;
    case "exercises": return <ExercisesScreen />;
    case "exercise": return <ExerciseScreen id={id} />;
    case "plans": return <PlansScreen />;
    case "plan": return <PlanScreen id={id} />;
    case "video": return <VideoScreen id={id} />;
    case "history": return <HistoryScreen />;
    case "session": return <SessionScreen id={id} />;
    case "arena": return <ArenaScreen />;
    case "course": return <CourseScreen id={id} />;
    case "run": return <RunScreen id={id} />;
    case "settings": return <SettingsScreen />;
    case "help": return <HelpScreen />;
    default: return <HomeScreen />;
  }
}
