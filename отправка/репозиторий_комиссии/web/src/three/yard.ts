/** Сцена полигона: выбор и перетаскивание снарядов, просмотр трассы, спортсмен на маршруте. */
import { type Object3D, Plane, Raycaster, Vector2, Vector3 } from "three";
import { type Course, LIMITS, type Route, route as makeRoute } from "../app/course";
import { Arena } from "./arena";
import { Body, loadBody } from "./body";
import { type Shot, shotAt } from "./passes";
import { Viewer } from "./viewer";

export interface YardEvents {
  onSelect?: (id: string | null) => void;
  /** Снаряд тянут по площадке; done — палец отпущен. */
  onMove?: (id: string, x: number, z: number, done: boolean) => void;
  onTime?: (t: number, total: number) => void;
}

export class Yard {
  readonly viewer: Viewer;
  private readonly arena: Arena;
  private course!: Course;
  private route!: Route;
  private body: Body | null = null;
  private time = 0;
  private following = true;
  playing = false;
  /** Прохождение ведёт тренировка: каждый кадр она сообщает, где спортсмен. */
  drive: (() => Shot) | null = null;
  private drag: { id: string; dx: number; dz: number; moved: boolean; x: number; y: number } | null = null;
  private readonly ray = new Raycaster();
  private readonly ground = new Plane(new Vector3(0, 1, 0), 0);
  private top = false;

  constructor(readonly canvas: HTMLCanvasElement, private readonly events: YardEvents = {}) {
    this.viewer = new Viewer(canvas, { background: "#0b0c12", floor: false, shift: (_, h) => (events.onSelect ? [0, -26] : this.drive ? [0, -h * 0.1] : [0, 0]), tick: (_, delta) => this.tick(delta) });
    const c = this.viewer.controls;
    c.enablePan = true;
    c.maxDistance = 140;
    c.minDistance = 2;
    c.maxPolarAngle = Math.PI * 0.49;
    this.arena = new Arena(this.viewer);
    if (events.onSelect) {
      canvas.addEventListener("pointerdown", this.press, true);
      canvas.addEventListener("pointermove", this.move);
      canvas.addEventListener("pointerup", this.release);
      canvas.addEventListener("pointercancel", this.release);
    }
    void loadBody().then((g) => {
      if (this.gone) return;
      this.body = new Body(g, { base: "#d7b59a", wear: "#262a3c", shirt: "#c8ff4d" });
      this.body.root.visible = Boolean(this.place(1));
      this.viewer.scene.add(this.body.root);
    }).catch((e: unknown) => console.warn(e));
  }
  private gone = false;

  show(course: Course, options: { selected?: string | null; broken?: Set<string>; path?: boolean } = {}): void {
    const first = !this.course;
    const resized = first || this.course.width !== course.width || this.course.length !== course.length;
    this.course = course;
    this.route = makeRoute(course);
    this.arena.show(course, options);
    if (resized) this.overview(first);
    if (!this.playing && !this.drive) this.place(1);
  }

  /** Вид на всю площадку. */
  overview(now = false): void {
    const { width, length } = this.course;
    const box = this.canvas.parentElement!.getBoundingClientRect();
    const aspect = Math.min(1.8, box.width / Math.max(1, box.height));
    // Длинная сторона ложится вдоль экрана.
    const reach = Math.max(length / Math.max(0.8, aspect), width) * 0.5 + 1;
    const far = reach / Math.tan((this.viewer.camera.fov * Math.PI) / 360) + (aspect < 1 ? length * 0.7 : 0);
    const position = this.top ? new Vector3(-0.001, far * 1.08 + 1, 0) : new Vector3(far * 0.6, far * 0.5, far * 0.26);
    const target = new Vector3(0, 0, 0);
    this.viewer.setHome(position.clone(), target.clone());
    if (now) {
      this.viewer.camera.position.copy(position);
      this.viewer.controls.target.copy(target);
    } else this.viewer.fly(position, target);
  }

  setTop(on: boolean): void {
    this.top = on;
    this.overview();
  }

  get isTop(): boolean {
    return this.top;
  }

  focus(id: string): void {
    const i = this.course.items.find((x) => x.id === id);
    if (!i || this.top) return;
    const size = Math.max(i.w, i.h, i.d);
    const d = this.viewer.camera.position.clone().sub(this.viewer.controls.target).setLength(size * 2 + 5);
    const at = new Vector3(i.x, i.h / 2, i.z);
    this.viewer.fly(d.add(at), at);
  }

  /** Передаёт управление тренировке: под счётчик внизу освобождается место. */
  steer(drive: () => Shot): void {
    this.drive = drive;
    this.viewer.resize();
  }

