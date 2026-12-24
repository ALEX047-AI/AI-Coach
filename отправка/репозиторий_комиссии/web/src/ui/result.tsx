/** Показатели подхода: один вид для итога тренировки, разбора видео и отчёта. */
import { catalog, eventTitle, getExercise } from "../core/catalog";
import { amplitude, duration } from "../core/fsm";
import type { SessionRecord } from "../core/session";
import { giveFile } from "../app/device";
import { clock, percent, t, value } from "../app/i18n";
import { drawCard } from "../app/share-card";
import { Button, Card, Metric, Notice } from "./kit";

export const LOW_USABLE = 0.7;
export const completed = (s: SessionRecord): number => s.reps.filter((r) => r.status === "complete").length;
export const incomplete = (s: SessionRecord): number => s.reps.filter((r) => r.status === "incomplete").length;
export const isHold = (s: SessionRecord): boolean => getExercise(s.exercise_id).kind === "hold";
export const holdSeconds = (s: SessionRecord): number => s.reps.reduce((sum, r) => sum + duration(r), 0);
export const usable = (s: SessionRecord): number => (s.frames_total ? s.frames_usable / s.frames_total : 0);

export function headline(s: SessionRecord): string {
  return isHold(s) ? clock(holdSeconds(s)) : `${completed(s)} ${t("повт.")}`;
}

export function counts(s: SessionRecord): [string, number][] {
  const by = new Map<string, number>();
  for (const e of s.events) if (e.category === "deviation") by.set(e.code, (by.get(e.code) ?? 0) + 1);
  return [...by].sort((a, b) => b[1] - a[1]);
}

const mean = (v: number[]): number | null => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

export function Metrics({ s }: { s: SessionRecord }) {
  const done = s.reps.filter((r) => r.status === "complete");
  const tempo = mean(done.map(duration));
  return (
    <div class="metrics">
      {isHold(s) ? <Metric label={t("Удержание")} value={clock(holdSeconds(s))} />
        : <Metric label={t("Повторения")} value={String(done.length)} note={incomplete(s) ? `${t("не завершено")}: ${incomplete(s)}` : undefined} />}
      <Metric label={t("Длительность")} value={clock(s.duration_s)} />
      {!isHold(s) && <Metric label={t("Средняя амплитуда")} value={value(mean(done.map(amplitude).filter((v) => v !== null)), done[0]?.unit ?? null)} />}
      {!isHold(s) && <Metric label={t("Среднее повторение")} value={value(tempo, "s")} />}
      <Metric label={t("Отклонения")} value={String(counts(s).reduce((n, [, c]) => n + c, 0))} />
      <Metric label={t("Пригодные кадры")} value={percent(usable(s))} />
    </div>
  );
}

export function Attention({ s, limit = 3 }: { s: SessionRecord; limit?: number }) {
  const list = counts(s).slice(0, limit);
  return (
    <>
      {usable(s) < LOW_USABLE && (
        <Notice kind="warning">
          {t("Вас было хорошо видно только в части кадров")}: {percent(usable(s))}.
          <small>{t("Счёт мог пропустить движения. Проверьте свет, расстояние и ракурс камеры.")}</small>
        </Notice>
      )}
      <Card title={t("На что обратить внимание")}>
        {list.map(([code, n]) => (
          <div key={code} class="remark"><h3>{t(eventTitle(code))}: {n}</h3><p class="muted">{t(catalog.templates[code]?.text ?? "")}</p></div>
        ))}
        {!list.length && <p class="muted">{s.reps.length ? t("По проверяемым признакам отклонений не замечено.") : t("Повторений не найдено.")}</p>}
      </Card>
    </>
  );
}

/** Картинка с итогом: на телефоне открывается «Поделиться», на компьютере файл скачивается. */
export function ShareButton({ s }: { s: SessionRecord }) {
  const share = async (): Promise<void> => {
    const canvas = await drawCard(s);
    // toBlob в Chromium ждёт простоя и на загруженном устройстве молчит секундами, а «Поделиться» требует свежего нажатия.
    const bytes = Uint8Array.from(atob(canvas.toDataURL("image/png").split(",")[1]!), (c) => c.charCodeAt(0));
    const picture = new Blob([bytes], { type: "image/png" });
    await giveFile(`ai-coach-${s.exercise_id}-${s.started_at.slice(0, 10)}.png`, picture, "image/png");
  };
  return <Button icon="download" onClick={() => void share()}>{t("Картинка с итогом")}</Button>;
}
