/** Окно трёхмерной сцены: камера, свет, пол, отрисовка только видимого окна. */
import {
  ACESFilmicToneMapping, CircleGeometry, Color, DirectionalLight, Fog, GridHelper, HemisphereLight, Mesh, MeshStandardMaterial, type Object3D,
  PCFShadowMap, PerspectiveCamera, Raycaster, Scene, Vector2, Vector3, WebGLRenderer, type Intersection,
} from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

export interface ViewerOptions {
  /** Обновление сцены: секунды с начала и шаг. */
  tick?: (time: number, delta: number) => void;
  background?: string;
  floor?: boolean;
  camera?: [number, number, number];
  target?: [number, number, number];
  /** Прокрутка страницы колесом важнее приближения. */
  zoom?: boolean;
  shadow?: number;
  /** Сдвиг картинки от середины окна, в точках: место под подписи и кнопки. */
  shift?: (width: number, height: number) => [number, number];
}

export class NoWebGL extends Error {}

export class Viewer {
  readonly scene = new Scene();
  readonly camera = new PerspectiveCamera(36, 1, 0.05, 260);
  readonly controls: OrbitControls;
  readonly renderer: WebGLRenderer;
  readonly sun = new DirectionalLight("#fff4e2", 2.6);
  readonly sky = new HemisphereLight("#c9d2ff", "#23253a", 1.5);
  readonly rim = new DirectionalLight("#8d8bff", 1.8);
  private readonly watch: ResizeObserver;
  private readonly seen: IntersectionObserver;
  private visible = true;
  private frame = 0;
  private last = 0;
  private time = 0;
  private home: [Vector3, Vector3];
  private flight: { from: [Vector3, Vector3]; to: [Vector3, Vector3]; at: number } | null = null;
  private readonly ray = new Raycaster();

