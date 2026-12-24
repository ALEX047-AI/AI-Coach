/** Скелет трёхмерной фигуры: поворот костей по положению суставов и обратная кинематика рук и ног. */
import { Matrix4, Quaternion, Vector3 } from "three";
import raw from "../generated/body.json";

export type Side = "l" | "r";
export const SIDES: readonly Side[] = ["l", "r"];
export type Limb = "shoulder" | "elbow" | "wrist" | "hand" | "hip" | "knee" | "ankle" | "toe";
export type JointName = `${Limb}_${Side}` | "ear_l" | "ear_r" | "nose";
/** Суставы в метрах: x влево от человека, y вверх, z вперёд. */
export type Joints = Record<JointName, Vector3>;

export interface Piece {
  region: string;
  side: "" | Side;
  bone: string;
  away: [number, number, number];
  centre: [number, number, number];
}
type Ends = [[number, number, number], [number, number, number]];
export const BODY = raw as unknown as { scale: number; height: number; bones: Record<string, Ends>; pieces: Piece[] };
export const BONES = Object.keys(BODY.bones);

const v = (a: readonly number[]): Vector3 => new Vector3(a[0], a[1], a[2]);
const head = (bone: string): Vector3 => v(BODY.bones[bone]![0]);
const tail = (bone: string): Vector3 => v(BODY.bones[bone]![1]);
const span = (bone: string): number => head(bone).distanceTo(tail(bone));
export const LENGTH = {
  upperarm: span("upperarm_l"), forearm: span("forearm_l"), hand: span("hand_l"),
  thigh: span("thigh_l"), shin: span("shin_l"), foot: span("foot_l"),
};
export const HIP_X = head("thigh_l").x;
export const SHOULDER_X = head("upperarm_l").x;
/** Высота плеч над тазобедренными суставами и таза над полом, когда ноги прямые. */
export const TORSO = head("upperarm_l").y - head("thigh_l").y;
export const ANKLE_Y = head("foot_l").y;
export const STAND = ANKLE_Y + LENGTH.thigh + LENGTH.shin;

const X = new Vector3(1, 0, 0);
const UP = new Vector3(0, 1, 0);

function basis(direction: Vector3, pole: Vector3, out = new Quaternion()): Quaternion {
  const y = direction.clone().normalize();
  const x = pole.clone().addScaledVector(y, -pole.dot(y));
  if (x.lengthSq() < 1e-8) x.set(y.y, -y.x, 0).addScaledVector(y, 0);
  x.normalize();
  return out.setFromRotationMatrix(new Matrix4().makeBasis(x, y, new Vector3().crossVectors(x, y)));
}

/** Поворот привязки каждой кости: направление вдоль неё и ось сгиба. */
const REST = new Map<string, { inverse: Quaternion; pole: Vector3 }>();
for (const bone of BONES) {
  const [kind, side] = bone.split("_") as [string, Side | undefined];
  let direction = tail(bone).sub(head(bone));
  let pole = X.clone();
  if (!side) direction = UP.clone();
  else if (kind === "upperarm" || kind === "forearm" || kind === "hand") {
    pole = tail(`upperarm_${side}`).sub(head(`upperarm_${side}`)).cross(tail(`forearm_${side}`).sub(head(`forearm_${side}`))).normalize();
  }
  REST.set(bone, { inverse: basis(direction, pole).invert(), pole });
}

export interface BoneState {
  position: Vector3;
  rotation: Quaternion;
}

const mid = (a: Vector3, b: Vector3): Vector3 => a.clone().add(b).multiplyScalar(0.5);

