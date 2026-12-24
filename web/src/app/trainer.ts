/** Ведёт тренировку: источник кадров, распознавание, ход подходов, сохранение. Экран только показывает состояние. */
import { getExercise, type Plan } from "../core/catalog";
import type { Message } from "../core/feedback";
import type { Phase } from "../core/fsm";
import type { PoseFrame } from "../core/pose";
import type { Status } from "../core/quality";
import { MeasurementEngine } from "../core/measure";
import { ObservationAssessor } from "../core/quality";
import { AnalysisSession, type SessionRecord } from "../core/session";
import { createDetector, type Detector, NoGraphics } from "./detector";
import { saveSession } from "./db";
import { buzz, keepAwake, keepData, say, unlockVoice } from "./device";
import { drawPose, fitCanvas } from "./draw";
import { plural, t } from "./i18n";
import { Runner, type Stage } from "./runner";
import { settings } from "./settings";
import { CameraError, type CameraProblem, DEMO_SIZE, demoBox, demoPose, openCamera } from "./sources";
import { signalStore } from "./store-signal";

const AUTO_FINISH_S = 3;
const MIN_SAVE_S = 1;
/** Сколько подсказка остаётся на экране: дольше она относилась бы уже к другому движению. */
const TIP_S = 4;

export interface TrainerState {
  mode: "loading" | "running" | "problem" | "finished";
  problem: CameraProblem | "model" | "graphics" | null;
  stage: Stage;
  paused: boolean;
  exerciseId: string;
  setIndex: number;
  sets: number;
  goal: number | null;
  nextId: string | null;
  left: number | null;
  count: number;
  hold: number;
  incomplete: number;
  phase: Phase;
  progress: number;
  status: Status | null;
  detail: string[];
  message: Message | null;
  fps: number;
  results: SessionRecord[];
  unsaved: boolean;
}

export class Trainer {
  readonly state;
  private runner: Runner;
  readonly workoutId = crypto.randomUUID().replaceAll("-", "");
  private session: AnalysisSession | null = null;
  private watch!: { measure: MeasurementEngine; assess: ObservationAssessor };
  private detector: Detector | null = null;
  private stream: MediaStream | null = null;
  private readonly video = document.createElement("video");
  private frameId = 0;
  private timer = 0;
  private released = false;
  private freeScreen: (() => void) | null = null;
  private goneSince: number | null = null;
  private demoTime = 0;
  private demoLast = 0;
  private lastFrame = -1;
  private times: number[] = [];
  private spoken = 0;
  private tipUntil = 0;

  constructor(
    private readonly plan: Plan,
    /** Свободный подход не имеет цели и завершается пользователем или уходом из кадра. */
    readonly free: boolean,
    readonly demo: boolean,
    private canvas: HTMLCanvasElement | null = null,
  ) {
    this.runner = new Runner(plan, settings.value.countdown);
    this.state = signalStore<TrainerState>({
      mode: "loading", problem: null, stage: "check", paused: false, exerciseId: plan.exercises[0]!.exercise_id,
      setIndex: 1, sets: 1, goal: null, nextId: null, left: null, count: 0, hold: 0, incomplete: 0, phase: "setup",
      progress: 0, status: null, detail: [], message: null, fps: 0, results: [], unsaved: false,
    });
    this.lookAt();
  }

  attach(canvas: HTMLCanvasElement | null): void {
    this.canvas = canvas;
  }

  private patch(changes: Partial<TrainerState>): void {
    if (!this.released) this.state.set({ ...this.state.value, ...changes });
  }

  private get exercise() {
    return getExercise(this.runner.current.item.exercise_id);
  }

  private lookAt(): void {
    this.watch = { measure: new MeasurementEngine(), assess: new ObservationAssessor(this.exercise) };
    const { item, index } = this.runner.current;
    this.patch({
      stage: this.runner.stage, exerciseId: item.exercise_id, setIndex: index, sets: item.sets,
      goal: this.free ? null : (item.hold_seconds ?? item.reps), nextId: this.runner.next?.item.exercise_id ?? null,
      count: 0, hold: 0, incomplete: 0, progress: 0, message: null,
    });
  }

