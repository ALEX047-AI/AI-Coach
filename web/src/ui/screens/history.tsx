import { useEffect, useState } from "preact/hooks";
import { catalog, EXERCISES, getExercise } from "../../core/catalog";
import { amplitude } from "../../core/fsm";
import { unitOf } from "../../core/measure";
import type { SessionRecord } from "../../core/session";
import { deleteSession, getSession, saveSession, sessions } from "../../app/db";
import { giveFile } from "../../app/device";
import { clock, dateTime, percent, plural, t, value } from "../../app/i18n";
import { go, href } from "../../app/router";
import { DayBars, SeriesLine } from "../charts";
import { Button, Card, Confirm, Empty, Icon, Metric, Notice, Page } from "../kit";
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

export function HistoryScreen() {
  const [all, setAll] = useState<SessionRecord[] | null>(null);
  const [days, setDays] = useState(14);
  const [exercise, setExercise] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => void sessions().then(setAll, () => setFailed(true)), []);
  const since = Date.now() - days * 86400_000;
  const match = (all ?? []).filter((r) => (!exercise || r.exercise_id === exercise));
  const rows = match.filter((r) => Date.parse(r.started_at) >= since);
  const real = rows.filter((r) => r.origin !== "synthetic");
  const reps = real.filter((r) => !isHold(r)).reduce((n, r) => n + completed(r), 0);
  return (
    <Page title={t("История")}>
      {failed && <Notice kind="error">{t("Браузер не открыл хранилище. В приватном режиме история недоступна.")}</Notice>}
      {all && !all.length && <Empty icon="history" title={t("История пуста")} text={t("Здесь появятся сохранённые подходы и разборы видео.")}><Button kind="primary" icon="play" href={href("train")}>{t("Начать тренировку")}</Button></Empty>}
      {all && all.length > 0 && (
        <>
          <div class="row">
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
          {rows.length ? <SessionList rows={rows.slice(0, 200)} /> : <Empty icon="search" title={t("За выбранный период данных нет")} text={t("Измените период или упражнение.")} />}
        </>
      )}
    </Page>
  );
}

function csv(s: SessionRecord): string {
  const head = ["index", "status", "side", "started_at", "ended_at", "peak_value", "rest_value", "unit", "outbound_s", "peak_s", "inbound_s"] as const;
  return `\ufeff${[head.join(";"), ...s.reps.map((r) => head.map((k) => r[k] ?? "").join(";"))].join("\r\n")}\r\n`;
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
