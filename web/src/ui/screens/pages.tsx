/** Главная, упражнения, разбор видео и справка. */
import { useEffect, useRef, useState } from "preact/hooks";
import { catalog, EXERCISES, eventTitle, getExercise } from "../../core/catalog";
import type { SessionRecord } from "../../core/session";
import { saveSession, sessions } from "../../app/db";
import { installer, needsInstallHint } from "../../app/device";
import { clock, percent, t } from "../../app/i18n";
import { weekDays } from "../../app/progress";
import { href } from "../../app/router";
import { settings, update } from "../../app/settings";
import { useStore } from "../../app/store-signal";
import { analyzeVideo, VideoError } from "../../app/video";
import { Button, Card, Empty, Figure, Icon, Metric, Notice, Page, Select } from "../kit";
import { Attention, completed, Metrics, usable } from "../result";
import { SessionList } from "./history";

export function HomeScreen() {
  const [rows, setRows] = useState<SessionRecord[] | null>(null);
  const install = useStore(installer);
  const s = useStore(settings);
  useEffect(() => void sessions().then(setRows, () => setRows([])), []);
  const real = (rows ?? []).filter((r) => r.origin !== "synthetic");
  const week = real.filter((r) => Date.now() - Date.parse(r.started_at) < 7 * 86400_000);
  const ex = getExercise(real[0]?.exercise_id ?? "squat");
  const frames = week.reduce((n, r) => n + r.frames_total, 0);
  return (
    <Page title={t("Главная")} actions={<a class="icon-btn phone" href={href("settings")} aria-label={t("Настройки")}><Icon name="settings" /></a>}>
      {!s.welcomed && (
        <Notice kind="info" action={<Button onClick={() => update({ welcomed: true })}>{t("Понятно")}</Button>}>
          {t("Приложение считает повторения по камере прямо на этом устройстве. Видео не записывается и никуда не отправляется.")}
        </Notice>
      )}
      <Card accent>
        <div class="hero">
          <div class="stack grow">
            <h2>{real.length ? `${t("Продолжить")}: ${t(ex.name)}` : t("Начните с приседаний")}</h2>
            <p>{t(ex.preparation[0]!)}</p>
            <div class="row"><Button kind="primary" icon="play" href={href("train", ex.id)}>{t("Начать тренировку")}</Button><Button icon="film" href={href("video", ex.id)}>{t("Разобрать видео")}</Button></div>
          </div>
          <Figure exercise={ex} animated />
        </div>
      </Card>
      {install && <Notice kind="info" action={<Button icon="download" onClick={() => void install.prompt()}>{t("Установить")}</Button>}>{t("Установите AI-Coach на это устройство: он откроется без браузера и будет работать без сети.")}</Notice>}
      {!install && needsInstallHint() && <Notice kind="info">{t("Чтобы открывать AI-Coach как приложение и не терять историю, нажмите «Поделиться», затем «На экран Домой».")}</Notice>}
      {rows && s.weekGoal > 0 && <Week days={weekDays(rows)} goal={s.weekGoal} />}
      {rows && !real.length && (
        <Card title={t("Здесь появятся ваши тренировки")}>
          <p class="muted">{t("Пока их нет. Посмотрите упражнения или готовые программы.")}</p>
          <div class="row"><Button icon="body" href={href("exercises")}>{t("Упражнения")}</Button><Button icon="plan" href={href("plans")}>{t("Программы")}</Button></div>
        </Card>
      )}
      {real.length > 0 && (
        <>
          <h2>{t("За последние семь дней")}</h2>
          <div class="metrics">
            <Metric label={t("Подходы")} value={String(week.length)} />
            <Metric label={t("Время")} value={clock(week.reduce((n, r) => n + r.duration_s, 0))} />
            <Metric label={t("Повторения")} value={String(week.reduce((n, r) => n + (getExercise(r.exercise_id).kind === "hold" ? 0 : completed(r)), 0))} />
            <Metric label={t("Пригодные кадры")} value={frames ? percent(week.reduce((n, r) => n + usable(r) * r.frames_total, 0) / frames) : "—"} />
          </div>
          <h2>{t("Последние подходы")}</h2>
          <SessionList rows={real.slice(0, 4)} />
        </>
      )}
    </Page>
  );
}

const DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