  async start(): Promise<void> {
    this.patch({ mode: "loading", problem: null });
    unlockVoice();
    try {
      if (!this.demo) {
        // Камера спрашивается первой: ответ нужен, пока действует нажатие кнопки.
        this.stream = await openCamera(settings.value.facing);
        if (this.released) return this.release();
        this.stream.getVideoTracks()[0]!.addEventListener("ended", () => this.fail("busy"));
        this.video.playsInline = this.video.muted = true;
        this.video.srcObject = this.stream;
        // Safari останавливает кадры у видео, которого нет на странице.
        this.video.className = "source";
        document.body.append(this.video);
        await this.video.play();
        try {
          this.detector = await createDetector(settings.value.model);
        } catch (e) {
          console.error(e);
          return this.fail(e instanceof NoGraphics ? "graphics" : "model");
        }
      }
    } catch (e) {
      return this.fail(e instanceof CameraError ? e.reason : "failed");
    }
    if (this.released) return this.release();
    this.demoTime = 0;
    this.demoLast = performance.now() / 1000;
    this.freeScreen = await keepAwake();
    this.patch({ mode: "running" });
    this.timer = window.setInterval(() => this.tick(), 100);
    const loop = (): void => {
      if (this.released || this.state.value.mode !== "running") return;
      this.frame();
      this.frameId = requestAnimationFrame(loop);
    };
    loop();
  }

  private fail(problem: TrainerState["problem"]): void {
    this.collect();
    this.stopSource();
    this.patch({ mode: "problem", problem });
  }

  /** После сбоя подход начинается с проверки положения: прерванное движение не досчитывается. */
  async retry(): Promise<void> {
    if (this.runner.stage === "active" || this.runner.stage === "countdown") {
      const done = this.state.value.results;
      this.runner = new Runner(this.plan, settings.value.countdown);
      this.patch({ results: done });
      this.lookAt();
    }
    await this.start();
  }

  private frame(): void {
    const now = performance.now() / 1000;
    if (!this.demo) {
      if (this.video.readyState < 2 || this.video.currentTime === this.lastFrame) return;
      this.lastFrame = this.video.currentTime;
    }
    const size = this.demo ? DEMO_SIZE : { width: this.video.videoWidth, height: this.video.videoHeight };
    let pose: PoseFrame;
    if (this.demo) {
      // Медленный телефон показывает демонстрацию медленнее, а не пропускает её движения.
      this.demoTime += Math.min(now - this.demoLast, 1 / 15);
      this.demoLast = now;
      pose = demoPose(this.exercise.id, this.demoTime);
    }
    else {
      try {
        pose = this.detector!.detect(this.video, now, size.width, size.height);
      } catch (e) {
        console.error(e);
        return this.fail(e instanceof NoGraphics ? "graphics" : "model");
      }
    }
    pose = { ...pose, t: now };
    this.times.push(now);
    while (now - this.times[0]! > 1) this.times.shift();
    this.paint(pose, size);
    this.analyze(pose, now);
  }

  private paint(pose: PoseFrame, { width, height }: { width: number; height: number }): void {
    if (!this.canvas) return;
    if (this.demo) return this.paintDemo(this.canvas, pose);
    const c = fitCanvas(this.canvas, width, height);
    c.drawImage(this.video, 0, 0, width, height);
    drawPose(c, pose, width, height);
  }

  /** Схема занимает свободную середину экрана: на телефоне кадр 16:9 был бы слишком мелким. */
  private paintDemo(canvas: HTMLCanvasElement, pose: PoseFrame): void {
    const [w, h] = [canvas.clientWidth * devicePixelRatio, canvas.clientHeight * devicePixelRatio];
    const c = fitCanvas(canvas, Math.round(w), Math.round(h));
    const b = demoBox(this.exercise.id);
    const scale = Math.min((w * 0.84) / b.w, (h * 0.54) / b.h);
    const floor = h * 0.68;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.fillStyle = "#0B1018";
    c.fillRect(0, 0, w, h);
    c.fillStyle = "#243246";
    c.fillRect(0, floor + scale * 0.02, w, Math.max(2, scale * 0.004));
    c.setTransform(1, 0, 0, 1, w / 2 - (b.x + b.w / 2) * scale, floor - (b.y + b.h) * scale);
    drawPose(c, pose, (scale * DEMO_SIZE.width) / DEMO_SIZE.height, scale);
    c.setTransform(1, 0, 0, 1, 0, 0);
  }

  private analyze(pose: PoseFrame, now: number): void {
    const r = this.runner;
    if (r.stage !== "active" || r.paused || !this.session) {
      const q = this.watch.assess.assess(pose, this.watch.measure.measure(pose));
      r.observe(now, q.status === "ok");
      this.patch({ status: q.status, detail: q.detail, fps: this.times.length });
      return;
    }
    const f = this.session.process(pose);
    const message = f.messages[0] ?? null;
    if (message) this.tipUntil = now + TIP_S;
    this.patch({
      status: f.quality.status, detail: f.quality.detail, count: f.completed, hold: f.holdSeconds,
      incomplete: f.incomplete, phase: f.phase, progress: f.progress ?? 0, fps: this.times.length,
      ...(message ? { message } : now > this.tipUntil ? { message: null } : {}),
    });
    this.announce(f.completed, f.holdSeconds, message);
    if (!this.free && r.reached(f.completed, f.holdSeconds)) this.completeSet();
    else if (this.left(now, f.completed > 0 || f.holdSeconds > 0, f.quality.status)) this.finish();
  }

