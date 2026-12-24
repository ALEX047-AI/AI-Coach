/** Трёхмерный двойник: объёмные точки распознавания превращаются в суставы фигуры. Глубина с одной камеры — оценка, а не измерение. */
import { Vector3 } from "three";
import type { World } from "../app/motion";
import { ANKLE_Y, type JointName, type Joints } from "./rig";

const POINT: Record<JointName, number[]> = {
  nose: [0], ear_l: [7], ear_r: [8], shoulder_l: [11], shoulder_r: [12], elbow_l: [13], elbow_r: [14], wrist_l: [15], wrist_r: [16], hand_l: [17, 19], hand_r: [18, 20],
  hip_l: [23], hip_r: [24], knee_l: [25], knee_r: [26], ankle_l: [27], ankle_r: [28], toe_l: [31], toe_r: [32],
};
export const NAMES = Object.keys(POINT) as JointName[];

/** Ось x человека — влево, y — вверх, z — к камере. Самая низкая точка ставится на пол. */
export function toJoints(world: World): Joints {
  const out = {} as Joints;
  for (const name of NAMES) {
    const v = new Vector3();
    for (const k of POINT[name]) v.add(new Vector3(world[k * 3]!, -world[k * 3 + 1]!, -world[k * 3 + 2]!));
    out[name] = v.divideScalar(POINT[name].length);
  }
  return anchor(ground(out));
}

/** Распознавание считает от таза, поэтому в приседе «ездили» бы стопы. Стоящая фигура держится за стопы, лежащая — за таз. */
function anchor(j: Joints): Joints {
  const upright = Math.min(1, Math.max(0, (j.shoulder_l.y + j.shoulder_r.y - j.hip_l.y - j.hip_r.y) / 2 / 0.3));
  const [x, z] = [((j.ankle_l.x + j.ankle_r.x) / 2) * upright, ((j.ankle_l.z + j.ankle_r.z) / 2) * upright];
  for (const name of NAMES) {
    j[name].x -= x;
    j[name].z -= z;
  }
  return j;
}

export function ground(j: Joints): Joints {
  let low = Infinity;
  for (const name of NAMES) low = Math.min(low, j[name].y - (name.startsWith("ankle") ? ANKLE_Y : name.startsWith("toe") ? 0.03 : name.startsWith("hip") || name.startsWith("shoulder") ? 0.11 : 0.06));
  for (const name of NAMES) j[name].y -= low;
  return j;
}

/** Сглаживание: дрожь точек убирается, быстрые движения почти не запаздывают. */
export class Smooth {
  private last: Joints | null = null;
  private at = 0;
  next(j: Joints, t: number): Joints {
    const dt = Math.min(0.2, Math.max(0.001, t - this.at));
    this.at = t;
    if (!this.last) return (this.last = j);
    for (const name of NAMES) {
      const move = j[name].distanceTo(this.last[name]);
      const k = 1 - Math.exp(-dt * (7 + 130 * move));
      this.last[name].lerp(j[name], k);
    }
    return this.last;
  }
}