/** Положение и поворот всех костей. Длины берутся у фигуры, из суставов нужны только направления и место таза. */
export function retarget(j: Joints): Map<string, BoneState> {
  const out = new Map<string, BoneState>();
  const turn = (bone: string, direction: Vector3, pole: Vector3): Quaternion => basis(direction, pole).multiply(REST.get(bone)!.inverse);
  const follow = (bone: string, parent: string, rotation: Quaternion): void => {
    const p = out.get(parent)!;
    out.set(bone, { rotation, position: head(bone).sub(head(parent)).applyQuaternion(p.rotation).add(p.position) });
  };
  const hips = mid(j.hip_l, j.hip_r);
  const up = mid(j.shoulder_l, j.shoulder_r).sub(hips);
  if (up.lengthSq() < 1e-6) up.copy(UP);
  const hipLine = j.hip_l.clone().sub(j.hip_r);
  const shoulderLine = j.shoulder_l.clone().sub(j.shoulder_r);
  const low = turn("pelvis", up, hipLine);
  const high = turn("chest", up, shoulderLine);
  const offset = mid(head("thigh_l"), head("thigh_r")).sub(head("pelvis")).applyQuaternion(low);
  out.set("pelvis", { rotation: low, position: hips.sub(offset) });
  follow("spine", "pelvis", low.clone().slerp(high, 0.5));
  follow("chest", "spine", high);
  const ears = j.ear_l.clone().sub(j.ear_r);
  const forward = j.nose.clone().sub(mid(j.ear_l, j.ear_r));
  const face = turn("head", forward.clone().cross(ears), ears);
  follow("neck", "chest", high.clone().slerp(face, 0.45));
  follow("head", "neck", face);
  for (const s of SIDES) {
    limb(turn, follow, "chest", high, [`upperarm_${s}`, `forearm_${s}`, `hand_${s}`], [j[`shoulder_${s}`], j[`elbow_${s}`], j[`wrist_${s}`], j[`hand_${s}`]], 1);
    limb(turn, follow, "pelvis", low, [`thigh_${s}`, `shin_${s}`, `foot_${s}`], [j[`hip_${s}`], j[`knee_${s}`], j[`ankle_${s}`], j[`toe_${s}`]], 0);
  }
  return out;
}

type Turn = (bone: string, direction: Vector3, pole: Vector3) => Quaternion;

function limb(
  turn: Turn, follow: (bone: string, parent: string, q: Quaternion) => void,
  root: string, base: Quaternion, [first, second, end]: [string, string, string], [a, b, c, d]: [Vector3, Vector3, Vector3, Vector3], arm: 0 | 1,
): void {
  const upper = b.clone().sub(a);
  const lower = c.clone().sub(b);
  // Ось сгиба видна только у согнутой конечности. У прямой берётся поворот привязки, повёрнутый кратчайшим путём.
  const restDirection = tail(first).sub(head(first)).normalize().applyQuaternion(base);
  const natural = REST.get(first)!.pole.clone().applyQuaternion(base)
    .applyQuaternion(new Quaternion().setFromUnitVectors(restDirection, upper.clone().normalize()));
  const pole = new Vector3().crossVectors(upper, lower).divideScalar(upper.length() * lower.length() || 1);
  if (!arm && pole.dot(natural) < 0) pole.negate();
  const bend = Math.min(1, pole.length() / 0.35);
  if (bend > 0) pole.normalize();
  if (arm && pole.dot(natural) < -0.3) pole.lerp(natural, 1 - bend);
  pole.multiplyScalar(bend).addScaledVector(natural, 1 - bend);
  if (pole.lengthSq() < 1e-6) pole.copy(natural);
  follow(first, root, turn(first, upper, pole));
  follow(second, first, turn(second, lower, pole));
  follow(end, second, turn(end, d.clone().sub(c), pole));
}

/** Сустав между a и цепью из двух костей длиной l1 и l2, согнутой в сторону hint. Дальняя цель приближается к достижимой. */
export function bend(a: Vector3, target: Vector3, l1: number, l2: number, hint: Vector3): [Vector3, Vector3] {
  const line = target.clone().sub(a);
  const reach = Math.min(line.length(), (l1 + l2) * 0.9995);
  line.normalize();
  const along = (l1 * l1 - l2 * l2 + reach * reach) / (2 * reach);
  const side = hint.clone().addScaledVector(line, -hint.dot(line)).normalize();
  const middle = a.clone().addScaledVector(line, along).addScaledVector(side, Math.sqrt(Math.max(0, l1 * l1 - along * along)));
  return [middle, a.clone().addScaledVector(line, reach)];
}

export function mix(a: Joints, b: Joints, part: number): Joints {
  return Object.fromEntries((Object.keys(a) as JointName[]).map((k) => [k, a[k].clone().lerp(b[k], part)])) as Joints;
}

/** Перенос и поворот вокруг вертикали: фигура встаёт в нужную точку сцены. */
export function place(j: Joints, at: Vector3, angle: number): Joints {
  return Object.fromEntries((Object.keys(j) as JointName[]).map((k) => [k, j[k].clone().applyAxisAngle(UP, angle).add(at)])) as Joints;
}