  private announce(count: number, hold: number, message: Message | null): void {
    const isHold = this.exercise.kind === "hold";
    if (!isHold && count > this.spoken) {
      this.spoken = count;
      buzz(60);
      if (!message) say(String(count));
    } else if (isHold && Math.floor(hold / 10) > this.spoken) {
      this.spoken = Math.floor(hold / 10);
      if (!message) say(plural(this.spoken * 10, "секунда", "секунды", "секунд"));
    }
    if (message) say(t(message.title));
  }

  private left(now: number, moved: boolean, status: Status): boolean {
    if (!this.free || this.demo || !settings.value.autoFinish || !moved || status !== "no_person") {
      this.goneSince = null;
      return false;
    }
    this.goneSince ??= now;
    return now - this.goneSince >= AUTO_FINISH_S;
  }

  private tick(): void {
    const now = performance.now() / 1000;
    const r = this.runner;
    const before = r.stage;
    const shown = this.state.value.left;
    r.tick(now);
    const left = r.remaining(now);
    if (r.stage !== before) {
      if (r.stage === "active") this.beginSet();
      else if (before === "rest") this.lookAt();
    }
    if (r.stage === "countdown" && left !== null && Math.ceil(left) !== Math.ceil(shown ?? -1) && left > 0) say(String(Math.ceil(left)));
    this.patch({ stage: r.stage, paused: r.paused, left });
  }

  private beginSet(): void {
    this.session = new AnalysisSession(this.exercise);
    this.spoken = 0;
    this.goneSince = null;
    this.demoTime = 0;
    this.demoLast = performance.now() / 1000;
    buzz(150);
    say(t("Начали"));
    this.patch({ count: 0, hold: 0, incomplete: 0, progress: 0, message: null });
  }

  /** Сохраняет подход, если в нём было наблюдение. */
  private collect(): void {
    const s = this.session;
    this.session = null;
    if (!s) return;
    s.finish();
    if (s.duration < MIN_SAVE_S) return;
    const record = s.toRecord({
      origin: this.demo ? "synthetic" : "camera",
      detector: this.detector?.name ?? "synthetic",
      model_id: this.detector?.modelId ?? "",
      source_label: this.demo ? "Демонстрация" : "Камера",
      ...(this.free ? {} : { workout_session_id: this.workoutId, set_index: this.runner.current.index }),
    });
    this.patch({ results: [...this.state.value.results, record] });
    if (!this.demo) keepData();
    saveSession(record).catch((e: unknown) => {
      console.error(e);
      this.patch({ unsaved: true });
    });
  }

  completeSet(): void {
    this.collect();
    this.runner.completeSet(performance.now() / 1000);
    if (this.runner.stage === "done") this.end();
    else {
      if (this.runner.stage === "rest") say(t("Отдых"));
      else this.lookAt();
      this.patch({ stage: this.runner.stage, nextId: this.runner.next?.item.exercise_id ?? null });
    }
  }

  skip(): void {
    const r = this.runner;
    if (r.stage === "check") r.startCountdown(performance.now() / 1000);
    else if (r.stage === "rest") {
      r.skipRest();
      this.lookAt();
    }
    this.patch({ stage: r.stage });
  }

  togglePause(): void {
    const now = performance.now() / 1000;
    if (this.runner.paused) this.runner.resume(now);
    else this.runner.pause(now);
    this.patch({ paused: this.runner.paused });
  }

  /** Досрочное завершение: выполненная часть подхода сохраняется. */
  finish(): void {
    if (this.runner.stage === "active") {
      this.collect();
      this.runner.completed += 1;
    }
    this.end();
  }

  get done(): { completed: number; planned: number } {
    return { completed: this.runner.completed, planned: this.runner.sets.length };
  }

  private end(): void {
    this.runner.stop();
    this.stopSource();
    say(t("Подход завершён"));
    this.patch({ mode: "finished", stage: "done" });
  }

  private stopSource(): void {
    clearInterval(this.timer);
    cancelAnimationFrame(this.frameId);
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;
    this.video.srcObject = null;
    this.video.remove();
    this.detector?.close();
    this.freeScreen?.();
    this.freeScreen = null;
  }

  /** Экран закрыт: камера выключается сразу, начатый подход сохраняется. */
  release(): void {
    this.collect();
    this.stopSource();
    this.released = true;
  }
}
