/** One Euro Filter для точек позы. Порт biomechanics/filters.py с теми же параметрами по умолчанию. */
import { confidence, type Landmark, type PoseFrame } from "./pose";

class OneEuro {
  private t: number | null = null;
  private x = 0;
  private dx = 0;

  constructor(
    private readonly minCutoff = 1.5,
    private readonly beta = 6,
    private readonly dCutoff = 1,
  ) {}

  private static alpha(cutoff: number, dt: number): number {
    const r = 2 * Math.PI * cutoff * dt;
    return r / (r + 1);
  }

  next(t: number, value: number): number {
    if (this.t === null) {
      this.t = t;
      this.x = value;
      return value;
    }
    const dt = t - this.t;
    if (dt <= 0) return this.x;
    this.dx += OneEuro.alpha(this.dCutoff, dt) * ((value - this.x) / dt - this.dx);
    this.x += OneEuro.alpha(this.minCutoff + this.beta * Math.abs(this.dx), dt) * (value - this.x);
    this.t = t;
    return this.x;
  }
}

export class PoseFilter {
  private filters = new Map<number, [OneEuro, OneEuro]>();
  private seen = new Map<number, number>();

  constructor(
    private readonly minConfidence = 0.3,
    private readonly maxGap = 0.5,
  ) {}

  apply(frame: PoseFrame): PoseFrame {
    if (!frame.points.size) return frame;
    const t = frame.t;
    const out = new Map<number, Landmark>();
    for (const [key, p] of frame.points) {
      // Недостоверная точка не обновляет фильтр: её выброс испортил бы следующие значения.
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y) || confidence(p) < this.minConfidence) {
        out.set(key, p);
        continue;
      }
      const last = this.seen.get(key);
      let pair = this.filters.get(key);
      if (!pair || last === undefined || t < last || t - last > this.maxGap) {
        pair = [new OneEuro(), new OneEuro()];
        this.filters.set(key, pair);
      }
      out.set(key, { x: pair[0].next(t, p.x), y: pair[1].next(t, p.y), confidence: p.confidence });
      this.seen.set(key, t);
    }
    return { ...frame, points: out };
  }
}
