/** Очередь подсказок: не чаще заданного промежутка и без повторов. Порт feedback/engine.py. */
import { catalog, type Unit } from "./catalog";
import type { TechniqueEvent } from "./engine";
import type { Maybe } from "./geometry";
import type { Quality, Status } from "./quality";

const OBSERVATION_DELAY_S = 1;
const TTL_S = 6;

export interface Message {
  code: string;
  title: string;
  text: string;
  detail: string[];
  t: number;
  priority: number;
  observed: Maybe<number>;
  expected: Maybe<string>;
  rep_index: Maybe<number>;
}

const SUFFIX: Record<Unit, string> = { deg: "°", "deg/s": "°/с", s: " с", ratio: "", percent: "%" };

/** Округление половины к чётному, как в Python, чтобы тексты совпадали. */
function fixed(value: number, digits: number): string {
  const scaled = value * 10 ** digits;
  if (Math.abs(scaled % 1) === 0.5) return (2 * Math.round(scaled / 2) / 10 ** digits).toFixed(digits);
  return value.toFixed(digits);
}

export function formatValue(value: number, unit: Maybe<Unit>): string {
  if (unit === "ratio") return fixed(value, 2);
  if (unit === "s") return `${fixed(value, 2)} с`;
  return `${fixed(value, 0)}${unit ? SUFFIX[unit] : ""}`;
}

function formatExpected(e: TechniqueEvent): Maybe<string> {
  const { expected_min: lo, expected_max: hi, unit } = e;
  if (lo !== null && hi !== null) return `${formatValue(lo, unit)} – ${formatValue(hi, unit)}`;
  if (lo !== null) return `≥ ${formatValue(lo, unit)}`;
  return hi !== null ? `≤ ${formatValue(hi, unit)}` : null;
}

export class FeedbackEngine {
  private lastShown: Maybe<number> = null;
  private lastByCode = new Map<string, number>();
  private queue: { seq: number; message: Message }[] = [];
  private seq = 0;
  private status: Status = "ok";
  private statusSince = 0;
  private reported = false;

  constructor(
    private readonly minIntervalS = 4,
    private readonly repeatS = 12,
  ) {}

  process(t: number, events: TechniqueEvent[], quality: Quality): Message[] {
    if (this.lastShown !== null && t < this.lastShown) {
      this.lastShown = null;
      this.lastByCode.clear();
      this.queue = [];
    }
    for (const e of events) {
      this.push(e.code, e.media_time, { observed: e.observed, expected: formatExpected(e), rep_index: e.rep_index });
    }
    this.observe(t, quality);
    return this.pop(t);
  }

  private push(code: string, t: number, extra: Partial<Message>): void {
    const tpl = catalog.templates[code];
    if (!tpl || this.queue.some((q) => q.message.code === code)) return;
    this.queue.push({
      seq: ++this.seq,
      message: {
        code, title: tpl.title, text: tpl.text, priority: tpl.priority, t, detail: [], observed: null, expected: null,
        rep_index: null, ...extra,
      },
    });
    this.queue.sort((a, b) => b.message.priority - a.message.priority || a.seq - b.seq);
  }

  private observe(t: number, quality: Quality): void {
    if (quality.status !== this.status || t < this.statusSince) {
      this.status = quality.status;
      this.statusSince = t;
      this.reported = false;
    }
    if (this.status === "ok" || this.reported || t - this.statusSince < OBSERVATION_DELAY_S) return;
    this.reported = true;
    this.push(catalog.status_codes[this.status]!, t, { detail: quality.detail });
  }

  private pop(t: number): Message[] {
    if (this.lastShown !== null && t - this.lastShown < this.minIntervalS) return [];
    while (this.queue.length) {
      const { message } = this.queue.shift()!;
      if (t - message.t > TTL_S) continue;
      const last = this.lastByCode.get(message.code);
      if (last !== undefined && t - last < this.repeatS) continue;
      this.lastShown = t;
      this.lastByCode.set(message.code, t);
      return [message];
    }
    return [];
  }
}
