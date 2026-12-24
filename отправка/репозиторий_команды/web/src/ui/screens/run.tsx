/** Прохождение полигона: спортсмен бежит по трассе, а на станциях повторяет движения человека перед камерой. */
import { useEffect, useMemo, useRef, useState } from "preact/hooks";
import { catalog, getExercise } from "../../core/catalog";
import { check, type Course, isHoldId, kindOf, PRESETS, runPlan } from "../../app/course";
import { courses as loadCourses, type CourseRun, runs as loadRuns, saveRun } from "../../app/db";
import { clock, t } from "../../app/i18n";
import { href } from "../../app/router";
import { settings } from "../../app/settings";
import { useStore } from "../../app/store-signal";
import { Trainer } from "../../app/trainer";
import type { Shot } from "../../three/passes";
import { Button, Card, Empty, Icon, Metric, Notice, Page } from "../kit";
import { headline } from "../result";
import { YardView } from "../yard-view";
import { bestRun, CourseFacts } from "./arena";
import { PROBLEMS, Sound } from "./train";

export function RunScreen({ id }: { id: string }) {
  const [course, setCourse] = useState<Course | null | undefined>(() => PRESETS.find((p) => p.course.id === id)?.course);
  const [trainer, setTrainer] = useState<Trainer | null>(null);
  const [runs, setRuns] = useState<CourseRun[]>([]);
  useEffect(() => {
    if (!course) void loadCourses().then((rows) => setCourse(rows.find((c) => c.id === id) ?? null), () => setCourse(null));
    void loadRuns().then(setRuns, () => undefined);
  }, [id]);
  useEffect(() => () => trainer?.release(), [trainer]);
  if (course === undefined) return <Page title={t("Полигон")} back={href("arena")}><p class="muted">{t("Загрузка…")}</p></Page>;
  if (!course || check(course).some((p) => p.level === "error")) {
    return <Page title={t("Полигон")} back={href("arena")}><Empty icon="arena" title={course ? t("Полигон ещё не готов") : t("Полигона нет на этом устройстве")} text={course ? t("Откройте его в редакторе и исправьте отмеченные места.") : t("Возможно, он удалён.")}>{course && <Button kind="primary" icon="edit" href={href("course", id)}>{t("Изменить")}</Button>}</Empty></Page>;
  }
  const begin = (demo: boolean): void => {
    const { plan, first } = runPlan(course);
    const next = new Trainer(plan, false, demo, { countdown: 0, first });
    setTrainer(next);
    void next.start();
  };
  if (trainer) return <Session key={trainer.workoutId} trainer={trainer} course={course} best={bestRun(runs, course.id)} onAgain={() => begin(trainer.demo)} onExit={() => setTrainer(null)} />;
  const best = bestRun(runs, course.id);
  return (
    <Page title={t(course.title)} subtitle={t("Пока спортсмен бежит, вы отдыхаете и готовитесь. На станции выполните упражнение перед камерой, и он двинется дальше.")} back={href("arena")}>
      <div class="lab">
        <YardView label={t("Трёхмерная площадка полигона")} course={course} events={{}} />
        <div class="stack">
          <Card>
            <CourseFacts c={course} />
            {best && <p class="row nowrap"><Icon name="trophy" />{t("Лучшее время")}: <b>{clock(best.seconds)}</b></p>}
            <Button kind="primary" icon="camera" wide onClick={() => begin(false)}>{t("Включить камеру и начать")}</Button>
            <Button icon="play" wide onClick={() => begin(true)}>{t("Посмотреть демонстрацию")}</Button>
          </Card>
          <Card title={t("Станции")}>
            <ol class="list">{runPlan({ ...course, laps: 1 }).stops.map(({ item }, n) => (
              <li key={item.id} class="line"><i class="dot" style={{ "--c": item.color }} /><span class="grow">{n + 1}. {t(kindOf(item.kind).title)}<small>{t(getExercise(item.exercise!).name)}</small></span><strong>{item.goal}{isHoldId(item.exercise!) ? ` ${t("с")}` : ""}</strong></li>
            ))}</ol>
            {course.laps > 1 && <p class="muted small">{t("Круги")}: {course.laps}</p>}
          </Card>
          <p class="small muted">{t("Прыгать через настоящие снаряды для счёта не нужно: камера стоит на месте. При боли прекратите занятие.")}</p>
        </div>
      </div>
    </Page>
  );
}

