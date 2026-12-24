import { expect, test } from "vitest";
import { check, emptyCourse, kindOf, KINDS, type KindId, local, makeItem, overlap, PRESETS, route, stations, validCourse } from "../src/app/course";
import { MOVES } from "../src/three/moves";
import { shotAt } from "../src/three/passes";

const errors = (c: Parameters<typeof check>[0]) => check(c).filter((p) => p.level === "error").map((p) => `${p.text} ${p.items}`);

test.each(PRESETS.map((p) => [p.course.title, p.course] as const))("готовая трасса «%s» проходит собственную проверку", (_, course) => {
  expect(validCourse(course)).toBe(true);
  expect(check(course)).toEqual(check(course).filter((p) => p.text.startsWith("Часть упражнений")));
  const r = route(course);
  expect(r.legs.filter((l) => l.type === "station")).toHaveLength(stations(course).length * course.laps);
  // Маршрут непрерывен: каждый участок начинается там, где закончился прошлый.
  let here = null as { x: number; z: number } | null;
  let at = 0;
  for (const l of r.legs) {
    const [from, to] = l.type === "station" ? [l.spot, l.spot] : [l.from, l.to];
    if (here) expect(Math.hypot(from.x - here.x, from.z - here.z)).toBeLessThan(0.051);
    expect(l.at).toBeCloseTo(at);
    [here, at] = [to, at + l.seconds];
  }
  expect(r.seconds).toBeCloseTo(at);
});

test("у каждого снаряда обычный размер внутри границ, упражнение известно и показывается в 3D", () => {
  for (const id of Object.keys(KINDS) as KindId[]) {
    const k = kindOf(id);
    for (const [a, b, v] of Object.values(k.size)) expect(v >= a && v <= b, id).toBe(true);
    if (k.exercise) expect(MOVES[k.exercise], id).toBeDefined();
    expect(validCourse({ ...emptyCourse("x"), items: [makeItem(id, 0, 0)] }), id).toBe(true);
  }
});

test("пересечение учитывает поворот", () => {
  const a = makeItem("beam", 0, 0, 0);
  expect(overlap(a, makeItem("beam", 1, 0, 0))).toBe(false);
  expect(overlap(a, makeItem("beam", 1, 0, 90))).toBe(true);
  expect(local(makeItem("box", 1, 2, 90), 3)).toEqual({ x: 4, z: expect.closeTo(2) });
});

test("ошибки расстановки названы, путь короче при обходе без кругов", () => {
  const c = emptyCourse("x");
  expect(errors(c)).toEqual(["Ни на одном снаряде нет упражнения: камере нечего считать. "]);
  c.items.splice(1, 0, makeItem("box", 5.9, 0), makeItem("box", 5.8, 0.2));
  expect(errors(c)).toHaveLength(3);
  c.items[1]!.x = 0;
  c.items[2] = makeItem("mat", 0, 4);
  expect(errors(c)).toEqual([]);
  const one = route(c).distance;
  expect(one).toBeCloseTo(20, 0);
  expect(route({ ...c, laps: 2 }).distance).toBeCloseTo(60, 0);
});

test("чужой файл с недопустимыми значениями не принимается", () => {
  const good = PRESETS[1]!.course;
  const broken: [string, unknown][] = [["width", 1000], ["laps", 1.5], ["surface", "lava"], ["title", " "], ["id", "../x"], ["light", "constructor"], ["speed", Number.NaN], ["items", null]];
  for (const [key, value] of broken) expect(validCourse({ ...good, [key]: value } as never), key).toBe(false);
  for (const change of [{ kind: "toString" }, { h: 9 }, { color: "red" }, { exercise: "evil" }, { goal: -1 }, { x: "1" }]) {
    expect(validCourse({ ...good, items: [{ ...good.items[1]!, ...change } as never] }), JSON.stringify(change)).toBe(false);
  }
});

test("спортсмен проходит каждую трассу без разрывов, скачков и провалов под площадку", () => {
  const bad: string[] = [];
  for (const { course } of PRESETS) {
    const r = route({ ...course, laps: 1 });
    let last = shotAt(course, r, 0);
    for (let t = 0.03; t < r.seconds; t += 0.03) {
      const s = shotAt(course, r, t);
      const where = `${course.title} ${t.toFixed(2)} ${r.legs[s.leg]!.type}`;
      if (Math.hypot(s.position.x - last.position.x, s.position.z - last.position.z) > course.speed * 0.09 + 0.02) bad.push(`${where}: скачок`);
      if (Math.abs(s.position.y - last.position.y) > 0.25) bad.push(`${where}: скачок высоты ${s.position.y - last.position.y}`);
      for (const [name, p] of Object.entries(s.joints)) if (!(p.y + s.position.y > -0.03 && Number.isFinite(p.x + p.z))) bad.push(`${where}: ${name} ${p.y}`);
      last = s;
    }
  }
  expect(bad.slice(0, 20)).toEqual([]);
}, 20_000);
