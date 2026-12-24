/** Фигура человека: сетка с костями, подсветка мышц и разборка на части. Видеокарта считает всё, кроме поворотов костей. */
import {
  Bone, BufferAttribute, BufferGeometry, Color, CylinderGeometry, DoubleSide, Group, Mesh, MeshPhysicalMaterial, MeshStandardMaterial,
  type Object3D, Skeleton, SkinnedMesh, SphereGeometry, Vector3, type Intersection,
} from "three";
import { BODY, BONES, type Joints, type Piece, retarget } from "./rig";

const MAX_PIECES = 40;
/** Форма рисуется по высоте точки в исходной позе; подсвеченные мышцы видны поверх неё. */
const CLOTHES = `#include <color_fragment>
if (apart > 0.02 && vInside < 0.5) discard;
float body = 1.0 - step(0.215, abs(vRest.x));
float shorts = body * smoothstep(0.700, 0.703, vRest.y) * (1.0 - smoothstep(1.040, 1.043, vRest.y));
float shoes = 1.0 - smoothstep(0.085, 0.088, vRest.y);
float strap = 1.0 - smoothstep(0.018, 0.020, abs(abs(vRest.x) - 0.105));
float top = body * smoothstep(1.040, 1.043, vRest.y) * (1.0 - smoothstep(1.335, 1.337, vRest.y + 1.6 * vRest.x * vRest.x)) + strap * step(1.30, vRest.y) * (1.0 - step(1.60, vRest.y));
vec3 paint = apart > 0.02 ? skin : mix(mix(skin, shirt, min(1.0, top)), wear, max(shorts, shoes));
// К краю мышцы подсветка плавно сходит на нет: граница не повторяет зубцы сетки.
float lit = pieceGlow[vPiece] == 0.0 ? 0.0 : (apart > 0.02 ? 1.0 : smoothstep(0.0, 0.75, vInside));
paint = mix(paint, pieceColor[vPiece], lit);
diffuseColor.rgb *= gl_FrontFacing ? paint : paint * 0.35;`;
let loading: Promise<BufferGeometry> | null = null;

/** Файл собирает scripts/build_body.py: точки, нормали, веса костей, номер части, треугольники. */
export function decodeBody(data: ArrayBuffer): BufferGeometry {
  const view = new DataView(data);
  if (view.getUint32(0, false) !== 0x424f4459) throw new Error("body.bin повреждён");
  const [n, m] = [view.getUint32(4, true), view.getUint32(8, true)];
  let at = 12;
  const take = <T,>(make: (o: number) => T, bytes: number): T => {
    const out = make(at);
    at += bytes;
    return out;
  };
  const points = take((o) => new Int16Array(data, o, n * 3), n * 6);
  const normals = take((o) => new Int8Array(data, o, n * 3), n * 3);
  const joints = take((o) => new Uint8Array(data, o, n * 4), n * 4);
  const weights = take((o) => new Uint8Array(data, o, n * 4), n * 4);
  const piece = take((o) => new Uint8Array(data, o, n), n);
  at += at % 2;
  const index = new Uint16Array(data, at, m * 3);
  const g = new BufferGeometry();
  g.setAttribute("position", new BufferAttribute(Float32Array.from(points, (v) => v / BODY.scale), 3));
  g.setAttribute("normal", new BufferAttribute(Float32Array.from(normals, (v) => v / 127), 3));
  g.setAttribute("skinIndex", new BufferAttribute(new Uint16Array(joints), 4));
  g.setAttribute("skinWeight", new BufferAttribute(Float32Array.from(weights, (v) => v / 255), 4));
  g.setAttribute("piece", new BufferAttribute(Float32Array.from(piece), 1));
  g.setAttribute("inside", new BufferAttribute(insideOf(points, piece), 1));
  g.setIndex(new BufferAttribute(index, 1));
  return g;
}

/** 0 — точка на границе частей, 1 — внутри. По этой величине край разобранной части обрезается ровно. */
function insideOf(points: Int16Array, piece: Uint8Array): Float32Array {
  const first = new Map<string, number>();
  const border = new Set<string>();
  const keys = Array.from(piece, (p, i) => {
    const key = `${points[i * 3]},${points[i * 3 + 1]},${points[i * 3 + 2]}`;
    const other = first.get(key);
    if (other === undefined) first.set(key, p);
    else if (other !== p) border.add(key);
    return key;
  });
  return Float32Array.from(keys, (k) => (border.has(k) ? 0 : 1));
}

export function loadBody(): Promise<BufferGeometry> {
  loading ??= fetch(new URL("body.bin", document.baseURI)).then(async (r) => {
    if (!r.ok) throw new Error(`body.bin: ${r.status}`);
    return decodeBody(await r.arrayBuffer());
  });
  loading.catch(() => (loading = null));
  return loading;
}

export interface BodyLook {
  base: string;
  /** Насколько блестит поверхность: 0 — ткань, 1 — пластик. */
  gloss?: number;
  opacity?: number;
  bones?: boolean;
  /** Спортивная форма: шорты, майка и кроссовки другим цветом. */
  wear?: string;
  shirt?: string;
}

