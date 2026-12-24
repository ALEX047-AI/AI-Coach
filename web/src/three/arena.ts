/** Площадка полигона: покрытие, разметка, ограда, свет и маршрут. */
import {
  BufferGeometry, CatmullRomCurve3, CircleGeometry, Color, ConeGeometry, CylinderGeometry, DoubleSide, Float32BufferAttribute, Fog, Group, InstancedMesh, Matrix4, Mesh, MeshBasicMaterial, MeshStandardMaterial, PlaneGeometry, PointLight, RingGeometry, SphereGeometry, SpotLight, Vector3,
} from "three";
import { type Course, route as makeRoute, type Spot } from "../app/course";
import { buildItem, drawn, drop } from "./gear";
import type { Viewer } from "./viewer";

const LIGHT = {
  day: { sky: "#a9c8ea", ground: "#8fae7e", sun: "#fff3da", power: 3.1, fill: 2.1, up: "#dfeaff", low: "#6f7f62", at: [9, 15, 7] },
  evening: { sky: "#4a5880", ground: "#3f4a63", sun: "#ffb27a", power: 4.4, fill: 2.3, up: "#b9c6ff", low: "#6a6470", at: [-13, 8, 9] },
  night: { sky: "#0a0c16", ground: "#0d0f1a", sun: "#9db4ff", power: 0.9, fill: 0.75, up: "#6f7cc9", low: "#14151f", at: [8, 14, -8] },
  hall: { sky: "#1a1c28", ground: "#1d1f2b", sun: "#ffffff", power: 2.3, fill: 1.9, up: "#e4e7ff", low: "#3b3a44", at: [4, 13, 6] },
} as const;

const noise = (c: CanvasRenderingContext2D, n: number, base: string, dots: [string, number, number][]): void => {
  c.fillStyle = base;
  c.fillRect(0, 0, n, n);
  let seed = 7;
  const random = (): number => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (const [color, amount, size] of dots) {
    c.fillStyle = color;
    for (let i = 0; i < amount; i++) c.fillRect(random() * n, random() * n, size * (0.5 + random()), size * (0.5 + random()));
  }
};
const SURFACE: Record<Course["surface"], (c: CanvasRenderingContext2D, n: number) => void> = {
  rubber: (c, n) => noise(c, n, "#4a4f6b", [["#5b617f", 2600, 2.4], ["#3a3e56", 2600, 2.4], ["#8d93b8", 240, 1.8]]),
  grass: (c, n) => noise(c, n, "#4c7a3f", [["#5d8f4b", 5200, 2.6], ["#3c6533", 5200, 2.6], ["#7eae5f", 700, 2]]),
  sand: (c, n) => noise(c, n, "#c9ab7c", [["#d8bd91", 3600, 2.4], ["#b3946a", 3600, 2.4]]),
  asphalt: (c, n) => noise(c, n, "#3b3d45", [["#4b4e58", 3600, 2.2], ["#2c2e35", 3600, 2.2], ["#7b7f8c", 260, 1.6]]),
  wood: (c, n) => {
    const rows = 8;
    for (let r = 0; r < rows; r++) for (let k = -1; k < 3; k++) {
      const x = (k + (r % 2) * 0.5) * (n / 2);
      c.fillStyle = ["#b98a58", "#c39563", "#ad7f4f", "#bd8f5e"][(r * 3 + k + 4) % 4]!;
      c.fillRect(x, (r * n) / rows, n / 2 - 1.5, n / rows - 1.5);
    }
    c.fillStyle = "rgba(60,35,15,0.08)";
    for (let i = 0; i < 90; i++) c.fillRect((i * 97) % n, (i * 53) % n, 60, 1);
  },
};

export class Arena {
  readonly items = new Group();
  private readonly ground = new Group();
  private readonly path = new Group();
  private readonly mark: Mesh;
  private shown = new Map<string, { group: Group; key: string }>();
  private surfaceKey = "";
  private pathKey = "";

  constructor(private readonly viewer: Viewer) {
    this.mark = new Mesh(new RingGeometry(0.94, 1, 64), new MeshBasicMaterial({ color: "#A78BFF", transparent: true, opacity: 0.95, side: DoubleSide, depthTest: false }));
    this.mark.rotation.x = -Math.PI / 2;
    this.mark.visible = false;
    this.mark.renderOrder = 5;
    viewer.scene.add(this.ground, this.path, this.items, this.mark);
  }

