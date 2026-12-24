import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { catalog, EXERCISES, getExercise } from "../../core/catalog";
import { amplitude } from "../../core/fsm";
import { unitOf } from "../../core/measure";
import type { SessionRecord } from "../../core/session";
import { type Award, awards, calendar, load } from "../../app/awards";
import { type CourseRun, deleteSession, getMotion, getSession, runs as loadRuns, saveSession, sessions } from "../../app/db";
import { giveFile } from "../../app/device";
import { clock, dateTime, percent, plural, shortDate, t, value } from "../../app/i18n";
import { unpack, type World } from "../../app/motion";
import { MUSCLES } from "../../app/muscles";
import { go, href } from "../../app/router";
import type { StudioOptions } from "../../three/studio";
import { BodyView, calm, ToolButton } from "../body-view";
import { workColors } from "../twin";
import { DayBars, SeriesLine } from "../charts";
import { Button, Card, Confirm, Empty, Icon, Metric, Notice, Page, Slider } from "../kit";
import { Attention, completed, counts, headline, isHold, LOW_USABLE, Metrics, ShareButton, usable } from "../result";

export function SessionList({ rows }: { rows: SessionRecord[] }) {
  return (
    <Card>
      {rows.map((r) => {
        const n = counts(r).reduce((sum, [, c]) => sum + c, 0);
        const notes = [
          dateTime(r.started_at), r.origin === "camera" ? "" : t(catalog.labels.origin![r.origin]!),
          n ? plural(n, "замечание", "замечания", "замечаний") : "", usable(r) < LOW_USABLE ? `${t("видно")} ${percent(usable(r))}` : "",
        ].filter(Boolean);
        return (
          <a key={r.id} class="line" href={href("session", r.id)}>
            <span class="grow">{t(getExercise(r.exercise_id).name)}<small>{notes.join(" · ")}</small></span><strong>{headline(r)}</strong><Icon name="forward" />
          </a>
        );
      })}
    </Card>
  );
}

/** Сила подсветки мышц: один оттенок от тёмного к яркому. */
const heat = (part: number): string => `#${[[74, 200], [66, 255], [110, 77]].map(([a, b]) => Math.round(a! + (b! - a!) * part).toString(16).padStart(2, "0")).join("")}`;

function LoadMap({ rows }: { rows: SessionRecord[] }) {
  const parts = useMemo(() => load(rows), [rows]);
  const list = Object.entries(parts).sort((a, b) => b[1] - a[1]);
  const [muscle, setMuscle] = useState<string | null>(null);
  return (
    <Card title={t("Карта нагрузки за семь дней")}>
      <div class="split">
        <div class="map"><BodyView free tools label={t("Карта нагрузки на трёхмерной фигуре")} state={{ exercise: null, spin: !calm(), playing: !calm(), selected: muscle, colors: Object.fromEntries(list.map(([m, v]) => [m, { color: heat(v), glow: 0.15 + 0.35 * v }])) }} options={{ dressed: false, skin: "#7d839c", onPick: (m) => setMuscle(m && parts[m] ? m : null) }} /></div>
        <div class="stack">
          <ul class="list">{list.slice(0, 8).map(([m, v]) => <li key={m}><button type="button" aria-pressed={m === muscle} onClick={() => setMuscle(m === muscle ? null : m)}><i class="dot" style={{ "--c": heat(v) }} /><span class="grow">{t(MUSCLES[m]!.title)}</span><span class="muted">{percent(v)}</span></button></li>)}</ul>
          <p class="small muted">{t("Условная карта: сколько повторений досталось мышце, а не измерение силы. Самая загруженная принята за 100%.")}</p>
        </div>
      </div>
    </Card>
  );
}

