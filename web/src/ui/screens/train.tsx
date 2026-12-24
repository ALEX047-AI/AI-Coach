import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { catalog, EXERCISES, getExercise, type Exercise, type Plan } from "../../core/catalog";
import { clock, t } from "../../app/i18n";
import { plans as loadPlans, sessions } from "../../app/db";
import { beaten } from "../../app/progress";
import { go, href } from "../../app/router";
import { settings, update } from "../../app/settings";
import { useStore } from "../../app/store-signal";
import { Trainer } from "../../app/trainer";
import { Button, Card, Empty, Icon, IconButton, Notice, Page, Select, Switch } from "../kit";
import { dayTitle } from "./plans";
import { Twin, workColors } from "../twin";
import { BodyView } from "../body-view";
import { Attention, headline, isHold, Metrics, ShareButton } from "../result";

const single = (id: string): Plan => ({
  id: "free", title: "", description: "", origin: "user",
  exercises: [{ exercise_id: id, sets: 1, reps: 1, hold_seconds: null, rest_seconds: 0 }],
});

export const PROBLEMS: Record<string, [string, string]> = {
  denied: ["Нет доступа к камере", "Разрешите камеру для этого приложения в настройках браузера или телефона и попробуйте снова."],
  missing: ["Камера не найдена", "Подключите камеру или посмотрите демонстрацию."],
  busy: ["Камера не отвечает", "Возможно, её использует другая программа. Закройте её и попробуйте снова."],
  insecure: ["Камера недоступна по этому адресу", "Браузер включает камеру только на адресах https или localhost."],
  model: ["Распознавание не запустилось", "Проверьте соединение: при первом запуске загружается модель. Затем она работает без сети."],
  graphics: ["Распознавание не запустилось", "Браузер отключил графику WebGL, без неё распознавание не работает. Включите аппаратное ускорение или откройте AI-Coach в другом браузере."],
  failed: ["Камера не включилась", "Переподключите камеру или перезапустите браузер."],
};

/** Экран тренировки: настройка, затем камера на весь экран, затем итог. */
export function TrainScreen({ id }: { id: string }) {
  const planId = id.startsWith("plan-") ? id.slice(5) : "";
  const [plan, setPlan] = useState<Plan | null | undefined>(() => catalog.plans.find((p) => p.id === planId));
  const [exercise, setExercise] = useState<Exercise>(() => EXERCISES.get(id) ?? getExercise("squat"));
  const [trainer, setTrainer] = useState<Trainer | null>(null);
  useEffect(() => {
    if (planId && !plan) void loadPlans().then((rows) => setPlan(rows.find((p) => p.id === planId) ?? null));
  }, [planId]);
  // Уход со страницы выключает камеру и сохраняет начатый подход.
  useEffect(() => () => trainer?.release(), [trainer]);

  const begin = (demo: boolean): void => {
    const next = new Trainer(plan ?? single(exercise.id), !plan, demo);
    setTrainer(next);
    void next.start();
  };
  if (trainer) return <Session key={trainer.workoutId} trainer={trainer} plan={plan ?? null} onAgain={() => begin(trainer.demo)} onExit={() => setTrainer(null)} />;
  if (planId && plan === null) {
    return <Page title={t("Программа не найдена")} back={href("plans")}><Empty icon="plan" title={t("Программы нет на этом устройстве")} text={t("Возможно, она удалена.")} /></Page>;
  }
  const shown = plan ? getExercise(plan.exercises[0]!.exercise_id) : exercise;
  return (
    <Page title={plan ? (plan.origin === "week" ? dayTitle(plan) : t(plan.title)) : t("Тренировка")} subtitle={t("Камера считает повторения и подсказывает. Видео не покидает устройство.")} back={plan ? href("plans") : undefined}>
      <div class="split">
        <BodyView label={`${t("Трёхмерный показ упражнения")}: ${t(shown.name)}`} state={{ exercise: shown.id, colors: workColors(shown.id) }} options={{ zoom: false }} tools />
        <div class="stack">
          <Card>
            {!plan && <Select label={t("Упражнение")} value={exercise.id} options={[...EXERCISES.values()].map((e) => [e.id, t(e.name)])} onChange={(v) => setExercise(getExercise(v))} />}
            {plan && <ul class="plain">{plan.exercises.map((e, i) => <li key={i}>{t(getExercise(e.exercise_id).name)}: {e.sets} × {e.hold_seconds !== null ? `${e.hold_seconds} ${t("с")}` : e.reps}</li>)}</ul>}
            <ol class="steps">{shown.preparation.map((p) => <li key={p}>{t(p)}</li>)}</ol>
            <Button kind="primary" icon="camera" wide onClick={() => begin(false)}>{t("Включить камеру и начать")}</Button>
            <Button icon="play" wide onClick={() => begin(true)}>{t("Посмотреть демонстрацию")}</Button>
          </Card>
          <CameraChoice />
          {!plan && <div class="row"><Button icon="plan" href={href("plans")}>{t("Мой план")}</Button><Button icon="arena" href={href("arena")}>{t("Полигон")}</Button></div>}
          <p class="small muted">{t("Подход начнётся сам, когда вас будет видно целиком. При боли прекратите упражнение.")}</p>
        </div>
      </div>
    </Page>
  );
}