function Session({ trainer, course, best, onAgain, onExit }: { trainer: Trainer; course: Course; best: CourseRun | null; onAgain: () => void; onExit: () => void }) {
  const s = useStore(trainer.state);
  const run = useMemo(() => runPlan(course), [course]);
  const canvas = useRef<HTMLCanvasElement>(null);
  const ended = useRef(0);
  const [arrived, setArrived] = useState(false);
  const all = trainer.done.completed >= run.stops.length;
  useEffect(() => {
    trainer.attach(canvas.current);
    return () => trainer.attach(null);
  }, [trainer, s.mode]);
  // После последней станции спортсмен добегает до финиша.
  const last = run.stops.at(-1)!;
  const tail = run.route.seconds - last.at - last.seconds;
  useEffect(() => {
    if (s.mode !== "finished") return;
    ended.current = performance.now();
    const timer = setTimeout(() => setArrived(true), all ? tail * 1000 + 1800 : 0);
    return () => clearTimeout(timer);
  }, [s.mode]);
  if (s.mode === "problem") {
    const [title, text] = PROBLEMS[s.problem ?? "failed"]!;
    return (
      <Page title={t(course.title)}>
        <Empty icon="camera_off" title={t(title)} text={t(text)}>
          <Button kind="primary" icon="refresh" onClick={onAgain}>{t("Попробовать снова")}</Button><Button onClick={onExit}>{t("Назад")}</Button>
        </Empty>
      </Page>
    );
  }
  if (arrived) return <Result trainer={trainer} course={course} seconds={trainer.elapsed + (all ? tail : 0)} distance={run.route.distance} planned={run.stops.length} best={best} onAgain={onAgain} onExit={onExit} />;

  const n = Math.min(trainer.completed, run.stops.length - 1);
  const stop = run.stops[n]!;
  const exercise = getExercise(stop.item.exercise!);
  const hold = exercise.kind === "hold";
  const travelling = s.stage === "rest" || (s.stage === "countdown" && !n);
  const view = catalog.labels.view![exercise.views[0]!]!;
  const hint = s.mode === "loading" ? t(trainer.demo ? "Готовлю демонстрацию…" : "Включаю камеру и загружаю распознавание…")
    : s.mode === "finished" ? t("Финиш!") : s.paused ? t("Пауза") : s.stage === "check" ? t(n ? "Встаньте в кадр целиком." : "Встаньте в кадр целиком. Старт будет сам.") : "";
  return (
    <div class="stage" role="region" aria-label={t(course.title)}>
      <YardView label={t("Трёхмерная площадка полигона")} course={course} path={false} onReady={(yard) => {
        void Promise.all([import("../../three/passes"), import("../../three/mirror")]).then(([{ shotAt }, { Smooth, toJoints }]) => {
          const smooth = new Smooth();
          let joints: Shot["joints"] | null = null;
          let seen = 0;
          yard.steer(() => {
            const now = trainer.state.value;
            const at = run.stops[Math.min(trainer.completed, run.stops.length - 1)]!;
            if (now.mode === "finished") return shotAt(course, run.route, trainer.done.completed >= run.stops.length ? last.at + last.seconds + (performance.now() - ended.current) / 1000 : at.at);
            if (now.stage === "rest" || (now.stage === "countdown" && !trainer.completed)) return shotAt(course, run.route, Math.max(0, at.at - (now.left ?? 0)));
            if (now.stage === "check" && !trainer.completed) return shotAt(course, run.route, 0);
            const shot = shotAt(course, run.route, at.at + 0.001, trainer.demo && trainer.moving ? trainer.demoClock : -1);
            if (trainer.world && trainer.world.t !== seen) {
              seen = trainer.world.t;
              joints = smooth.next(toJoints(trainer.world.points), seen);
            }
            return joints && !trainer.demo ? { ...shot, joints } : shot;
          });
        });
      }} />
      <div class="hud top">
        <div>
          <h1>{s.mode === "finished" ? t(course.title) : `${t(kindOf(stop.item.kind).title)}: ${t(exercise.name)}`}</h1>
          <p>{t("станция")} {n + 1}/{run.stops.length} · {t("цель")} {stop.item.goal}{hold ? ` ${t("с")}` : ""} · {clock(trainer.elapsed)}</p>
          <div class="stops" aria-hidden="true">{run.stops.slice(0, 40).map((_, i) => <i key={i} class={i < trainer.completed ? "done" : i === n ? "now" : ""} />)}</div>
        </div>
        {trainer.demo && <span class="chip">{t("Демонстрация")}</span>}
      </div>
      {!trainer.demo && <div class="camera" hidden={s.mode === "loading" || s.mode === "finished"}><canvas ref={canvas} class={settings.value.facing === "user" ? "mirror" : ""} /></div>}
      {hint && <p class="hint" role="status">{hint}</p>}
      <div class="hud bottom">
        {s.mode === "running" && travelling && (
          <div class="counter"><strong>{Math.max(1, Math.ceil(s.left ?? 0))}</strong><div class="grow"><span>{t("Бег до станции")}</span><p class="tip">{t("Приготовьтесь")}: {t(exercise.name)}. {t("Ракурс")}: {t(view)}</p></div></div>
        )}
        {s.stage === "active" && (
          <div class="counter">
            <strong aria-live="off">{hold ? clock(s.hold) : s.count}</strong>
            <div class="grow">
              <span>{t(exercise.phases[s.phase] ?? "")}</span>
              {!hold && <div class="progress" role="progressbar" aria-label={t("Ход повторения")} aria-valuenow={Math.round(s.progress * 100)}><i style={{ width: `${Math.round(s.progress * 100)}%` }} /></div>}
              {s.message && <p class="tip" role="status">{t(s.message.title)}</p>}
            </div>
          </div>
        )}
        {s.mode !== "finished" && (
          <div class="row center">
            {s.stage === "check" && s.mode === "running" && <Button onClick={() => trainer.skip()}>{t("Начать сейчас")}</Button>}
            {s.stage === "rest" && <Button onClick={() => trainer.skip()}>{t("Сразу к станции")}</Button>}
            {(s.stage === "active" || s.stage === "rest") && <Button icon={s.paused ? "play" : "pause"} onClick={() => trainer.togglePause()}>{s.paused ? t("Продолжить") : t("Пауза")}</Button>}
            {s.stage === "active" && <Button icon="forward" onClick={() => trainer.completeSet()}>{t("Дальше")}</Button>}
            <Button icon="stop" onClick={() => (s.stage === "active" || s.results.length ? trainer.finish() : onExit())}>{s.stage === "active" || s.results.length ? t("Завершить") : t("Выйти")}</Button>
            <Sound />
          </div>
        )}
      </div>
    </div>
  );
}

