/** Съёмка картинок для карточек: снаряды, упражнения и готовые трассы. Только для scripts/render_previews.py. */
import { Box3, DirectionalLight, HemisphereLight, PerspectiveCamera, Scene, SRGBColorSpace, Vector3, WebGLRenderer } from "three";
import { type KindId, KINDS, makeItem, PRESETS, route } from "../app/course";
import { MUSCLES, WORK } from "../app/muscles";
import { Arena } from "./arena";
import { Body, loadBody } from "./body";
import { buildItem } from "./gear";
import { moveAt, MOVES } from "./moves";
import { shotAt } from "./passes";
import { Viewer } from "./viewer";

const box = document.querySelector("div")!;
/** Новый холст на каждую картинку: закрытая сцена своему холсту WebGL больше не даёт. */
function fresh(width: number, height: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  box.style.cssText = `width:${width}px;height:${height}px`;
  box.replaceChildren(canvas);
  return canvas;
}

function gear(id: KindId): string {
  const renderer = new WebGLRenderer({ canvas: document.createElement("canvas"), alpha: true, antialias: true, preserveDrawingBuffer: true });
  renderer.setSize(288, 184);
  renderer.outputColorSpace = SRGBColorSpace;
  const scene = new Scene();
  const sun = new DirectionalLight("#fff", 3);
  sun.position.set(2, 4, 3);
  scene.add(sun, new HemisphereLight("#dfe3ff", "#666a80", 2.4));
  const item = makeItem(id, 0, 0, 0, id === "beam" || id === "net" || id === "ladder" || id === "cones" || id === "tires" || id === "tunnel" ? { d: KINDS[id].size.d[0] + 0.5, count: 4 } : {});
  const group = buildItem(item);
  scene.add(group);
  const size = new Box3().setFromObject(group);
  const [centre, far] = [size.getCenter(new Vector3()), size.getSize(new Vector3()).length()];
  const camera = new PerspectiveCamera(24, 288 / 184, 0.01, 100);
  camera.position.copy(centre).add(new Vector3(0.75, 0.5, id === "wall" ? -1 : 1).setLength(far * 2.15));
  camera.lookAt(centre);
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL("image/webp", 0.9);
  renderer.dispose();
  renderer.forceContextLoss();
  return url;
}

async function move(id: string): Promise<string> {
  const canvas = fresh(640, 480);
  const v = new Viewer(canvas, { background: "#1b1c2e" });
  const body = new Body(await loadBody(), { base: "#c9cde0", wear: "#262a3c", shirt: "#c8ff4d" });
  v.scene.add(body.root);
  body.paint((p) => (WORK[id]![0].includes(p.region) ? { color: MUSCLES[p.region]!.color, glow: 0.35 } : null));
  body.pose(moveAt(id, MOVES[id]!.period / 2).joints);
  const lying = ["push_up", "plank", "glute_bridge"].includes(id);
  const front = MOVES[id]!.view === "front";
  v.controls.target.set(0, lying ? 0.32 : id === "squat" || id === "lunge" ? 0.66 : id.includes("raise") && front || id === "jumping_jack" ? 1.05 : 0.88, lying ? 0 : id === "lunge" ? 0.35 : 0);
  v.camera.position.copy(v.controls.target).add(lying ? new Vector3(2.7, 0.8, 1.2) : front ? new Vector3(1.4, 0.5, 4.1) : new Vector3(3.1, 0.6, 1.9));
  v.render(0);
  v.render(0);
  const url = canvas.toDataURL("image/webp", 0.86);
  v.dispose();
  return url;
}

async function course(id: string): Promise<string> {
  const canvas = fresh(960, 600);
  const v = new Viewer(canvas, { background: "#0b0c12", floor: false });
  const { course: c } = PRESETS.find((p) => p.course.id === id)!;
  const arena = new Arena(v);
  arena.show(c);
  const body = new Body(await loadBody(), { base: "#d7b59a", wear: "#262a3c", shirt: "#c8ff4d" });
  v.scene.add(body.root);
  const r = route(c);
  const at: Record<string, [string, number, [number, number, number]]> = {
    "ready-room": ["platform", 0.5, [4.4, 2.5, 5.2]], "ready-obstacles": ["barrier", 0.5, [4.6, 2.2, -3.4]], "ready-legs": ["box", 0.5, [4.6, 2.4, -4]], "ready-core": ["dumbbells", 0.5, [4.2, 2.3, 4.6]], "ready-night": ["wall", 0.5, [5, 2.8, -5]],
  };
  const [kind, part, eye] = at[id]!;
  const leg = r.legs.find((l) => l.type !== "run" && l.item.kind === kind && (l.type === "pass" || KINDS[kind as KindId].pass === "stop"))!;
  const s = leg.type === "station" ? shotAt(c, r, leg.at + 0.01, MOVES[leg.item.exercise!]!.period / 2) : shotAt(c, r, leg.at + leg.seconds * part);
  body.pose(s.joints);
  body.root.position.copy(s.position);
  body.root.rotation.y = s.heading;
  v.controls.target.copy(s.position).setY(1);
  v.camera.position.copy(s.position).setY(0).add(new Vector3(...eye));
  v.render(0);
  v.render(0);
  const url = canvas.toDataURL("image/webp", 0.86);
  v.dispose();
  return url;
}

const jobs = [...Object.keys(KINDS).map((k) => ["gear", k]), ...Object.keys(MOVES).map((k) => ["moves", k]), ...PRESETS.map((p) => ["courses", p.course.id])];
Object.assign(window, { jobs, shoot: (folder: string, id: string) => (folder === "gear" ? gear(id as KindId) : folder === "moves" ? move(id) : course(id)) });
