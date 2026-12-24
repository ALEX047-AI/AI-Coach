/**
 * Веб-ядро обязано считать так же, как ядро на Python.
 * Эталоны: python scripts/export_web.py --golden ПАПКА, путь передаётся в AI_COACH_GOLDEN.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { getExercise } from "../src/core/catalog";
import { get } from "../src/core/measure";
import { decode, type PoseSequence } from "../src/core/pose";
import { AnalysisSession } from "../src/core/session";

const folder = process.env.AI_COACH_GOLDEN ?? resolve(import.meta.dirname, "golden");
const files = existsSync(folder) ? readdirSync(folder).filter((f) => f.endsWith(".json")) : [];

interface Golden {
  input: PoseSequence;
  expected: {
    exercise_id: string;
    frames_usable: number;
    duration: number;
    hold_seconds: number;
    status: Record<string, number>;
    reps: object[];
    events: object[];
    messages: [string, number, string, string | null][];
    trace: (number | null)[];
  };
}

/** Числа сравниваются с допуском 1e-6: последние разряды double в двух языках различаются. */
function close(actual: unknown, expected: unknown, path = ""): void {
  if (typeof expected === "number" && typeof actual === "number") {
    if (Math.abs(actual - expected) > 1e-6) throw new Error(`${path}: ${actual} вместо ${expected}`);
  } else if (expected && typeof expected === "object") {
    if (!actual || typeof actual !== "object") throw new Error(`${path}: ${String(actual)}`);
    expect(Object.keys(actual).sort(), path).toEqual(Object.keys(expected).sort());
    for (const [k, v] of Object.entries(expected)) close((actual as Record<string, unknown>)[k], v, `${path}.${k}`);
  } else expect(actual, path).toEqual(expected);
}

describe("совпадение с ядром на Python", () => {
  it("эталоны созданы", () => expect(files.length).toBeGreaterThan(150));

  it.each(files)("%s", (file) => {
    const { input, expected } = JSON.parse(readFileSync(join(folder, file), "utf-8")) as Golden;
    const session = new AnalysisSession(getExercise(expected.exercise_id));
    const status: Record<string, number> = {};
    const messages: unknown[] = [];
    decode(input).forEach((pose, i) => {
      const f = session.process(pose);
      status[f.quality.status] = (status[f.quality.status] ?? 0) + 1;
      for (const m of f.messages) {
        messages.push([m.code, m.t, m.detail.length ? `${m.text} (${m.detail.join(", ")})` : m.text, m.expected]);
      }
      close(get(f.sample, session.exercise.primary), expected.trace[i], `trace[${i}]`);
    });
    session.finish();
    close(status, expected.status, "status");
    close(session.engine.reps, expected.reps, "reps");
    close(session.engine.events, expected.events, "events");
    close(messages, expected.messages, "messages");
    close(
      [session.framesUsable, session.duration, session.engine.holdSeconds],
      [expected.frames_usable, expected.duration, expected.hold_seconds],
      "totals",
    );
  });
});