function CameraChoice() {
  const s = useStore(settings);
  return (
    <Card>
      <Select label={t("Камера")} value={s.facing} options={[["user", t("Передняя или веб-камера")], ["environment", t("Задняя")]]} onChange={(facing) => update({ facing })} />
      <Switch label={t("Трёхмерный двойник")} note={t("Фигура рядом с изображением повторяет ваши движения. Глубина с одной камеры — оценка.")} checked={s.twin} onChange={(twin) => update({ twin })} />
    </Card>
  );
}

function Session({ trainer, plan, onAgain, onExit }: { trainer: Trainer; plan: Plan | null; onAgain: () => void; onExit: () => void }) {
  const s = useStore(trainer.state);
  useStore(settings);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    trainer.attach(canvas.current);
    return () => trainer.attach(null);
  }, [trainer, s.mode]);
  const exercise = getExercise(s.exerciseId);
  if (s.mode === "problem") {
    const [title, text] = PROBLEMS[s.problem ?? "failed"]!;
    return (
      <Page title={t("Тренировка")}>
        <Empty icon="camera_off" title={t(title)} text={t(text)}>
          <Button kind="primary" icon="refresh" onClick={() => void trainer.retry()}>{t("Попробовать снова")}</Button>
          <Button onClick={onExit}>{t("Назад")}</Button>
        </Empty>
        {s.results.length > 0 && <Notice kind="info">{t("Выполненная часть подхода сохранена в истории.")}</Notice>}
      </Page>
    );
  }
  if (s.mode === "finished") return <Result trainer={trainer} plan={plan} onAgain={onAgain} onExit={onExit} />;
  return (
    <div class="stage" role="region" aria-label={t(exercise.name)}>
      <canvas ref={canvas} class={!trainer.demo && settings.value.facing === "user" ? "mirror" : ""} />
      {trainer.demo ? <Twin trainer={trainer} exercise={s.exerciseId} /> : settings.value.twin && s.mode === "running" && <div class="twin"><Twin trainer={trainer} exercise={s.exerciseId} /></div>}
      <Overlay trainer={trainer} hold={exercise.kind === "hold"} onExit={onExit} />
    </div>
  );
}

