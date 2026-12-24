import { readFileSync } from "node:fs";
import { join } from "node:path";
import { decodeBody } from "../src/three/body";
import { describe, expect, it } from "vitest";
import { catalog, getExercise } from "../src/core/catalog";
import { AnalysisSession } from "../src/core/session";
import { MOVES, moveAt } from "../src/three/moves";
import { project } from "../src/three/project";
import { BODY, type JointName, LENGTH, retarget } from "../src/three/rig";

const REPS = 4;

describe("движения трёхмерной фигуры", () => {
  it("есть для каждого упражнения", () => expect(Object.keys(MOVES).sort()).toEqual(catalog.exercises.map((e) => e.id).sort()));

  for (const id of Object.keys(MOVES)) {
    it(`${id}: счётчик засчитывает каждое повторение и не видит отклонений`, () => {
      const s = new AnalysisSession(getExercise(id));
      const m = MOVES[id]!;
      const seen = new Map<string, number>();
      for (let t = 0; t < m.period * (REPS + 0.1); t += 1 / 30) {
        const q = s.process(project(moveAt(id, t).joints, m.view, t)).quality;
        seen.set(q.status, (seen.get(q.status) ?? 0) + 1);
      }
      s.finish();
      if (m.hold) expect(s.engine.holdSeconds).toBeGreaterThan(m.period * REPS * 0.85);
      else expect([s.engine.completed, s.engine.incomplete, Object.fromEntries(seen)]).toEqual([REPS, 0, { ok: expect.any(Number) }]);
      expect(s.engine.events.filter((e) => e.category === "deviation").map((e) => e.code)).toEqual([]);
    });

    it(`${id}: кости сохраняют длину, повороты конечны, ничего не уходит под пол`, () => {
      const m = MOVES[id]!;
      for (let t = 0; t < m.period * 2; t += 0.11) {
        const { joints } = moveAt(id, t);
        for (const [a, b, l] of [["hip", "knee", LENGTH.thigh], ["knee", "ankle", LENGTH.shin], ["shoulder", "elbow", LENGTH.upperarm], ["elbow", "wrist", LENGTH.forearm]] as const) {
          for (const s of ["l", "r"]) expect(joints[`${a}_${s}` as JointName].distanceTo(joints[`${b}_${s}` as JointName])).toBeCloseTo(l, 2);
        }
        for (const p of Object.values(joints)) expect(p.y).toBeGreaterThan(-0.02);
        for (const { position, rotation } of retarget(joints).values()) expect([...position.toArray(), ...rotation.toArray()].every(Number.isFinite)).toBe(true);
      }
    });
  }
});

it("файл фигуры: части замкнуты и помещаются в набор цветов, целой фигуре хватает наружных треугольников", () => {
  const file = readFileSync(join(import.meta.dirname, "../public/body.bin"));
  const g = decodeBody(file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength) as ArrayBuffer);
  const piece = g.getAttribute("piece");
  expect(new Set(piece.array).size).toBe(BODY.pieces.length);
  expect(BODY.pieces.length).toBeLessThanOrEqual(40);
  const index = g.index!;
  expect(g.userData.outer).toBeLessThan(index.count / 2);
  let mixed = 0;
  for (let i = 0; i < index.count; i += 3) if (piece.getX(index.getX(i)) !== piece.getX(index.getX(i + 1)) || piece.getX(index.getX(i)) !== piece.getX(index.getX(i + 2))) mixed++;
  expect(mixed).toBe(0);
  expect(Array.from(g.getAttribute("position").array).every(Number.isFinite)).toBe(true);
});
