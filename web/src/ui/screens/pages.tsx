/** Главная, упражнения, разбор видео и справка. */
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { catalog, EXERCISES, eventTitle, type Exercise, getExercise, type Plan } from "../../core/catalog";
import { MeasurementEngine, unitOf } from "../../core/measure";
import type { SessionRecord } from "../../core/session";
import { streakWeeks } from "../../app/awards";
import { plans as loadPlans, saveMotion, saveSession, sessions } from "../../app/db";
import { installer, needsInstallHint } from "../../app/device";
import { clock, percent, t, value } from "../../app/i18n";
import type { Motion } from "../../app/motion";
import { MUSCLES, usedIn, WORK } from "../../app/muscles";
import { weekDays } from "../../app/progress";
import { href } from "../../app/router";
import { settings, update } from "../../app/settings";
import { useStore } from "../../app/store-signal";
import { analyzeVideo, VideoError } from "../../app/video";
import type { Studio, StudioOptions } from "../../three/studio";
import { BodyView, calm, ToolButton } from "../body-view";
import { Button, Card, Empty, Icon, Notice, Page, Select, Slider } from "../kit";
import { Attention, completed, Metrics } from "../result";
import { workColors } from "../twin";
import { SessionList } from "./history";
import { dayTitle } from "./plans";

export function HomeScreen() {
  const [rows, setRows] = useState<SessionRecord[] | null>(null);
  const [week, setWeek] = useState<Plan[]>([]);
  const install = useStore(installer);
  const s = useStore(settings);
  useEffect(() => {
    void sessions().then(setRows, () => setRows([]));
    void loadPlans().then((all) => setWeek(all.filter((p) => p.origin === "week")), () => undefined);
  }, []);
  const real = (rows ?? []).filter((r) => r.origin !== "synthetic");
  const recent = real.filter((r) => Date.now() - Date.parse(r.started_at) < 7 * 86400_000);
  const ex = getExercise(real[0]?.exercise_id ?? "squat");
  const streak = streakWeeks(real);
  const days = weekDays(rows ?? []);
  const today = week.length ? week[days.filter(Boolean).length % week.length]! : null;
  return (
    <Page title={t("Главная")} actions={<a class="icon-btn phone" href={href("settings")} aria-label={t("Настройки")}><Icon name="settings" /></a>}>
      {!s.welcomed && (
        <Notice kind="info" action={<Button onClick={() => update({ welcomed: true })}>{t("Понятно")}</Button>}>
          {t("Приложение считает повторения по камере прямо на этом устройстве. Видео не записывается и никуда не отправляется.")}
        </Notice>
      )}
      <div class="bento">
        <section class="hero">
          <BodyView label={`${t("Трёхмерный показ упражнения")}: ${t(ex.name)}`} state={{ exercise: ex.id, colors: workColors(ex.id), spin: !calm(), playing: !calm() }} options={{ zoom: false, shift: (w) => (w > 560 ? [w * 0.22, 20] : [0, 40]) }} />
          <div class="text"><h2>{real.length ? t(ex.name) : t("Тренер, который видит движение")}</h2><p>{real.length ? t("Продолжите с того же упражнения или выберите другое.") : t("Камера считает повторения, замечает отклонения и показывает вас в 3D.")}</p></div>
          <div class="text"><div class="row"><Button kind="primary" icon="play" href={href("train", ex.id)}>{t("Начать тренировку")}</Button><Button icon="cube" href={href("exercise", ex.id)}>{t("Разобрать в 3D")}</Button></div></div>
        </section>
        <a class="photo" href={href("arena")}><img src="./courses/ready-obstacles.webp" alt="" /><div><h2>{t("Полигон")}</h2><p>{t("Постройте полосу препятствий и пройдите её.")}</p></div></a>
        {rows && s.weekGoal > 0 ? <Week days={days} goal={s.weekGoal} streak={streak} /> : <Card title={t("Разбор видео")}><p class="muted">{t("Файл читается прямо на устройстве и никуда не отправляется.")}</p><div class="row push"><Button icon="film" href={href("video")}>{t("Выбрать видео")}</Button></div></Card>}
        {today ? (
          <Card title={`${t("По плану")}: ${dayTitle(today)}`}>
            <ul class="plain">{today.exercises.map((e, i) => <li key={i}>{t(getExercise(e.exercise_id).name)}<b>{e.sets} × {e.hold_seconds !== null ? `${e.hold_seconds} ${t("с")}` : e.reps}</b></li>)}</ul>
            <div class="row push"><Button kind="primary" icon="play" href={href("train", `plan-${today.id}`)}>{t("Запустить")}</Button><Button href={href("plans")}>{t("Весь план")}</Button></div>
          </Card>
        ) : (
          <Card title={t("Личный план")}><p class="muted">{t("Ответьте на четыре вопроса, и приложение составит тренировки на неделю.")}</p><div class="row push"><Button icon="plan" href={href("plans")}>{t("Составить план")}</Button></div></Card>
        )}
        {rows && !real.length ? (
          <Card title={t("Здесь появятся ваши тренировки")}>
            <p class="muted">{t("Пока их нет. Посмотрите упражнения в 3D или разберите готовое видео.")}</p>
            <div class="row push"><Button icon="body" href={href("exercises")}>{t("Упражнения")}</Button><Button icon="film" href={href("video")}>{t("Видео")}</Button></div>
          </Card>
        ) : (
          <Card title={t("За последние семь дней")}>
            <ul class="plain">
              <li>{t("Подходы")}<b>{recent.length}</b></li><li>{t("Время")}<b>{clock(recent.reduce((n, r) => n + r.duration_s, 0))}</b></li>
              <li>{t("Повторения")}<b>{recent.reduce((n, r) => n + (getExercise(r.exercise_id).kind === "hold" ? 0 : completed(r)), 0)}</b></li>
            </ul>
            <div class="row push"><Button icon="chart" href={href("history")}>{t("Прогресс")}</Button></div>
          </Card>
        )}
        {real.length > 0 ? <div class="stack"><SessionList rows={real.slice(0, 3)} /></div> : <Card title={t("Как это работает")}><ol class="steps">{["Поставьте телефон или ноутбук в 2–3 метрах.", "Выберите упражнение или полигон.", "Двигайтесь: счёт пойдёт сам, вслух и на экране."].map((p) => <li key={p}>{t(p)}</li>)}</ol></Card>}
      </div>
      {install && <Notice kind="info" action={<Button icon="download" onClick={() => void install.prompt()}>{t("Установить")}</Button>}>{t("Установите AI-Coach на это устройство: он откроется без браузера и будет работать без сети.")}</Notice>}
      {!install && needsInstallHint() && <Notice kind="info">{t("Чтобы открывать AI-Coach как приложение и не терять историю, нажмите «Поделиться», затем «На экран Домой».")}</Notice>}
    </Page>
  );
}

const DAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];

function Week({ days, goal, streak }: { days: boolean[]; goal: number; streak: number }) {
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
      {streak > 1 && <p class="row nowrap"><Icon name="flame" />{t("Недель подряд")}: <b>{streak}</b></p>}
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
          <a key={e.id} class="card tile" href={href("exercise", e.id)}><img src={`./moves/${e.id}.webp`} alt="" loading="lazy" width={420} height={320} /><h2>{t(e.name)}</h2><p class="small muted">{t(e.category)} · {t("ракурс")}: {t(catalog.labels.view![e.views[0]!]!)}</p></a>
        ))}
      </div>
    </Page>
  );
}

export function ExerciseScreen({ id }: { id: string }) {
  const ex = EXERCISES.get(id);
  if (!ex) return <Page title={t("Упражнение")} back={href("exercises")}><Empty icon="search" title={t("Ничего не найдено")} text={t("Такого упражнения нет.")} /></Page>;
  return (
    <Page title={t(ex.name)} subtitle={t(ex.description)} back={href("exercises")} actions={<div class="row"><Button kind="primary" icon="play" href={href("train", ex.id)}>{t("Тренироваться")}</Button><Button icon="film" href={href("video", ex.id)}>{t("Разобрать видео")}</Button></div>}>
      <Lab ex={ex} />
      <div class="split">
        <Card title={t("Подготовка")}><p class="muted">{t("Рекомендуемый ракурс")}: {t(catalog.labels.view![ex.views[0]!]!)}</p><ol class="steps">{ex.preparation.map((p) => <li key={p}>{t(p)}</li>)}</ol></Card>
        <Card title={t("Что проверяется")}>
          <ul class="plain">{ex.rules.map((r) => {
            const p = ex.params[r.param ?? r.max_param ?? r.min_param ?? ""];
            return <li key={r.code}>{t(eventTitle(r.code))}{p && <b>{value(p.default, p.unit)}</b>}</li>;
          })}</ul>
          <p class="small muted">{t("Числа — пороги приложения по умолчанию. Это инженерные параметры, а не нормативы.")}</p>
        </Card>
      </div>
      <Card title={t("Чего приложение не определяет")}><ul class="steps muted">{ex.limitations.map((p) => <li key={p}>{t(p)}</li>)}</ul></Card>
    </Page>
  );
}

const SPEEDS = [0.25, 0.5, 1];

