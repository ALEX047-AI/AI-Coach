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
import { saveMotion, saveSession } from "./db";
import { buzz, keepAwake, keepData, say, unlockVoice } from "./device";
import { drawPose, fitCanvas } from "./draw";
import { plural, t } from "./i18n";
import { Tape, type World } from "./motion";
import { Runner, type Stage } from "./runner";
import { settings } from "./settings";
import { CameraError, type CameraProblem, openCamera } from "./sources";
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
  /** Часы демонстрации, которые не останавливаются между подходами. */
  private demoNow = 0;
  private demoFrame: ((id: string, t: number) => PoseFrame) | null = null;
  private lastFrame = -1;
  private times: number[] = [];
  private spoken = 0;
  private tipUntil = 0;
  private canvas: HTMLCanvasElement | null = null;
  private tape = new Tape();
  /** Объёмные точки последнего кадра: их показывает трёхмерный двойник. */
  world: { t: number; points: World } | null = null;

  constructor(
    private readonly plan: Plan,
    /** Свободный подход не имеет цели и завершается пользователем или уходом из кадра. */
    readonly free: boolean,
    readonly demo: boolean,
    /** Отсчёт: на полигоне его заменяет бег до снаряда. */
    private readonly wait: { countdown?: number; first?: number } = {},
  ) {
    this.runner = this.fresh();
    this.state = signalStore<TrainerState>({
      mode: "loading", problem: null, stage: "check", paused: false, exerciseId: plan.exercises[0]!.exercise_id,
      setIndex: 1, sets: 1, goal: null, nextId: null, left: null, count: 0, hold: 0, incomplete: 0, phase: "setup",
      progress: 0, status: null, detail: [], message: null, fps: 0, results: [], unsaved: false,
    });
    this.lookAt();
  }

  private fresh(): Runner {
    const usual = this.wait.countdown ?? settings.value.countdown;
    return new Runner(this.plan, usual, this.wait.first ?? usual);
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
    if (this.demo) this.demoFrame = (await import("../three/demo")).demoFrame;
    if (this.released) return this.release();
    this.demoTime = 0;
    this.demoLast = performance.now() / 1000;
    this.freeScreen = await keepAwake();
    this.lastTick = performance.now() / 1000;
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
      this.runner = this.fresh();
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
    const size = { width: this.video.videoWidth, height: this.video.videoHeight };
    let pose: PoseFrame;
    if (this.demo) {
      // Медленный телефон показывает демонстрацию медленнее, а не пропускает её движения.
      const step = Math.min(now - this.demoLast, 1 / 15);
      this.demoTime += step;
      this.demoNow += step;
      this.demoLast = now;
      pose = this.demoFrame!(this.exercise.id, this.demoTime);
    } else {
      // Кадр рисуется до распознавания: на медленном устройстве видео успело бы уйти вперёд, и скелет отставал бы от тела.
      if (this.canvas) fitCanvas(this.canvas, size.width, size.height).drawImage(this.video, 0, 0, size.width, size.height);
      try {
        pose = this.detector!.detect(this.video, now, size.width, size.height);
      } catch (e) {
        console.error(e);
        return this.fail(e instanceof NoGraphics ? "graphics" : "model");
      }
    }
    // Задержка браузера в демонстрации не должна выглядеть как потеря человека.
    pose = { ...pose, t: this.demo ? this.demoNow : now };
    if (pose.world) this.world = { t: now, points: pose.world };
    this.times.push(now);
    while (now - this.times[0]! > 1) this.times.shift();
    this.paint(pose, size);
    this.analyze(pose, now);
  }

  private paint(pose: PoseFrame, { width, height }: { width: number; height: number }): void {
    if (!this.canvas) return;
    if (this.demo) return this.paintDemo(this.canvas, pose);
    drawPose(this.canvas.getContext("2d")!, pose, width, height);
  }

  /** Плоская схема под трёхмерной фигурой: видна, если браузер не даёт WebGL. */
  private paintDemo(canvas: HTMLCanvasElement, pose: PoseFrame): void {
    const [w, h] = [canvas.clientWidth * devicePixelRatio, canvas.clientHeight * devicePixelRatio];
    const c = fitCanvas(canvas, Math.round(w), Math.round(h));
    const scale = Math.min(w / 0.8, h * 0.8);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.fillStyle = "#08090D";
    c.fillRect(0, 0, w, h);
    c.setTransform(1, 0, 0, 1, w / 2 - (scale * pose.width) / pose.height / 2, h * 0.7 - 0.93 * scale);
    drawPose(c, pose, (scale * pose.width) / pose.height, scale);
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
    this.tape.add(pose.t, pose.world);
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
    if (!r.paused && (r.completed > 0 || r.stage !== "check")) this.elapsed += Math.min(1, now - this.lastTick);
    this.lastTick = now;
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
    this.tape = new Tape();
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
    const motion = this.tape.toMotion(record.id);
    if (motion) saveMotion(motion).catch((e: unknown) => console.warn(e)); // без записи отчёт остаётся полным, нет только 3D-просмотра
    saveSession(record).catch((e: unknown) => {
      console.error(e);
      this.patch({ unsaved: true });
    });
  }

  /** Подходы, законченные до цели: в рекорды полигона они не идут. */
  short = 0;
  private countShort(): void {
    const { count, hold } = this.state.value;
    if (!this.free && !this.runner.reached(count, hold)) this.short += 1;
  }

  completeSet(): void {
    this.countShort();
    this.collect();
    this.runner.completeSet(performance.now() / 1000);
    if (this.runner.stage === "done") this.end();
    else {
      if (this.runner.stage === "rest") say(t("Отдых"));
      else this.lookAt();
      this.patch({ stage: this.runner.stage, nextId: this.runner.next?.item.exercise_id ?? null });
    }
  }

  /** Сколько подходов уже закончено. */
  get completed(): number {
    return this.runner.completed;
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
      this.countShort();
      this.collect();
      this.runner.completed += 1;
    }
    this.end();
  }

  /** Упражнение сейчас выполняется: фигура повторяет движение, иначе стоит. */
  get moving(): boolean {
    return this.runner.stage === "active" && !this.runner.paused;
  }

  /** Время тренировки без пауз и без ожидания человека перед первым подходом. */
  elapsed = 0;
  private lastTick = 0;

  /** Время с начала упражнения в демонстрации. */
  get demoClock(): number {
    return this.demoTime;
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