function Result({ trainer, course, seconds, distance, planned, best, onAgain, onExit }: {
  trainer: Trainer; course: Course; seconds: number; distance: number; planned: number; best: CourseRun | null; onAgain: () => void; onExit: () => void;
}) {
  const s = trainer.state.value;
  const done = Math.min(trainer.done.completed, planned) - trainer.short;
  const finished = trainer.done.completed >= planned;
  const full = done >= planned;
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!s.results.length) return;
    const run: CourseRun = {
      id: trainer.workoutId, course_id: course.id, title: course.title, started_at: new Date(Date.now() - seconds * 1000).toISOString(), seconds, stations: done, planned, distance: finished ? distance : 0, demo: trainer.demo,
    };
    saveRun(run).catch(() => setFailed(true));
  }, []);
  const record = full && !trainer.demo && best && seconds < best.seconds;
  return (
    <Page title={finished ? t("Полигон пройден") : t("Полигон остановлен")} subtitle={t(course.title)}>
      {(failed || s.unsaved) && <Notice kind="error">{t("Браузер не дал сохранить результат. Освободите место или выйдите из приватного режима.")}</Notice>}
      {trainer.demo && <Notice kind="info">{t("Это демонстрация. В общую статистику синтетические данные не входят.")}</Notice>}
      {record && <Notice kind="ok">{t("Личный рекорд")}! {t("Прежний результат")}: {clock(best.seconds)}.</Notice>}
      <div class="metrics">
        <Metric label={t("Время")} value={clock(seconds)} />
        <Metric label={t("Станции")} value={`${done}/${planned}`} note={finished && !full ? t("часть станций закончена раньше цели") : undefined} />
        {finished && <Metric label={t("Путь спортсмена")} value={`${Math.round(distance)} ${t("м")}`} note={t("на площадке в 3D")} />}
      </div>
      {s.results.length > 0 && (
        <Card title={t("Подходы")}>{s.results.map((r) => (
          <a key={r.id} class="line" href={href("session", r.id)}><span class="grow">{t(getExercise(r.exercise_id).name)}</span><strong>{headline(r)}</strong><Icon name="forward" /></a>
        ))}</Card>
      )}
      <div class="row"><Button kind="primary" icon="refresh" onClick={onAgain}>{t("Пройти ещё раз")}</Button><Button onClick={onExit}>{t("К трассе")}</Button><Button icon="arena" href={href("arena")}>{t("Все полигоны")}</Button></div>
    </Page>
  );
}