function Week({ days, goal }: { days: boolean[]; goal: number }) {
  const done = days.filter(Boolean).length;
  const today = (new Date().getDay() + 6) % 7;
  return (
    <Card title={t("Эта неделя")}>
      <ul class="week">
        {DAYS.map((d, i) => (
          <li key={d} class={`${days[i] ? "on" : ""} ${i === today ? "today" : ""}`}><i role="img" aria-label={days[i] ? t("была тренировка") : t("без тренировки")}>{days[i] && <Icon name="check" size={18} />}</i>{t(d)}</li>
        ))}
      </ul>
      <p class="muted">{done >= goal ? t("Цель недели выполнена") : t("Тренировочные дни")}: {done} / {goal}</p>
    </Card>
  );
}

export function ExercisesScreen() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const all = [...EXERCISES.values()];
  const text = query.trim().toLowerCase();
  const found = all.filter((e) => (!category || e.category === category) && (!text || `${t(e.name)} ${t(e.description)}`.toLowerCase().includes(text)));
  return (
    <Page title={t("Упражнения")}>
      <input type="search" placeholder={t("Найти упражнение")} aria-label={t("Найти упражнение")} value={query} onInput={(e) => setQuery(e.currentTarget.value)} />
      <div class="chips" role="group" aria-label={t("Категория")}>
        {["", ...new Set(all.map((e) => e.category))].map((c) => (
          <button type="button" key={c} class={c === category ? "on" : ""} aria-pressed={c === category} onClick={() => setCategory(c)}>{c ? t(c) : t("Все")}</button>
        ))}
      </div>
      {!found.length && <Empty icon="search" title={t("Ничего не найдено")} text={t("Измените запрос или выберите другую категорию.")} />}
      <div class="grid">
        {found.map((e) => (
          <a key={e.id} class="card tile" href={href("exercise", e.id)}><Figure exercise={e} /><h2>{t(e.name)}</h2><p class="small muted">{t(e.category)} · {t("ракурс")}: {t(catalog.labels.view![e.views[0]!]!)}</p></a>
        ))}
      </div>
    </Page>
  );
}

export function ExerciseScreen({ id }: { id: string }) {
  const ex = EXERCISES.get(id);
  if (!ex) return <Page title={t("Упражнение")} back={href("exercises")}><Empty icon="search" title={t("Ничего не найдено")} text={t("Такого упражнения нет.")} /></Page>;
  return (
    <Page title={t(ex.name)} subtitle={t(ex.description)} back={href("exercises")}>
      <div class="row"><Button kind="primary" icon="play" href={href("train", ex.id)}>{t("Тренироваться")}</Button><Button icon="film" href={href("video", ex.id)}>{t("Разобрать видео")}</Button></div>
      <div class="split">
        <Card><Figure exercise={ex} animated /></Card>
        <div class="stack">
          <Card title={t("Подготовка")}><p class="muted">{t("Рекомендуемый ракурс")}: {t(catalog.labels.view![ex.views[0]!]!)}</p><ol class="steps">{ex.preparation.map((p) => <li key={p}>{t(p)}</li>)}</ol></Card>
          <Card title={t("Что проверяется")}><ul class="steps">{ex.rules.map((r) => <li key={r.code}>{t(eventTitle(r.code))}</li>)}</ul></Card>
        </div>
      </div>
      <Card title={t("Чего приложение не определяет")}><ul class="steps muted">{ex.limitations.map((p) => <li key={p}>{t(p)}</li>)}</ul></Card>
    </Page>
  );
}

const VIDEO_PROBLEMS: Record<string, string> = {
  format: "Браузер не смог прочитать это видео. Попробуйте файл MP4 с обычной камеры телефона.",
  model: "Распознавание не запустилось. При первом запуске нужна сеть, чтобы загрузить модель.",
  graphics: "Браузер отключил графику WebGL, без неё распознавание не работает. Включите аппаратное ускорение или откройте AI-Coach в другом браузере.",
  empty: "Видео короче секунды, разбирать нечего.",
};

