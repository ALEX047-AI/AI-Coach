/** Ход тренировки: проверка положения, отсчёт, подход, отдых. Время передаётся снаружи. */
import type { Plan, PlanItem } from "../core/catalog";

export type Stage = "check" | "countdown" | "active" | "rest" | "done";
const CHECK_OK_S = 1;

export class Runner {
  stage: Stage = "check";
  paused = false;
  completed = 0;
  readonly sets: { item: PlanItem; index: number }[];
  private at = 0;
  private until: number | null = null;
  private left: number | null = null;
  private okSince: number | null = null;

  constructor(
    plan: Plan,
    private readonly countdownS: number,
    /** Отсчёт перед первым подходом, если он другой. */
    private firstS: number = countdownS,
  ) {
    this.sets = plan.exercises.flatMap((item) => Array.from({ length: item.sets }, (_, i) => ({ item, index: i + 1 })));
    if (!this.sets.length) throw new Error("пустая программа");
  }

  get current(): { item: PlanItem; index: number } {
    return this.sets[this.at]!;
  }

  get next(): { item: PlanItem; index: number } | undefined {
    return this.sets[this.at + 1];
  }

  /** Состояние наблюдения во время проверки. Отсчёт начинается, когда человека видно секунду подряд. */
  observe(now: number, usable: boolean): void {
    if (this.stage !== "check" || this.paused) return;
    if (!usable) this.okSince = null;
    else if (this.okSince === null) this.okSince = now;
    else if (now - this.okSince >= CHECK_OK_S) this.startCountdown(now);
  }

  startCountdown(now: number): void {
    this.stage = "countdown";
    this.until = now + (this.at ? this.countdownS : this.firstS);
  }

  remaining(now: number): number | null {
    if (this.paused) return this.left;
    return this.until === null ? null : Math.max(0, this.until - now);
  }

  tick(now: number): void {
    if (this.paused || this.until === null || now < this.until) return;
    this.until = null;
    if (this.stage === "countdown") this.stage = "active";
    else if (this.stage === "rest") this.advance();
  }

  reached(reps: number, hold: number): boolean {
    const { item } = this.current;
    return item.hold_seconds !== null ? hold >= item.hold_seconds : item.reps !== null && reps >= item.reps;
  }

  completeSet(now: number): void {
    if (this.stage !== "active") throw new Error(`подход не идёт: ${this.stage}`);
    this.paused = false;
    this.completed += 1;
    if (!this.next) this.stage = "done";
    else if (this.current.item.rest_seconds > 0) {
      this.stage = "rest";
      this.until = now + this.current.item.rest_seconds;
    } else this.advance();
  }

  skipRest(): void {
    if (this.stage === "rest") this.advance();
  }

  private advance(): void {
    this.at += 1;
    this.stage = "check";
    this.until = this.okSince = null;
    this.paused = false;
  }

  pause(now: number): void {
    if (this.paused || this.stage === "done") return;
    this.left = this.until === null ? null : Math.max(0, this.until - now);
    this.paused = true;
  }

  resume(now: number): void {
    if (!this.paused) return;
    this.paused = false;
    this.okSince = null;
    if (this.left !== null) this.until = now + this.left;
    this.left = null;
  }

  stop(): void {
    this.stage = "done";
    this.until = null;
  }
}
