/** Трёхмерная фигура в карточке: движение, разборка на мышцы, выбор части, поза с камеры. */
import { Vector3 } from "three";
import { MUSCLES } from "../app/muscles";
import { Body, loadBody } from "./body";
import { idle, moveAt, MOVES } from "./moves";
import { BODY, type Joints } from "./rig";
import { Viewer, type ViewerOptions } from "./viewer";

export interface StudioState {
  exercise: string | null;
  playing: boolean;
  speed: number;
  /** 0 — целая фигура, 1 — разобрана. */
  apart: number;
  /** Цвет и сила подсветки области. */
  colors: Record<string, { color: string; glow: number }>;
  selected: string | null;
  /** Медленное вращение без участия человека. */
  spin: boolean;
}

export interface StudioOptions extends Partial<StudioState> {
  zoom?: boolean;
  shift?: ViewerOptions["shift"];
  skin?: string;
  dressed?: boolean;
  /** Вызывается каждый кадр с позой и местом подписей. */
  onFrame?: (joints: Joints, k: number, studio: Studio) => void;
  onPick?: (region: string | null) => void;
}

const LYING = new Set(["push_up", "plank", "glute_bridge"]);

export class Studio {
  readonly viewer: Viewer;
  state: StudioState;
  time = 0;
  /** Поза, пришедшая с камеры. Пока её нет, показывается движение. */
  pose: Joints | null = null;
  private apart = 0;
  private down: [number, number] | null = null;

  private constructor(readonly canvas: HTMLCanvasElement, readonly body: Body, private readonly options: StudioOptions) {
    this.state = { exercise: null, playing: true, speed: 1, apart: 0, colors: {}, selected: null, spin: false, ...options };
    this.viewer = new Viewer(canvas, { zoom: options.zoom ?? true, shift: options.shift, tick: (_, delta) => this.tick(delta) });
    this.viewer.scene.add(body.root);
    canvas.addEventListener("pointerdown", this.press);
    canvas.addEventListener("pointerup", this.release);
    this.frame(true);
    this.set({});
  }

  static async create(canvas: HTMLCanvasElement, options: StudioOptions = {}): Promise<Studio> {
    const dressed = options.dressed ?? true;
    const body = new Body(await loadBody(), { base: options.skin ?? "#C9CDE0", bones: true, ...(dressed ? { wear: "#262A3C", shirt: "#C8FF4D" } : { wear: "#4A4F6B" }) });
    try {
      return new Studio(canvas, body, options);
    } catch (e) {
      body.dispose();
      throw e;
    }
  }

  set(changes: Partial<StudioState>): void {
    const before = this.state.exercise;
    this.state = { ...this.state, ...changes };
    if (this.state.exercise !== before) {
      this.time = 0;
      this.frame(false);
    }
    const { colors, selected } = this.state;
    this.body.paint((p) => {
      // В разобранном виде цвет есть у каждой мышцы, работающие светятся сильнее.
      const own = MUSCLES[p.region];
      const c = colors[p.region] ?? (this.state.apart > 0 && own ? { color: own.color, glow: 0.02 } : undefined);
      if (selected) return p.region === selected ? { color: c?.color ?? "#C8FF4D", glow: 0.55 } : c ? { color: c.color, glow: c.glow * 0.25 + 0.001 } : null;
      return c ?? null;
    });
  }

  /** Кадр выбирается по упражнению: движение лёжа снимается ниже и ближе. */
  private frame(now: boolean): void {
    const id = this.state.exercise ?? "";
    const lying = LYING.has(id);
    const front = MOVES[id]?.view === "front";
    const high = id === "overhead_raise" || id === "jumping_jack" || id === "lateral_raise";
    const target = new Vector3(0, lying ? 0.34 : high ? 1.02 : 0.88, lying ? 0.02 : 0);
    const position = lying ? new Vector3(2.7, 1.05, 1.45) : front ? new Vector3(1.5, 1.35, high ? 4.3 : 3.7) : new Vector3(2.75, 1.3, 2.45);
    // На узком экране камера отходит, чтобы руки и ноги не обрезались.
    const aspect = this.viewer.camera.aspect;
    position.sub(target).multiplyScalar(Math.min(1.45, Math.max(1, 1 / aspect))).add(target);
    this.viewer.setHome(position.clone(), target.clone());
    if (now) {
      this.viewer.camera.position.copy(position);
      this.viewer.controls.target.copy(target);
    } else this.viewer.fly(position, target);
  }

  private tick(delta: number): void {
    const s = this.state;
    if (s.playing) this.time += delta * s.speed;
    this.apart += (s.apart - this.apart) * Math.min(1, delta * 9);
    if (Math.abs(s.apart - this.apart) < 0.002) this.apart = s.apart;
    this.body.explode(this.apart);
    let [joints, k] = [this.pose, 0];
    if (!joints) {
      if (s.exercise) ({ joints, k } = moveAt(s.exercise, this.time));
      else joints = idle(this.time);
    }
    this.body.pose(joints);
    if (s.spin && s.playing && !this.down) {
      this.viewer.controls.autoRotate = true;
      this.viewer.controls.autoRotateSpeed = -1.1;
    } else this.viewer.controls.autoRotate = false;
    this.options.onFrame?.(joints, k, this);
  }

  /** Место подписи для области тела на экране, доли окна. Из двух сторон берётся ближняя к камере. */
  spot(region: string): { x: number; y: number } | null {
    let best: { x: number; y: number; far: number } | null = null;
    BODY.pieces.forEach((p, i) => {
      if (p.region !== region) return;
      const at = this.body.anchor(i);
      const far = at.distanceTo(this.viewer.camera.position);
      const q = this.viewer.screen(at);
      if (q.front && (!best || far < best.far)) best = { x: q.x, y: q.y, far };
    });
    return best;
  }

  private readonly press = (e: PointerEvent): void => void (this.down = [e.clientX, e.clientY]);
  private readonly release = (e: PointerEvent): void => {
    const [x, y] = this.down ?? [-99, -99];
    this.down = null;
    if (!this.options.onPick || Math.hypot(e.clientX - x, e.clientY - y) > 6) return;
    this.body.mesh.computeBoundingSphere();
    this.body.mesh.computeBoundingBox();
    const hit = this.viewer.pick(e.clientX, e.clientY, [this.body.mesh])[0];
    const piece = hit ? this.body.pieceAt(hit) : null;
    this.options.onPick(piece === null ? null : BODY.pieces[piece]!.region);
  };

  dispose(): void {
    this.canvas.removeEventListener("pointerdown", this.press);
    this.canvas.removeEventListener("pointerup", this.release);
    this.body.dispose();
    this.viewer.dispose();
  }
}