export class Body {
  readonly root = new Group();
  readonly mesh: SkinnedMesh;
  private readonly bones: Bone[];
  private readonly colors: Color[];
  private readonly glow = new Float32Array(MAX_PIECES);
  private readonly shift: Vector3[];
  private readonly material: MeshPhysicalMaterial;
  private readonly uniforms;
  private readonly base: Color;
  private readonly skeleton: Object3D[] = [];

  constructor(geometry: BufferGeometry, look: BodyLook) {
    this.base = new Color(look.base);
    this.colors = Array.from({ length: MAX_PIECES }, () => this.base.clone());
    this.shift = Array.from({ length: MAX_PIECES }, () => new Vector3());
    this.uniforms = { pieceColor: { value: this.colors }, pieceGlow: { value: this.glow }, pieceShift: { value: this.shift }, apart: { value: 0 }, wear: { value: new Color(look.wear ?? look.base) }, shirt: { value: new Color(look.shirt ?? look.base) }, skin: { value: this.base } };
    this.material = new MeshPhysicalMaterial({
      roughness: 0.62 - 0.25 * (look.gloss ?? 0.3), metalness: 0.05, clearcoat: 0.25 * (look.gloss ?? 0.3), clearcoatRoughness: 0.5,
      sheen: 0.4, sheenRoughness: 0.6, sheenColor: new Color("#8f9bff"),
      transparent: (look.opacity ?? 1) < 1, opacity: look.opacity ?? 1, side: DoubleSide,
    });
    this.material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, this.uniforms);
      shader.vertexShader = shader.vertexShader
        .replace("#include <common>", `#include <common>\nattribute float piece;\nattribute float inside;\nvarying float vInside;\nvarying vec3 vRest;\nuniform vec3 pieceShift[${MAX_PIECES}];\nflat varying int vPiece;`)
        .replace("#include <begin_vertex>", "vPiece = int(piece + 0.5);\nvInside = inside;\nvRest = position;\nvec3 transformed = position + pieceShift[vPiece];");
      shader.fragmentShader = shader.fragmentShader
        .replace("#include <common>", `#include <common>\nuniform vec3 pieceColor[${MAX_PIECES}];\nuniform float pieceGlow[${MAX_PIECES}];\nuniform float apart;\nuniform vec3 wear;\nuniform vec3 shirt;\nuniform vec3 skin;\nvarying float vInside;\nvarying vec3 vRest;\nflat varying int vPiece;`)
        .replace("#include <color_fragment>", CLOTHES)
        .replace("#include <emissivemap_fragment>", "#include <emissivemap_fragment>\ntotalEmissiveRadiance += pieceColor[vPiece] * pieceGlow[vPiece] * lit;");
    };
    this.bones = BONES.map(() => new Bone());
    this.mesh = new SkinnedMesh(geometry, this.material);
    this.mesh.castShadow = true;
    this.mesh.receiveShadow = true;
    this.mesh.frustumCulled = false;
    for (const b of this.bones) this.root.add(b);
    this.root.add(this.mesh);
    BONES.forEach((name, i) => this.bones[i]!.position.fromArray(BODY.bones[name]![0]));
    this.root.updateMatrixWorld(true);
    this.mesh.bind(new Skeleton(this.bones));
    if (look.bones) this.addBones();
  }

  /** Условный скелет внутри: виден, когда части раздвинуты. */
  private addBones(): void {
    const ivory = new MeshStandardMaterial({ color: "#e9e3d3", roughness: 0.55 });
    const joint = new MeshStandardMaterial({ color: "#ffb454", roughness: 0.35, emissive: "#ff9a2e", emissiveIntensity: 0.25 });
    const add = (bone: string, part: Object3D): void => {
      this.bones[BONES.indexOf(bone)]!.add(part);
      part.visible = false;
      this.skeleton.push(part);
    };
    const stick = (bone: string, from: Vector3, to: Vector3, r0: number, r1: number): void => {
      const length = from.distanceTo(to);
      const m = new Mesh(new CylinderGeometry(r1, r0, length, 14, 1), ivory);
      m.position.copy(from).add(to).multiplyScalar(0.5);
      m.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), to.clone().sub(from).normalize());
      m.castShadow = true;
      add(bone, m);
    };
    const ball = (bone: string, at: Vector3, r: number, material = joint): void => {
      const m = new Mesh(new SphereGeometry(r, 20, 14), material);
      m.position.copy(at);
      m.castShadow = true;
      add(bone, m);
    };
    const local = (bone: string, x: number, y: number, z: number): Vector3 => new Vector3(x, y, z).sub(new Vector3().fromArray(BODY.bones[bone]![0]));
    const end = (bone: string): Vector3 => new Vector3().fromArray(BODY.bones[bone]![1]).sub(new Vector3().fromArray(BODY.bones[bone]![0]));
    const O = new Vector3();
    for (const s of ["l", "r"]) {
      for (const [bone, r] of [["upperarm", 0.014], ["forearm", 0.011], ["hand", 0.009], ["thigh", 0.018], ["shin", 0.015], ["foot", 0.013]] as const) {
        const name = `${bone}_${s}`;
        stick(name, O, end(name), r * 1.15, r);
        ball(name, O, r * (bone === "hand" || bone === "foot" ? 1.7 : 2));
      }
      const [hx, hy, hz] = BODY.bones[`thigh_${s}`]![0];
      const [sx, sy, sz] = BODY.bones[`upperarm_${s}`]![0];
      stick("pelvis", local("pelvis", 0, 1.0, -0.05), local("pelvis", hx, hy, hz), 0.026, 0.018);
      stick("pelvis", local("pelvis", hx, hy, hz), local("pelvis", hx * 0.95, 1.03, 0.0), 0.016, 0.02);
      stick("chest", local("chest", 0.015 * Math.sign(sx), 1.45, 0.07), local("chest", sx, sy + 0.02, sz), 0.009, 0.01);
      for (let i = 0; i < 6; i++) this.rib(local, add, ivory, Math.sign(sx), i);
    }
    for (let i = 0; i < 17; i++) {
      const y = 0.98 + i * 0.037;
      const bone = y < 1.03 ? "pelvis" : y < 1.16 ? "spine" : y < 1.5 ? "chest" : "neck";
      ball(bone, local(bone, 0, y, -0.055 + 0.035 * Math.sin((y - 0.98) * 7.5) + (y > 1.45 ? (y - 1.45) * 0.45 : 0)), 0.0165, ivory);
    }
    stick("chest", local("chest", 0, 1.24, 0.095), local("chest", 0, 1.44, 0.075), 0.012, 0.016);
  }

  private rib(local: (b: string, x: number, y: number, z: number) => Vector3, add: (b: string, o: Object3D) => void, material: MeshStandardMaterial, side: number, i: number): void {
    const y = 1.22 + i * 0.038;
    const wide = 0.118 - 0.006 * Math.abs(i - 2) - (i === 5 ? 0.02 : 0);
    let from = local("chest", 0, y + 0.03, -0.055);
    for (let k = 1; k <= 7; k++) {
      const a = (k / 7) * Math.PI * 0.94;
      const to = local("chest", side * wide * Math.sin(a), y + 0.03 - 0.045 * (k / 7), 0.015 - 0.072 * Math.cos(a));
      const m = new Mesh(new CylinderGeometry(0.0055, 0.0055, from.distanceTo(to) * 1.08, 7, 1), material);
      m.position.copy(from).add(to).multiplyScalar(0.5);
      m.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), to.clone().sub(from).normalize());
      add("chest", m);
      from = to;
    }
  }

  pose(j: Joints): void {
    const state = retarget(j);
    BONES.forEach((name, i) => {
      const s = state.get(name)!;
      this.bones[i]!.position.copy(s.position);
      this.bones[i]!.quaternion.copy(s.rotation);
    });
  }

  /** Цвет частей: область → цвет и сила свечения. Остальные получают основной цвет. */
  paint(look: (p: Piece) => { color: string; glow?: number } | null): void {
    BODY.pieces.forEach((p, i) => {
      const c = look(p);
      if (c) this.colors[i]!.set(c.color);
      else this.colors[i]!.copy(this.base);
      this.glow[i] = c?.glow ?? 0;
    });
  }

  /** Разборка: 0 — целая фигура, 1 — части раздвинуты. */
  explode(amount: number): void {
    this.uniforms.apart.value = amount;
    for (const part of this.skeleton) part.visible = amount > 0.02;
    BODY.pieces.forEach((p, i) => {
      const far = p.region === "skin" ? 0.02 : p.region === "head" ? 0 : p.region === "hands" || p.region === "feet" ? 0.03 : 0.17;
      const s = this.shift[i]!.fromArray(p.away).multiplyScalar(far * amount);
      if (p.region === "feet") s.set(0, 0, 0.05 * amount);
      if (p.region === "hands") s.set((p.side === "l" ? 1 : -1) * 0.05 * amount, -0.04 * amount, 0.02 * amount);
    });
  }

  opacity(value: number): void {
    this.material.transparent = value < 1;
    this.material.opacity = value;
    this.material.depthWrite = value > 0.5;
  }

  /** Середина части в текущей позе — место для подписи. */
  anchor(index: number, out = new Vector3()): Vector3 {
    const p = BODY.pieces[index]!;
    const i = BONES.indexOf(p.bone);
    const rest = new Vector3().fromArray(BODY.bones[p.bone]![0]);
    return out.fromArray(p.centre).add(this.shift[index]!).sub(rest).applyQuaternion(this.bones[i]!.quaternion).add(this.bones[i]!.position).applyMatrix4(this.root.matrixWorld);
  }

  /** Номер части под лучом. */
  pieceAt(hit: Intersection): number | null {
    const a = hit.face && this.mesh.geometry.getAttribute("piece");
    return a ? Math.round(a.getX(hit.face!.a)) : null;
  }

  dispose(): void {
    this.material.dispose();
    this.mesh.skeleton.dispose();
    this.root.traverse((o) => {
      if (o instanceof Mesh && o !== this.mesh) {
        o.geometry.dispose();
        (o.material as MeshStandardMaterial).dispose();
      }
    });
    this.root.removeFromParent();
  }
}