function Overlay({ trainer, hold, onExit }: { trainer: Trainer; hold: boolean; onExit: () => void }) {
  const s = useStore(trainer.state);
  const exercise = getExercise(s.exerciseId);
  const ok = s.status === "ok";
  const status = s.status ? `${t(catalog.labels.status![s.status]!)}${s.detail.length ? `: ${s.detail.map(t).join(", ")}` : ""}` : "";
  const big = hold ? clock(s.hold) : String(s.count);
  const hint = useMemo(() => {
    if (s.mode === "loading") return t(trainer.demo ? "Готовлю демонстрацию…" : "Включаю камеру и загружаю распознавание…");
    if (s.paused) return t("Пауза");
    if (s.stage === "check") return t("Встаньте в кадр целиком. Подход начнётся сам.");
    if (s.stage === "rest") return `${t("Дальше")}: ${s.nextId ? t(getExercise(s.nextId).name) : ""}`;
    return "";
  }, [s.mode, s.paused, s.stage, s.nextId]);
  const percentDone = Math.round(s.progress * 100);
  return (
    <>
      <div class="hud top">
        <div>
          <h1>{t(exercise.name)}</h1>
          {s.goal !== null && <p>{t("подход")} {s.setIndex}/{s.sets} · {t("цель")} {s.goal}{hold ? ` ${t("с")}` : ""}</p>}
        </div>
        {trainer.demo ? <span class="chip">{t("Демонстрация")}</span>
          : status && <span class={`chip ${ok ? "ok" : "warn"}`} role="status"><Icon name={ok ? "check" : "warning"} size={18} />{ok ? t("Вас видно") : status}</span>}
      </div>
      {s.stage === "countdown" && s.left !== null && !s.paused && <div class="count-in" aria-live="assertive">{Math.max(1, Math.ceil(s.left))}</div>}
      {hint && <p class="hint" role="status">{hint}</p>}
      <div class="hud bottom">
        {s.stage === "active" && (
          <div class="counter">
            <strong aria-live="off">{big}</strong>
            <div class="grow">
              <span>{t(exercise.phases[s.phase] ?? "")}</span>
              {!hold && <div class="progress" role="progressbar" aria-label={t("Ход повторения")} aria-valuenow={percentDone}><i style={{ width: `${percentDone}%` }} /></div>}
              {s.incomplete > 0 && <small>{t("не завершено")}: {s.incomplete}</small>}
              {s.message && <p class="tip" role="status">{t(s.message.title)}</p>}
            </div>
          </div>
        )}
        {s.stage === "rest" && <div class="counter"><strong>{clock(s.left ?? 0)}</strong><span>{t("Отдых")}</span></div>}
        <div class="row center">
          {s.stage === "check" && s.mode === "running" && <Button onClick={() => trainer.skip()}>{t("Начать сейчас")}</Button>}
          {s.stage === "rest" && <Button kind="primary" onClick={() => trainer.skip()}>{t("Пропустить отдых")}</Button>}
          {(s.stage === "active" || s.stage === "rest") && <Button icon={s.paused ? "play" : "pause"} onClick={() => trainer.togglePause()}>{s.paused ? t("Продолжить") : t("Пауза")}</Button>}
          {s.stage === "active" && !trainer.free && <Button icon="check" onClick={() => trainer.completeSet()}>{t("Завершить подход")}</Button>}
          <Button icon="stop" kind={s.stage === "active" && trainer.free ? "primary" : ""} onClick={() => (s.stage === "active" || s.results.length ? trainer.finish() : onExit())}>{s.stage === "active" || s.results.length ? t("Завершить") : t("Выйти")}</Button>
          <Sound />
        </div>
      </div>
    </>
  );
}

export function Sound() {
  const s = useStore(settings);
  return <IconButton icon={s.voice ? "volume" : "mute"} label={s.voice ? t("Выключить голос") : t("Включить голос")} onClick={() => update({ voice: !s.voice })} />;
}

function Result({ trainer, plan, onAgain, onExit }: { trainer: Trainer; plan: Plan | null; onAgain: () => void; onExit: () => void }) {
  const s = trainer.state.value;
  const last = s.results.at(-1);
  const { completed, planned } = trainer.done;
  const [record, setRecord] = useState<number | null>(null);
  useEffect(() => {
    if (last && !plan) void sessions().then((rows) => setRecord(beaten(rows, last)), () => undefined);
  }, [last?.id]);
  const title = plan ? (completed >= planned ? t("Программа выполнена") : t("Программа остановлена")) : t("Подход завершён");
  return (
    <Page title={title} subtitle={plan ? `${t("Подходов выполнено")}: ${completed}/${planned}` : last && t(getExercise(last.exercise_id).name)}>
      {!last && <Empty icon="info" title={t("Сохранять нечего")} text={t("Подход не начался или длился меньше секунды.")} />}
      {s.unsaved && <Notice kind="error">{t("Браузер не дал сохранить результат. Освободите место или выйдите из приватного режима.")}</Notice>}
      {trainer.demo && last && <Notice kind="info">{t("Это демонстрация. В общую статистику синтетические данные не входят.")}</Notice>}
      {last && record !== null && <Notice kind="ok">{t("Личный рекорд")}: {headline(last)} {t("Прежний результат")}: {isHold(last) ? clock(record) : record}.</Notice>}
      {last && !plan && <><Metrics s={last} /><Attention s={last} /></>}
      {plan && s.results.length > 0 && (
        <Card>{s.results.map((r) => (
          <a key={r.id} class="line" href={href("session", r.id)}><span class="grow">{t(getExercise(r.exercise_id).name)}</span><strong>{headline(r)}</strong><Icon name="forward" /></a>
        ))}</Card>
      )}
      <div class="row">
        <Button kind="primary" icon="refresh" onClick={onAgain}>{plan ? t("Повторить программу") : t("Повторить подход")}</Button>
        {last && !plan && <Button icon="chart" onClick={() => go("session", last.id)}>{t("Открыть отчёт")}</Button>}
        {last && !plan && <ShareButton s={last} />}
        <Button onClick={onExit}>{t("Другое упражнение")}</Button>
      </div>
    </Page>
  );
}
