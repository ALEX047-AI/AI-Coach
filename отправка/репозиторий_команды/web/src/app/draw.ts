/** Рисование кадра и скелета. Левая сторона сплошная голубая, правая штриховая жёлтая. */
import { confidence, EDGES, LM, type PoseFrame } from "../core/pose";

const LEFT = "#38BDF8";
const RIGHT = "#FBBF24";
const MIDDLE = "#F1F5F9";
const MIN = 0.5;

const color = (a: number, b = a): string => (a % 2 === 1 && b % 2 === 1 ? LEFT : a % 2 === 0 && b % 2 === 0 ? RIGHT : MIDDLE);

export function drawPose(c: CanvasRenderingContext2D, pose: PoseFrame, w: number, h: number): void {
  if (!pose.points.size) return;
  const size = Math.max(2, Math.min(w, h) / 160);
  const at = (k: number): [number, number] | null => {
    const p = pose.points.get(k);
    return p ? [p.x * w, p.y * h] : null;
  };
  const sure = (...keys: number[]): boolean => keys.every((k) => confidence(pose.points.get(k)!) >= MIN);
  c.lineCap = "round";
  for (const [a, b] of EDGES) {
    const [pa, pb] = [at(a), at(b)];
    if (!pa || !pb) continue;
    c.globalAlpha = sure(a, b) ? 1 : 0.28;
    c.strokeStyle = color(a, b);
    c.lineWidth = size;
    c.setLineDash(color(a, b) === RIGHT ? [size * 3, size * 2] : []);
    c.beginPath();
    c.moveTo(...pa);
    c.lineTo(...pb);
    c.stroke();
  }
  c.setLineDash([]);
  for (const k of [11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28]) {
    const p = at(k);
    if (!p) continue;
    c.globalAlpha = sure(k) ? 1 : 0.35;
    c.fillStyle = color(k);
    c.beginPath();
    c.arc(p[0], p[1], size * 1.3, 0, 7);
    c.fill();
  }
  c.globalAlpha = 1;
  const face = [LM.NOSE, LM.LEFT_EAR, LM.RIGHT_EAR].map(at).filter((p) => p !== null);
  const [ls, rs] = [at(LM.LEFT_SHOULDER), at(LM.RIGHT_SHOULDER)];
  if (face.length && ls && rs && sure(LM.NOSE)) {
    const x = face.reduce((s, p) => s + p[0], 0) / face.length;
    const y = face.reduce((s, p) => s + p[1], 0) / face.length;
    c.strokeStyle = MIDDLE;
    c.lineWidth = size;
    c.beginPath();
    c.arc(x, y, Math.max(size * 2, 0.45 * Math.hypot((ls[0] + rs[0]) / 2 - x, (ls[1] + rs[1]) / 2 - y)), 0, 7);
    c.stroke();
  }
}

export function fitCanvas(canvas: HTMLCanvasElement, w: number, h: number): CanvasRenderingContext2D {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  return canvas.getContext("2d")!;
}
