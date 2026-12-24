/** Сеанс анализа: единственный путь от позы к результату. Порт application/session.py. */
import { catalog, defaults, type Exercise, type Params } from "./catalog";
import { ExerciseEngine, type EngineUpdate, type TechniqueEvent } from "./engine";
import { FeedbackEngine, type Message } from "./feedback";
import { PoseFilter } from "./filter";
import type { Repetition } from "./fsm";
import type { Maybe } from "./geometry";
import { get, MeasurementEngine, type Sample } from "./measure";
import type { PoseFrame } from "./pose";
import { ObservationAssessor, type Quality } from "./quality";

export type Origin = "camera" | "video" | "synthetic";

export interface AnalysisFrame extends EngineUpdate {
  t: number;
  pose: PoseFrame;
  sample: Sample;
  quality: Quality;
  completed: number;
  incomplete: number;
  holdSeconds: number;
  messages: Message[];
}

/** Имена полей совпадают с ExerciseSession программы для компьютера. */
export interface SessionRecord {
  id: string;
  exercise_id: string;
  workout_session_id: Maybe<string>;
  set_index: Maybe<number>;
  origin: Origin;
  source_label: string;
  started_at: string;
  duration_s: number;
  frames_total: number;
  frames_usable: number;
  detector: string;
  model_id: string;
  filter_kind: "one_euro";
  config_hash: string;
  config_values: Params;
  app_version: string;
  notes: string;
  reps: Repetition[];
  events: TechniqueEvent[];
  /** Основное измерение, не чаще 10 значений в секунду: [время, значение или null]. */
  series: [number, Maybe<number>][];
}

const PAUSE_GAP_S = 1;
const SERIES_STEP_S = 0.1;
const MIN_CONFIDENCE = 0.5;

export class AnalysisSession {
  readonly engine: ExerciseEngine;
  framesTotal = 0;
  framesUsable = 0;
  /** Время наблюдения без пауз длиннее секунды. */
  duration = 0;
  private readonly filter = new PoseFilter(Math.min(0.3, MIN_CONFIDENCE));
  private readonly measure = new MeasurementEngine(MIN_CONFIDENCE);
  private readonly assessor: ObservationAssessor;
  private readonly feedback = new FeedbackEngine();
  private readonly startedAt = new Date();
  private readonly series: [number, Maybe<number>][] = [];
  private firstTime = 0;
  private lastTime = 0;

  constructor(
    readonly exercise: Exercise,
    params: Params = defaults(exercise),
  ) {
    this.engine = new ExerciseEngine(exercise, params);
    this.assessor = new ObservationAssessor(exercise, MIN_CONFIDENCE);
  }

  process(pose: PoseFrame): AnalysisFrame {
    const t = pose.t;
    if (!this.framesTotal) this.firstTime = t;
    const step = this.framesTotal ? t - this.lastTime : 0;
    if (step > 0 && step <= PAUSE_GAP_S) this.duration += step;
    this.lastTime = Math.max(this.lastTime, t);
    const smoothed = this.filter.apply(pose);
    const sample = this.measure.measure(smoothed);
    const quality = this.assessor.assess(smoothed, sample);
    const update = this.engine.update(sample, quality.status !== "bad_view");
    this.framesTotal += 1;
    if (quality.status === "ok") this.framesUsable += 1;
    const last = this.series.at(-1);
    if (!last || t - last[0] >= SERIES_STEP_S - 1e-9) this.series.push([t, get(sample, this.exercise.primary)]);
    return {
      ...update, t, pose: smoothed, sample, quality,
      completed: this.engine.completed,
      incomplete: this.engine.incomplete,
      holdSeconds: this.engine.holdSeconds,
      messages: this.feedback.process(t, update.events, quality),
    };
  }

  finish(): void {
    this.engine.finish();
  }

  toRecord(meta: {
    origin: Origin;
    detector: string;
    model_id: string;
    source_label?: string;
    workout_session_id?: string;
    set_index?: number;
  }): SessionRecord {
    // Время записи отсчитывается от начала сеанса, а не от включения камеры.
    const zero = this.firstTime;
    const shift = (v: Maybe<number>): Maybe<number> => (v === null ? null : v - zero);
    return {
      id: crypto.randomUUID().replaceAll("-", ""),
      exercise_id: this.exercise.id,
      workout_session_id: meta.workout_session_id ?? null,
      set_index: meta.set_index ?? null,
      origin: meta.origin,
      source_label: (meta.source_label ?? "").slice(0, 300),
      started_at: this.startedAt.toISOString(),
      duration_s: this.duration,
      frames_total: this.framesTotal,
      frames_usable: this.framesUsable,
      detector: meta.detector,
      model_id: meta.model_id,
      filter_kind: "one_euro",
      config_hash: this.exercise.config_hash,
      config_values: { ...this.engine.params },
      app_version: `web ${catalog.version}`,
      notes: "",
      reps: this.engine.reps.map((r) => ({
        ...r, started_at: r.started_at - zero, ended_at: r.ended_at - zero, peak_time: shift(r.peak_time),
      })),
      events: this.engine.events.map((e) => ({ ...e, media_time: e.media_time - zero })),
      series: this.series.map(([t, v]) => [Number((t - zero).toFixed(2)), v === null ? null : Number(v.toFixed(3))]),
    };
  }
}