  /** Просмотр трассы без камеры. */
  play(on: boolean, follow = true): void {
    this.playing = on;
    this.following = follow;
    if (on && this.time >= this.route.seconds) this.time = 0;
    if (!on) this.overview();
  }
  seek(t: number): void {
    this.time = t;
    this.place(1);
  }
  get total(): number {
    return this.route.seconds;
  }

  private shot(): Shot {
    return this.drive ? this.drive() : shotAt(this.course, this.route, this.time);
  }

  private place(sharp: number): Shot | null {
    if (!this.body || !this.course) return null;
    const s = this.shot();
    this.body.pose(s.joints);
    const root = this.body.root;
    root.visible = true;
    root.position.lerp(s.position, Math.min(1, sharp * 3));
    root.rotation.y += Math.atan2(Math.sin(s.heading - root.rotation.y), Math.cos(s.heading - root.rotation.y)) * sharp;
    return s;
  }

  private tick(delta: number): void {
    if (this.playing && !this.drive) {
      this.time = Math.min(this.route.seconds + 2.5, this.time + delta);
      this.events.onTime?.(Math.min(this.time, this.route.seconds), this.route.seconds);
    }
    if (!this.playing && !this.drive) return;
    const s = this.place(Math.min(1, delta * 9));
    if (!s || !this.following) return;
    // Камера идёт рядом: чуть сбоку и сзади, на станции — спереди.
    const back = s.station ? new Vector3(1.9, 1.05, 2.6) : new Vector3(2.5, 1.5, -3.1);
    const turn = this.body!.root.rotation.y;
    const eye = back.applyAxisAngle(new Vector3(0, 1, 0), turn).add(this.body!.root.position);
    const look = this.body!.root.position.clone().add(new Vector3(0, 0.85, 0));
    const k = 1 - Math.exp(-delta * 2.6);
    this.viewer.camera.position.lerp(eye, k);
    this.viewer.controls.target.lerp(look, 1 - Math.exp(-delta * 5));
  }

  private floor(e: PointerEvent): Vector3 | null {
    const box = this.canvas.getBoundingClientRect();
    this.ray.setFromCamera(new Vector2(((e.clientX - box.left) / box.width) * 2 - 1, 1 - ((e.clientY - box.top) / box.height) * 2), this.viewer.camera);
    return this.ray.ray.intersectPlane(this.ground, new Vector3());
  }

  private readonly press = (e: PointerEvent): void => {
    if (this.playing || e.button) return;
    const hit = this.viewer.pick(e.clientX, e.clientY, [this.arena.items])[0];
    let o: Object3D | null = hit?.object ?? null;
    while (o && o.parent !== this.arena.items) o = o.parent;
    this.pressed = [e.clientX, e.clientY, o?.name ?? null];
    const item = o && this.course.items.find((i) => i.id === o!.name);
    const at = this.floor(e);
    if (!item || !at) return;
    this.viewer.controls.enabled = false;
    this.canvas.setPointerCapture(e.pointerId);
    this.drag = { id: item.id, dx: item.x - at.x, dz: item.z - at.z, moved: false, x: e.clientX, y: e.clientY };
    this.events.onSelect?.(item.id);
  };
  private pressed: [number, number, string | null] | null = null;

  private readonly move = (e: PointerEvent): void => {
    const d = this.drag;
    if (!d || (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 5)) return;
    d.moved = true;
    const at = this.floor(e);
    if (at && Math.abs(at.x) < LIMITS.width[1] && Math.abs(at.z) < LIMITS.length[1]) this.events.onMove?.(d.id, at.x + d.dx, at.z + d.dz, false);
  };

  private readonly release = (e: PointerEvent): void => {
    const d = this.drag;
    this.drag = null;
    this.viewer.controls.enabled = true;
    if (d?.moved) {
      const i = this.course.items.find((x) => x.id === d.id);
      if (i) this.events.onMove?.(d.id, i.x, i.z, true);
    } else if (this.pressed && !this.pressed[2] && Math.hypot(e.clientX - this.pressed[0], e.clientY - this.pressed[1]) < 5) this.events.onSelect?.(null);
    this.pressed = null;
  };

  dispose(): void {
    this.gone = true;
    this.canvas.removeEventListener("pointerdown", this.press, true);
    this.canvas.removeEventListener("pointermove", this.move);
    this.canvas.removeEventListener("pointerup", this.release);
    this.canvas.removeEventListener("pointercancel", this.release);
    this.body?.dispose();
    this.arena.dispose();
    this.viewer.dispose();
  }
}