  /** Приводит сцену к описанию. Перестраивается только изменившееся. */
  show(c: Course, options: { path?: boolean; broken?: Set<string>; selected?: string | null } = {}): void {
    const key = [c.width, c.length, c.surface, c.light, c.fence].join();
    if (key !== this.surfaceKey) {
      this.surfaceKey = key;
      this.surround(c);
    }
    const alive = new Set(c.items.map((i) => i.id));
    for (const [id, { group }] of this.shown) if (!alive.has(id)) {
      drop(group);
      this.shown.delete(id);
    }
    for (const i of c.items) {
      const shape = [i.kind, i.w, i.h, i.d, i.count, i.color].join();
      const known = this.shown.get(i.id);
      if (known?.key === shape) {
        known.group.position.set(i.x, 0, i.z);
        known.group.rotation.y = (i.turn * Math.PI) / 180;
      } else {
        if (known) drop(known.group);
        const group = buildItem(i);
        this.shown.set(i.id, { group, key: shape });
        this.items.add(group);
      }
    }
    const lines = options.path === false ? "" : JSON.stringify([c.items.map((i) => [i.kind, i.x, i.z, i.turn, i.d, i.w, i.count]), c.speed]);
    if (lines !== this.pathKey) {
      this.pathKey = lines;
      this.drawPath(lines ? c : null);
    }
    const chosen = c.items.find((i) => i.id === options.selected);
    this.mark.visible = Boolean(chosen);
    if (chosen) {
      const r = Math.hypot(chosen.w, chosen.d) / 2 + 0.25;
      this.mark.position.set(chosen.x, 0.03, chosen.z);
      this.mark.scale.setScalar(r);
      (this.mark.material as MeshBasicMaterial).color.set(options.broken?.has(chosen.id) ? "#FF5C5C" : "#A78BFF");
    }
  }

  group(id: string): Group | undefined {
    return this.shown.get(id)?.group;
  }