/** Стенд упражнения: фигуру можно крутить, разбирать на мышцы и проходить движение по кадрам. */
function Lab({ ex }: { ex: Exercise }) {
  const [playing, setPlaying] = useState(!calm());
  const [speed, setSpeed] = useState(1);
  const [apart, setApart] = useState(0);
  const [part, setPart] = useState(0);
  const [muscle, setMuscle] = useState<string | null>(null);
  const [angle, setAngle] = useState<number | null>(null);
  const studio = useRef<Studio | null>(null);
  const tag = useRef<HTMLSpanElement>(null);
  const chosen = useRef<string | null>(null);
  chosen.current = muscle;
  const [main, help] = WORK[ex.id]!;
  const unit = unitOf(ex.primary);
  const measure = ex.primary.replace(/_(mean|min|max)$/, "");
  const threshold = ex.params.count;
  const options = useMemo((): StudioOptions => {
    let shown = 0;
    let tools: { project: typeof import("../../three/project").project; moves: typeof import("../../three/moves").MOVES } | null = null;
    void Promise.all([import("../../three/project"), import("../../three/moves")]).then(([a, b]) => (tools = { project: a.project, moves: b.MOVES }));
    const engine = new MeasurementEngine();
    return {
      shift: () => [0, -64],
      onPick: (region) => setMuscle(region && MUSCLES[region] ? region : null),
      onFrame: (joints, _, s) => {
        // Подпись держится у мышцы, пока фигура движется.
        const at = chosen.current && s.spot(chosen.current);
        if (tag.current) tag.current.style.cssText = at ? `transform: translate(${at.x * s.canvas.clientWidth}px, ${at.y * s.canvas.clientHeight}px)` : "visibility: hidden";
        const now = performance.now();
        if (!tools || now - shown < 90) return;
        shown = now;
        const period = tools.moves[ex.id]!.period;
        setPart((s.time % period) / period);
        setAngle(engine.measure(tools.project(joints, tools.moves[ex.id]!.view, now / 1000)).values.get(ex.primary)?.value ?? null);
      },
    };
  }, []);
  const seek = (v: number): void => {
    setPlaying(false);
    setPart(v);
    void import("../../three/moves").then(({ MOVES }) => studio.current && (studio.current.time = v * MOVES[ex.id]!.period));
  };
  const row = (m: string, note: string) => (
    <li key={m}><button type="button" aria-pressed={m === muscle} onClick={() => setMuscle(m === muscle ? null : m)}><i class="dot" style={{ "--c": MUSCLES[m]!.color }} /><span class="grow">{t(MUSCLES[m]!.title)}<small>{note}</small></span></button></li>
  );
  return (
    <div class="lab">
      <BodyView free tools label={`${t("Трёхмерный показ упражнения")}: ${t(ex.name)}`} state={{ exercise: ex.id, playing, speed, apart, selected: muscle, colors: workColors(ex.id) }} options={options} onReady={(s) => (studio.current = s)}>
        <span ref={tag} class="tag" style={{ visibility: "hidden" }}>{muscle && t(MUSCLES[muscle]!.title)}</span>
        <div class="scene-bar">
          <div class="glass row grow">
            <ToolButton icon={playing ? "pause" : "play"} label={playing ? t("Пауза") : t("Показать движение")} onClick={() => setPlaying(!playing)} />
            <Slider label={t("Движение")} value={part} min={0} max={1} step={0.01} text={percent(part)} onChange={seek} />
            <Button label={`${t("Скорость")}: ${speed}×`} onClick={() => setSpeed(SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]!)}>{speed}×</Button>
          </div>
          <div class="glass row grow">
            <Button icon="layers" pressed={apart > 0} onClick={() => setApart(apart > 0 ? 0 : 1)}>{apart > 0 ? t("Собрать") : t("Разобрать")}</Button>
            <Slider label={t("Разборка")} value={apart} min={0} max={1} step={0.01} text={percent(apart)} onChange={setApart} />
          </div>
        </div>
      </BodyView>
      <div class="stack">
        <Card>
          <div class="gauge"><span class="muted">{t(catalog.labels.measure![measure] ?? measure)}</span><strong>{value(angle, unit)}</strong>{threshold && <small>{t(threshold.label)}: {value(threshold.default, threshold.unit)}</small>}</div>
        </Card>
        <Card title={t("Какие мышцы работают")}>
          <ul class="list">{main.map((m) => row(m, t("основная")))}{help.map((m) => row(m, t("помогает")))}</ul>
          {muscle && <div class="stack"><p>{t(MUSCLES[muscle]!.role)}</p>{usedIn(muscle).some((e) => e !== ex.id) && <div class="pick">{usedIn(muscle).filter((e) => e !== ex.id).map((e) => <a key={e} class="btn" href={href("exercise", e)}>{t(getExercise(e).name)}</a>)}</div>}</div>}
          <p class="small muted">{t("Нажмите на мышцу здесь или на фигуре. Это общая анатомия движения: силу мышц камера не измеряет.")}</p>
        </Card>
      </div>
    </div>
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
  const motion = useRef<Motion | null>(null);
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
      setRecord(result.record);
      motion.current = result.motion;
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
      if (motion.current) await saveMotion(motion.current).catch((e: unknown) => console.warn(e));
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
        <p>AI-Coach {catalog.version}, {t("веб-версия")}. {t("Команда: Сухарев Александр Алексеевич, Платонов Артём Ильич")}</p>
        <p class="small muted">MediaPipe Tasks Vision, Pose Landmarker: Apache-2.0 · Preact: MIT · Inter: SIL OFL 1.1</p>
      </Card>
    </Page>
  );
}