export function VideoScreen({ id }: { id: string }) {
  const [exercise, setExercise] = useState(EXERCISES.has(id) ? id : "squat");
  const [part, setPart] = useState<number | null>(null);
  const [count, setCount] = useState(0);
  const [record, setRecord] = useState<SessionRecord | null>(null);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  const work = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => () => work.current?.abort(), []);

  const analyze = async (file: File | undefined): Promise<void> => {
    if (!file) return;
    const control = (work.current = new AbortController());
    setRecord(null); setSaved(false); setProblem(""); setPart(0); setCount(0);
    try {
      const result = await analyzeVideo(file, exercise, settings.value.model, canvas.current!, control.signal, (p) => {
        setPart(p.part);
        setCount(p.frame.completed);
      });
      setRecord(result);
    } catch (e) {
      if (!control.signal.aborted) {
        console.error(e);
        setProblem(e instanceof VideoError ? e.reason : "format");
      }
    }
    setPart(null);
    if (input.current) input.current.value = "";
  };
  const save = async (): Promise<void> => {
    try {
      await saveSession(record!);
      setSaved(true);
    } catch {
      setProblem("save");
    }
  };
  const busy = part !== null;
  return (
    <Page title={t("Разбор видео")} subtitle={t("Файл читается прямо на устройстве и никуда не отправляется.")} phoneBack={href("home")}>
      <Card>
        <Select label={t("Упражнение на видео")} value={exercise} options={[...EXERCISES.values()].map((e) => [e.id, t(e.name)])} onChange={(v) => { setExercise(v); setRecord(null); }} />
        <input ref={input} id="video-file" type="file" accept="video/*" hidden onChange={(e) => void analyze(e.currentTarget.files?.[0])} />
        <Button kind={record ? "" : "primary"} icon="film" wide disabled={busy} onClick={() => input.current?.click()}>{record ? t("Выбрать другое видео") : t("Выбрать видео")}</Button>
      </Card>
      {problem && <Notice kind="error">{t(VIDEO_PROBLEMS[problem] ?? "Браузер не дал сохранить результат. Освободите место или выйдите из приватного режима.")}</Notice>}
      <div class="viewer" hidden={!busy && !record}>
        {busy && (
          <div class="viewer-bar"><span>{t("Повторения")}: {count}</span><progress max={1} value={part} aria-label={t("Ход разбора")} /><span>{percent(part)}</span><Button icon="close" onClick={() => work.current?.abort()}>{t("Отменить")}</Button></div>
        )}
        <canvas ref={canvas} />
      </div>
      {record && (
        <>
          <Metrics s={record} /><Attention s={record} />
          <div class="row">
            {saved ? <Button icon="chart" kind="primary" href={href("session", record.id)}>{t("Открыть отчёт")}</Button> : <Button icon="check" kind="primary" onClick={() => void save()}>{t("Сохранить в историю")}</Button>}
          </div>
        </>
      )}
    </Page>
  );
}

const STEPS = [
  "Поставьте телефон или ноутбук так, чтобы вас было видно целиком, на расстоянии 2–3 метра.",
  "Выберите упражнение и включите камеру. Подход начнётся сам после короткого отсчёта.",
  "Выполняйте движение полностью. Счёт виден издалека и произносится вслух.",
  "Чтобы закончить, выйдите из кадра или нажмите «Завершить». Итог сохранится на устройстве.",
];
const LIMITS = [
  "Приложение не ставит диагнозов и не оценивает риск травмы. При боли прекратите занятие и обратитесь к врачу.",
  "Одна камера видит плоское изображение. Движения к камере и от неё измеряются хуже.",
  "Пороги упражнений являются инженерными параметрами, а не нормативами.",
  "При плохом освещении, свободной одежде и перекрытии суставов подсчёт может ошибаться.",
];

export function HelpScreen() {
  return (
    <Page title={t("Справка")} back={href("settings")}>
      <Card title={t("Как начать")}><ol class="steps">{STEPS.map((s) => <li key={s}>{t(s)}</li>)}</ol></Card>
      <Card title={t("Что важно помнить")}><ul class="steps">{LIMITS.map((s) => <li key={s}>{t(s)}</li>)}</ul></Card>
      <Card title={t("О программе")}>
        <p>AI-Coach {catalog.version}, {t("веб-версия")}. {t("Команда: Александр Сухарев, Артём Платонов")}</p>
        <p class="small muted">MediaPipe Tasks Vision, Pose Landmarker: Apache-2.0 · Preact: MIT · Inter: SIL OFL 1.1</p>
      </Card>
    </Page>
  );
}