  private surround(c: Course): void {
    for (const o of [...this.ground.children]) drop(o);
    const look = LIGHT[c.light];
    const { scene, sun, sky, rim } = this.viewer;
    scene.background = new Color(look.sky);
    const size = Math.hypot(c.width, c.length);
    scene.fog = new Fog(look.sky, size * 1.1 + 10, size * 2.4 + 60);
    sun.color.set(look.sun);
    sun.intensity = look.power;
    sun.position.set(look.at[0], look.at[1], look.at[2]).multiplyScalar(size / 22 + 0.4);
    const reach = size / 2 + 2;
    Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 1, far: sun.position.length() + size });
    sun.shadow.camera.updateProjectionMatrix();
    sun.shadow.bias = -0.0008;
    sun.shadow.normalBias = 0.03;
    sky.intensity = look.fill;
    sky.color.set(look.up);
    sky.groundColor.set(look.low);
    rim.intensity = c.light === "day" ? 0.4 : 1.1;

    const flat = (w: number, d: number, material: MeshStandardMaterial | MeshBasicMaterial, x = 0, y = 0, z = 0): Mesh => {
      const m = new Mesh(new PlaneGeometry(w, d), material);
      m.rotation.x = -Math.PI / 2;
      m.position.set(x, y, z);
      m.receiveShadow = true;
      return m;
    };
    const around = new Mesh(new CircleGeometry(size * 3 + 60, 64), new MeshStandardMaterial({ color: look.ground, roughness: 1 }));
    around.rotation.x = -Math.PI / 2;
    around.position.y = -0.04;
    around.receiveShadow = true;
    const map = drawn(`surface-${c.surface}`, 512, SURFACE[c.surface]).clone();
    map.repeat.set(c.width / 2, c.length / 2);
    map.needsUpdate = true;
    const floor = flat(c.width, c.length, new MeshStandardMaterial({ map, roughness: c.surface === "wood" ? 0.45 : 0.92 }));
    this.ground.add(around, floor);
    const paint = new MeshBasicMaterial({ color: c.surface === "sand" ? "#7b5d33" : "#f4f5fa", transparent: true, opacity: 0.75 });
    const [w, l, e] = [c.width - 0.3, c.length - 0.3, 0.06];
    for (const s of [-1, 1]) this.ground.add(flat(e, l, paint, (s * w) / 2, 0.004), flat(w, e, paint, 0, 0.004, (s * l) / 2));
    // Метки через пять метров: по ним видно настоящий размер площадки.
    for (let z = -Math.floor(c.length / 10) * 5; z <= c.length / 2 - 0.5; z += 5) for (const s of [-1, 1]) this.ground.add(flat(0.5, 0.05, paint, s * (w / 2 - 0.25), 0.005, z));
    if (c.light === "hall") this.hall(c);
    else {
      if (c.fence) this.fence(c);
      this.trees(size, c.light);
    }
    if (c.light === "night") this.lamps(c);
  }

  private fence(c: Course): void {
    const [w, l] = [c.width / 2 + 0.6, c.length / 2 + 0.6];
    const spots: [number, number][] = [];
    const step = 2;
    for (let x = -w; x < w - 0.01; x += (2 * w) / Math.round((2 * w) / step)) spots.push([x, -l], [x + (2 * w) / Math.round((2 * w) / step), l]);
    for (let z = -l; z < l - 0.01; z += (2 * l) / Math.round((2 * l) / step)) spots.push([-w, z + (2 * l) / Math.round((2 * l) / step)], [w, z]);
    const post = new InstancedMesh(new CylinderGeometry(0.03, 0.03, 1.1, 10), new MeshStandardMaterial({ color: "#2a2d3c", roughness: 0.5, metalness: 0.4 }), spots.length);
    spots.forEach(([x, z], n) => post.setMatrixAt(n, new Matrix4().makeTranslation(x, 0.55, z)));
    post.castShadow = true;
    this.ground.add(post);
    const rail = new MeshStandardMaterial({ color: "#C8FF4D", roughness: 0.5 });
    for (const y of [0.55, 1.08]) for (const s of [-1, 1]) {
      const a = new Mesh(new CylinderGeometry(0.018, 0.018, 2 * w, 8), y > 1 ? rail : (post.material as MeshStandardMaterial).clone());
      a.rotation.z = Math.PI / 2;
      a.position.set(0, y, s * l);
      const b = new Mesh(new CylinderGeometry(0.018, 0.018, 2 * l, 8), a.material);
      b.rotation.x = Math.PI / 2;
      b.position.set(s * w, y, 0);
      this.ground.add(a, b);
    }
  }

  private trees(size: number, light: Course["light"]): void {
    const spots: Vector3[] = [];
    for (let n = 0; n < 46; n++) {
      const a = n * 2.399;
      const r = size * 0.62 + 6 + ((n * 37) % 23) * 0.9;
      spots.push(new Vector3(Math.sin(a) * r, 0.75 + ((n * 13) % 10) / 14, Math.cos(a) * r));
    }
    const dim = light === "day" ? 1 : light === "evening" ? 0.75 : 0.3;
    const crown = new InstancedMesh(new ConeGeometry(1.25, 3.6, 9), new MeshStandardMaterial({ color: "#ffffff", roughness: 0.95, flatShading: true }), spots.length);
    const trunk = new InstancedMesh(new CylinderGeometry(0.13, 0.18, 1.1, 7), new MeshStandardMaterial({ color: new Color("#6d4d36").multiplyScalar(dim), roughness: 1 }), spots.length);
    spots.forEach((p, n) => {
      const s = p.y;
      crown.setMatrixAt(n, new Matrix4().makeScale(s, s * 1.15, s).setPosition(p.x, s * 2.9, p.z));
      crown.setColorAt(n, new Color(["#4f8a55", "#5d9a5b", "#44795a"][n % 3]!).multiplyScalar(dim));
      trunk.setMatrixAt(n, new Matrix4().makeScale(s, s, s).setPosition(p.x, s * 0.5, p.z));
    });
    this.ground.add(crown, trunk);
  }

  private lamps(c: Course): void {
    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]] as const) {
      const [x, z] = [sx * (c.width / 2 + 1.6), sz * (c.length / 2 + 1)];
      const mast = new Mesh(new CylinderGeometry(0.06, 0.1, 7, 12), new MeshStandardMaterial({ color: "#3a3e52", roughness: 0.5 }));
      mast.position.set(x, 3.5, z);
      const lamp = new Mesh(new SphereGeometry(0.22, 18, 12), new MeshBasicMaterial({ color: "#fff6dd" }));
      lamp.position.set(x, 7, z);
      const beam = new SpotLight("#ffedc4", 420, 0, 0.95, 0.7, 1.75);
      beam.position.set(x, 7, z);
      beam.target.position.set(sx * c.width * 0.12, 0, sz * c.length * 0.16);
      this.ground.add(mast, lamp, beam, beam.target);
    }
  }

  private hall(c: Course): void {
    const [w, l, h] = [c.width + 5, c.length + 5, 5.2];
    const wall = new MeshStandardMaterial({ color: "#41465f", roughness: 0.95 });
    const under = new Mesh(new PlaneGeometry(w, l), new MeshStandardMaterial({ color: "#2b2e3f", roughness: 0.9 }));
    under.rotation.x = -Math.PI / 2;
    under.position.y = -0.02;
    under.receiveShadow = true;
    this.ground.add(under);
    // Стены видны только изнутри: камера снаружи смотрит сквозь ближнюю.
    for (const [x, z, turn, size] of [[0, -l / 2, 0, w], [0, l / 2, Math.PI, w], [-w / 2, 0, Math.PI / 2, l], [w / 2, 0, -Math.PI / 2, l]] as const) {
      const m = new Mesh(new PlaneGeometry(size, h), wall);
      m.position.set(x, h / 2, z);
      m.rotation.y = turn;
      m.receiveShadow = true;
      const strip = new Mesh(new PlaneGeometry(size, 0.12), new MeshBasicMaterial({ color: "#C8FF4D" }));
      strip.position.set(x * 0.998, 1.15, z * 0.998);
      strip.rotation.y = turn;
      this.ground.add(m, strip);
    }
    const lamp = new PointLight("#fff", 60, 0, 1.8);
    lamp.position.set(0, h - 0.6, 0);
    this.ground.add(lamp);
  }

  private drawPath(c: Course | null): void {
    for (const o of [...this.path.children]) drop(o);
    if (!c) return;
    const spots: Spot[] = [];
    for (const l of makeRoute({ ...c, laps: 1 }).legs) {
      if (l.type === "station") continue;
      for (const p of [l.from, l.to]) if (!spots.length || Math.hypot(p.x - spots.at(-1)!.x, p.z - spots.at(-1)!.z) > 0.05) spots.push(p);
    }
    if (spots.length < 2) return;
    // Стрелки вдоль пути.
    const curve = new CatmullRomCurve3(spots.map((p) => new Vector3(p.x, 0.022, p.z)), false, "catmullrom", 0.02);
    const n = Math.min(400, Math.max(2, Math.floor(curve.getLength() / 0.55)));
    const arrow = new BufferGeometry();
    arrow.setAttribute("position", new Float32BufferAttribute([-0.11, 0, -0.09, 0, 0, 0.03, 0, 0, 0.13, -0.11, 0, -0.09, 0, 0, 0.13, -0.11, 0, 0.01, 0.11, 0, -0.09, 0, 0, 0.13, 0, 0, 0.03, 0.11, 0, -0.09, 0.11, 0, 0.01, 0, 0, 0.13], 3));
    const arrows = new InstancedMesh(arrow, new MeshBasicMaterial({ color: "#C8FF4D", transparent: true, opacity: 0.85, side: DoubleSide, depthWrite: false }), n);
    const matrix = new Matrix4();
    for (let i = 0; i < n; i++) {
      const u = (i + 0.5) / n;
      const [p, d] = [curve.getPointAt(u), curve.getTangentAt(u)];
      arrows.setMatrixAt(i, matrix.makeRotationY(Math.atan2(d.x, d.z)).setPosition(p));
    }
    this.path.add(arrows);
  }

  dispose(): void {
    for (const o of [this.ground, this.path, this.items, this.mark]) drop(o);
  }
}