  constructor(readonly canvas: HTMLCanvasElement, private readonly options: ViewerOptions = {}) {
    try {
      this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: !options.background, powerPreference: "high-performance" });
    } catch {
      throw new NoWebGL();
    }
    this.renderer.setPixelRatio(Math.min(2, devicePixelRatio));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFShadowMap;
    this.renderer.toneMapping = ACESFilmicToneMapping;
    if (options.background) {
      this.scene.background = new Color(options.background);
      this.scene.fog = new Fog(options.background, 14, 60);
    }
    const s = options.shadow ?? 1.6;
    this.sun.position.set(2.4, 4.2, 3);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.012;
    Object.assign(this.sun.shadow.camera, { left: -s, right: s, top: s, bottom: -s, near: 0.1, far: 14 + s * 4 });
    this.rim.position.set(-3, 2.6, -3.4);
    this.scene.add(this.sun, this.sun.target, this.sky, this.rim);
    if (options.floor !== false) this.addFloor();
    this.camera.position.set(...(options.camera ?? [2.3, 1.5, 3.1]));
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.target.set(...(options.target ?? [0, 0.88, 0]));
    this.controls.enableDamping = true;
    this.controls.enablePan = false;
    this.controls.enableZoom = options.zoom ?? true;
    this.controls.minDistance = 1.1;
    this.controls.maxDistance = 9;
    this.controls.maxPolarAngle = Math.PI * 0.52;
    this.controls.update();
    this.controls.addEventListener("start", () => (this.flight = null));
    this.home = [this.camera.position.clone(), this.controls.target.clone()];
    this.watch = new ResizeObserver(() => this.resize());
    this.watch.observe(canvas.parentElement ?? canvas);
    this.seen = new IntersectionObserver((e) => (this.visible = e.at(-1)!.isIntersecting));
    this.seen.observe(canvas);
    this.resize();
    const loop = (now: number): void => {
      this.frame = requestAnimationFrame(loop);
      const delta = Math.min(0.1, (now - this.last) / 1000);
      if (this.visible && !document.hidden) {
        this.adapt(now - this.last);
        this.render(delta);
      }
      this.last = now;
    };
    this.frame = requestAnimationFrame(loop);
  }

  private addFloor(): void {
    const floor = new Mesh(new CircleGeometry(1.5, 72), new MeshStandardMaterial({ color: "#5d6078", roughness: 0.9, transparent: true, opacity: 0.32 }));
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.002;
    floor.receiveShadow = true;
    const grid = new GridHelper(3, 12, "#7f84ad", "#7f84ad");
    Object.assign(grid.material, { transparent: true, opacity: 0.16, depthWrite: false });
    this.scene.add(floor, grid);
  }

  /** Картинку рисует процессор: видеокарты нет или она отключена. */
  get software(): boolean {
    const gl = this.renderer.getContext();
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    return info !== null && /swiftshader|llvmpipe|software/i.test(String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)));
  }

  /** Слабое устройство: сначала падает чёткость, затем отключаются тени. */
  private readonly spent: number[] = [];
  private level = 0;
  private adapt(ms: number): void {
    if (this.level === 2) return;
    this.spent.push(ms);
    if (this.spent.length < 24) return;
    const middle = this.spent.sort((a, b) => a - b)[12]!;
    this.spent.length = 0;
    if (middle < 45) return;
    this.level += 1;
    this.renderer.setPixelRatio(this.level === 1 ? Math.min(1, devicePixelRatio) : 0.7);
    if (this.level === 2) this.sun.castShadow = false;
    this.resize();
  }

  /** Один кадр. Проверки вызывают его сами, без цикла. */
  render(delta: number): void {
    this.time += delta;
    if (this.flight) {
      const k = Math.min(1, (this.flight.at += delta / 0.6));
      const e = 1 - (1 - k) ** 3;
      this.camera.position.lerpVectors(this.flight.from[0], this.flight.to[0], e);
      this.controls.target.lerpVectors(this.flight.from[1], this.flight.to[1], e);
      if (k === 1) this.flight = null;
    }
    this.options.tick?.(this.time, delta);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  resize(): void {
    const box = this.canvas.parentElement?.getBoundingClientRect();
    if (!box?.width || !box.height) return;
    this.renderer.setSize(box.width, box.height, false);
    this.camera.aspect = box.width / box.height;
    const [x, y] = this.options.shift?.(box.width, box.height) ?? [0, 0];
    if (x || y) this.camera.setViewOffset(box.width, box.height, -x, -y, box.width, box.height);
    else this.camera.clearViewOffset();
    this.camera.updateProjectionMatrix();
  }

  /** Плавный перелёт камеры. */
  fly(position: Vector3, target: Vector3): void {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.camera.position.copy(position);
      this.controls.target.copy(target);
      return;
    }
    this.flight = { from: [this.camera.position.clone(), this.controls.target.clone()], to: [position, target], at: 0 };
  }

  reset(): void {
    this.fly(this.home[0].clone(), this.home[1].clone());
  }

  setHome(position: Vector3, target: Vector3): void {
    this.home = [position, target];
  }

  turn(angle: number): void {
    const t = this.controls.target;
    this.fly(this.camera.position.clone().sub(t).applyAxisAngle(new Vector3(0, 1, 0), angle).add(t), t.clone());
  }

  zoom(factor: number): void {
    const t = this.controls.target;
    const d = this.camera.position.clone().sub(t);
    d.setLength(Math.min(this.controls.maxDistance, Math.max(this.controls.minDistance, d.length() * factor)));
    this.fly(d.add(t), t.clone());
  }

  pick(x: number, y: number, objects: Object3D[]): Intersection[] {
    const box = this.canvas.getBoundingClientRect();
    this.ray.setFromCamera(new Vector2(((x - box.left) / box.width) * 2 - 1, 1 - ((y - box.top) / box.height) * 2), this.camera);
    return this.ray.intersectObjects(objects, true);
  }

  /** Место точки сцены на странице, доли ширины и высоты окна. */
  screen(p: Vector3): { x: number; y: number; front: boolean } {
    const q = p.clone().project(this.camera);
    return { x: (q.x + 1) / 2, y: (1 - q.y) / 2, front: q.z < 1 };
  }

  dispose(): void {
    cancelAnimationFrame(this.frame);
    this.watch.disconnect();
    this.seen.disconnect();
    this.controls.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }
}