function Calendar({ rows }: { rows: SessionRecord[] }) {
  const cells = useMemo(() => calendar(rows), [rows]);
  const trained = cells.filter((c) => c.sets).length;
  return (
    <Card title={t("Двенадцать недель")}>
      <div class="heat" role="img" aria-label={`${t("Тренировочные дни")}: ${trained}`}>{cells.map((c) => <i key={c.date.toISOString()} class={c.sets === null ? "off" : `l${Math.min(3, c.sets)}`} title={`${shortDate(c.date)}: ${c.sets ?? 0}`} />)}</div>
      <p class="muted small">{t("Тренировочные дни")}: {trained}. {t("Столбец — неделя, чем ярче клетка, тем больше подходов.")}</p>
    </Card>
  );
}

function Awards({ list }: { list: Award[] }) {
  const got = list.filter((a) => a.have >= a.need).length;
  return (
    <Card title={`${t("Достижения")}: ${got}/${list.length}`}>
      <div class="grid wide">{list.map((a) => (
        <div key={a.id} class={`award ${a.have >= a.need ? "got" : ""}`}><i><Icon name={a.icon} /></i><div class="grow"><h3>{t(a.title)}</h3><small>{t(a.text)}</small>{a.have < a.need && <progress max={a.need} value={a.have} aria-label={t(a.title)} />}</div></div>
      ))}</div>
    </Card>
  );
}

export function HistoryScreen() {
  const [all, setAll] = useState<SessionRecord[] | null>(null);
  const [runs, setRuns] = useState<CourseRun[]>([]);
  const [days, setDays] = useState(14);
  const [exercise, setExercise] = useState("");
  const [failed, setFailed] = useState(false);
  const [shown, setShown] = useState(8);
  useEffect(() => {
    void sessions().then(setAll, () => setFailed(true));
    void loadRuns().then(setRuns, () => undefined);
  }, []);
  const since = Date.now() - days * 86400_000;
  const match = (all ?? []).filter((r) => (!exercise || r.exercise_id === exercise));
  const rows = match.filter((r) => Date.parse(r.started_at) >= since);
  const real = rows.filter((r) => r.origin !== "synthetic");
  const reps = real.filter((r) => !isHold(r)).reduce((n, r) => n + completed(r), 0);
  const ever = (all ?? []).filter((r) => r.origin !== "synthetic");
  const week = ever.some((r) => Date.now() - Date.parse(r.started_at) < 7 * 86400_000);
  const passed = runs.length > 0 && (
    <Card title={t("Прохождения полигонов")}>{runs.slice(0, 6).map((r) => (
      <a key={r.id} class="line" href={href("run", r.course_id)}><span class="grow">{t(r.title)}<small>{dateTime(r.started_at)}{r.demo ? ` · ${t("Демонстрация")}` : ""}</small></span><span class="muted">{r.stations}/{r.planned}</span><strong>{clock(r.seconds)}</strong><Icon name="forward" /></a>
    ))}</Card>
  );
  return (
    <Page title={t("Прогресс")}>
      {failed && <Notice kind="error">{t("Браузер не открыл хранилище. В приватном режиме история недоступна.")}</Notice>}
      {all && !all.length && <Empty icon="history" title={t("История пуста")} text={t("Здесь появятся сохранённые подходы и разборы видео.")}><Button kind="primary" icon="play" href={href("train")}>{t("Начать тренировку")}</Button></Empty>}
      {week && <LoadMap rows={ever} />}
      {ever.length > 0 && <div class="split"><Calendar rows={ever} />{passed}</div>}
      {all && all.length > 0 && (
        <>
          <div class="row">
            <h2 class="grow">{t("Подходы")}</h2>
            <select aria-label={t("Период")} value={days} onChange={(e) => setDays(Number(e.currentTarget.value))}>
              {[7, 14, 30, 90].map((d) => <option key={d} value={d}>{plural(d, "день", "дня", "дней")}</option>)}
            </select>
            <select aria-label={t("Упражнение")} value={exercise} onChange={(e) => setExercise(e.currentTarget.value)}>
              <option value="">{t("Все упражнения")}</option>
              {[...EXERCISES.values()].map((e) => <option key={e.id} value={e.id}>{t(e.name)}</option>)}
            </select>
          </div>
          {real.length > 0 && (
            <>
              <div class="metrics">
                <Metric label={t("Подходы")} value={String(real.length)} />
                <Metric label={t("Повторения")} value={String(reps)} />
                <Metric label={t("Время")} value={clock(real.reduce((n, r) => n + r.duration_s, 0))} />
              </div>
              {reps > 0 && <Card><DayBars rows={real} days={days} /></Card>}
            </>
          )}
          {rows.length ? <SessionList rows={rows.slice(0, shown)} /> : <Empty icon="search" title={t("За выбранный период данных нет")} text={t("Измените период или упражнение.")} />}
          {rows.length > shown && <div class="row center"><Button icon="down" onClick={() => setShown(shown + 40)}>{t("Показать ещё")}</Button></div>}
        </>
      )}
      {!ever.length && passed}
      {all && <Awards list={awards(all, runs)} />}
    </Page>
  );
}

