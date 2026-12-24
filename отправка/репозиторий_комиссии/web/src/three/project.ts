/** Снимок трёхмерной фигуры воображаемой камерой: те же 2D-точки, что даёт распознавание. Так движения проверяются счётом. */
import type { Landmark, PoseFrame } from "../core/pose";
import type { JointName, Joints } from "./rig";

const SIZE = { width: 960, height: 720 };
/** Масштаб кадра: метров по вертикали. */
const FRAME_M = 2.7;
const NUMBER: Partial<Record<JointName, number>> = {
  nose: 0, ear_l: 7, ear_r: 8, shoulder_l: 11, shoulder_r: 12, elbow_l: 13, elbow_r: 14, wrist_l: 15, wrist_r: 16,
  hip_l: 23, hip_r: 24, knee_l: 25, knee_r: 26, ankle_l: 27, ankle_r: 28, toe_l: 31, toe_r: 32,
};

export function project(j: Joints, view: "side" | "front", t: number): PoseFrame {
  const points = new Map<number, Landmark>();
  const put = (k: number, x: number, y: number, z: number): void => {
    // Сбоку камера стоит слева от человека, правая половина тела видна хуже.
    const across = view === "side" ? z : x;
    const far = view === "side" && k % 2 === 0 && k > 0;
    points.set(k, { x: 0.5 + (across / FRAME_M) * (SIZE.height / SIZE.width), y: 0.93 - y / FRAME_M, confidence: far ? 0.52 : 0.95 });
  };
  for (const [name, k] of Object.entries(NUMBER) as [JointName, number][]) put(k, j[name].x, j[name].y, j[name].z);
  for (const [heel, ankle, toe] of [[29, j.ankle_l, j.toe_l], [30, j.ankle_r, j.toe_r]] as const) {
    const back = ankle.clone().sub(toe).normalize();
    const p = ankle.clone().addScaledVector(back, 0.04);
    put(heel, p.x, Math.min(p.y, toe.y + (ankle.y - toe.y) * 0.9), p.z);
  }
  return { t, points, ...SIZE };
}