function csv(s: SessionRecord): string {
  const head = ["index", "status", "side", "started_at", "ended_at", "peak_value", "rest_value", "unit", "outbound_s", "peak_s", "inbound_s"] as const;
  return `\ufeff${[head.join(";"), ...s.reps.map((r) => head.map((k) => r[k] ?? "").join(";"))].join("\r\n")}\r\n`;
}

/** Подход в 3D: запись точек, а не видео. */
function Replay({ s }: { s: SessionRecord }) {
  const [frames, setFrames] = useState<World[] | null>(null);
  const [fps, setFps] = useState(12);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const clockAt = useRef({ time: 0, playing: false, frames: null as World[] | null, fps: 12 });
  Object.assign(clockAt.current, { playing, frames, fps });
  useEffect(() => void getMotion(s.id).then((m) => {
    if (!m) return;
    setFps(m.fps);
    setFrames(unpack(m));
  }, () => undefined), [s.id]);
  const options = useMemo((): StudioOptions => {
    let make: typeof import("../../three/mirror").toJoints | null = null;
    let [shown, last] = [0, 0];
    void import("../../three/mirror").then((m) => (make = m.toJoints));
    return {
      shift: () => [0, -30],
      onFrame: (_, __, studio) => {
        const c = clockAt.current;
        const now = performance.now();
        if (c.playing) c.time = (c.time + Math.min(0.2, (now - last) / 1000)) % s.duration_s;
        last = now;
        if (!make || !c.frames?.length) return;
        // Между двумя записанными кадрами поза достраивается.
        const at = Math.min(c.frames.length - 1.001, c.time * c.fps);
        const [a, b, k] = [c.frames[Math.max(0, Math.floor(at))]!, c.frames[Math.min(c.frames.length - 1, Math.floor(at) + 1)]!, at - Math.floor(at)];
        studio.pose = make(Array.from(a, (v, i) => v + (b[i]! - v) * k));
        if (now - shown > 120) {
          shown = now;
          setTime(c.time);
        }
      },
    };
  }, []);
  if (!frames?.length) return null;
  const seek = (v: number): void => {
    clockAt.current.time = v;
    setTime(v);
  };
  return (
    <Card title={t("Подход в 3D")}>
      <div class="replay"><BodyView free tools label={t("Трёхмерная запись подхода")} state={{ exercise: s.exercise_id, colors: workColors(s.exercise_id), playing: false }} options={options}>
        <div class="scene-bar"><div class="glass row grow">
          <ToolButton icon={playing ? "pause" : "play"} label={playing ? t("Пауза") : t("Показать движение")} onClick={() => setPlaying(!playing)} />
          <Slider label={t("Время")} value={Math.min(time, s.duration_s)} min={0} max={s.duration_s} step={0.05} text={clock(time)} onChange={seek} />
        </div></div>
      </BodyView></div>
      {s.reps.length > 0 && <div class="pick" role="group" aria-label={t("Повторения")}>{s.reps.slice(0, 60).map((r) => <button type="button" key={r.index} aria-pressed={time >= r.started_at && time < r.ended_at} onClick={() => seek(r.started_at)}>{r.index}</button>)}</div>}
      <p class="small muted">{t("Фигура построена по точкам тела, видео не сохранялось. Глубина с одной камеры — оценка.")}</p>
    </Card>
  );
}

export function SessionScreen({ id }: { id: string }) {
  const [s, setS] = useState<SessionRecord | null | undefined>(undefined);
  const [asking, setAsking] = useState(false);
  const [notes, setNotes] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    getSession(id).then((r) => { setS(r ?? null); setNotes(r?.notes ?? ""); }, () => setS(null));
  }, [id]);
  if (s === undefined) return <Page title={t("Отчёт")} back={href("history")}><p class="muted">{t("Загрузка…")}</p></Page>;
  if (s === null) return <Page title={t("Отчёт")} back={href("history")}><Empty icon="history" title={t("Подход не найден")} text={t("Возможно, он удалён или сохранён на другом устройстве.")} /></Page>;
  const ex = getExercise(s.exercise_id);
  const name = `ai-coach-${s.exercise_id}-${s.started_at.slice(0, 10)}`;
  const measure = ex.primary.replace(/_(mean|min|max)$/, "");
  return (
    <Page title={t(ex.name)} subtitle={`${dateTime(s.started_at)} · ${t(catalog.labels.origin![s.origin]!)}`} back={href("history")}>
      {s.origin === "synthetic" && <Notice kind="info">{t("Это демонстрация. В общую статистику синтетические данные не входят.")}</Notice>}
      <Metrics s={s} />
      <Replay s={s} />
      <Attention s={s} limit={10} />
      <Card><SeriesLine record={s} title={t(catalog.labels.measure![measure] ?? measure)} unit={unitOf(ex.primary)} /></Card>
      {s.reps.length > 0 && (
        <Card title={ex.kind === "hold" ? t("Интервалы") : t("Повторения")}>
          <div class="scroll" tabIndex={0} role="region" aria-label={t("Повторения")}>
            <table>
              <thead><tr><th>№</th><th>{t("Состояние")}</th><th>{t("Сторона")}</th><th>{t("Амплитуда")}</th><th>{t("Время")}</th></tr></thead>
              <tbody>{s.reps.map((r) => (
                <tr key={r.index}><td>{r.index}</td><td>{t(catalog.labels.rep![r.status]!)}</td><td>{t(catalog.labels.side![r.side]!)}</td><td>{value(amplitude(r), r.unit)}</td><td>{value(r.ended_at - r.started_at, "s")}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Card>
      )}
      <Card title={t("Заметка")}>
        <textarea aria-label={t("Заметка")} maxLength={2000} rows={2} value={notes} onInput={(e) => { setNotes(e.currentTarget.value); setSaved(false); }} />
        <div class="row"><Button disabled={saved || notes === s.notes} onClick={() => void saveSession({ ...s, notes }).then(() => { setS({ ...s, notes }); setSaved(true); })}>{saved ? t("Сохранено") : t("Сохранить")}</Button></div>
      </Card>
      <div class="row">
        <Button icon="play" kind="primary" href={href("train", ex.id)}>{t("Повторить подход")}</Button>
        <ShareButton s={s} />
        <Button icon="download" onClick={() => void giveFile(`${name}.csv`, csv(s), "text/csv")}>CSV</Button>
        <Button icon="download" onClick={() => void giveFile(`${name}.json`, JSON.stringify(s, null, 1), "application/json")}>JSON</Button>
        <Button icon="trash" kind="danger" onClick={() => setAsking(true)}>{t("Удалить")}</Button>
      </div>
      <p class="small muted">{s.detector} {s.model_id} · {t("конфигурация")} {s.config_hash} · {t("кадров")}: {s.frames_total}</p>
      {asking && <Confirm title={t("Удалить подход?")} text={t("Восстановить его будет нельзя.")} action={t("Удалить")} onNo={() => setAsking(false)} onYes={() => void deleteSession(s.id).then(() => go("history"))} />}
    </Page>
  );
}
