/** Источники кадров: камера и демонстрация. */
import raw from "../generated/demo.json";
import type { Landmark, PoseFrame } from "../core/pose";

export type CameraProblem = "denied" | "missing" | "busy" | "insecure" | "failed";

export class CameraError extends Error {
  constructor(readonly reason: CameraProblem) {
    super(reason);
  }
}

export async function openCamera(facing: "user" | "environment"): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) throw new CameraError(window.isSecureContext ? "missing" : "insecure");
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: false,
      video: { facingMode: { ideal: facing }, width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
    });
  } catch (e) {
    const name = (e as DOMException).name;
    if (name === "NotAllowedError" || name === "SecurityError") throw new CameraError("denied");
    if (name === "NotFoundError" || name === "OverconstrainedError") throw new CameraError("missing");
    if (name === "NotReadableError" || name === "AbortError") {
      // Safari отвечает так же и тогда, когда камеры на устройстве нет.
      const devices = await navigator.mediaDevices.enumerateDevices().catch(() => null);
      throw new CameraError(devices && !devices.some((d) => d.kind === "videoinput") ? "missing" : "busy");
    }
    throw new CameraError("failed");
  }
}

const demo = raw as unknown as {
  fps: number;
  width: number;
  height: number;
  points: number[];
  moves: Record<string, { far: number; expected: number; frames: number[][] }>;
};
export const DEMO_SIZE = { width: demo.width, height: demo.height };

export const demoDuration = (id: string): number => (demo.moves[id]!.frames.length - 1) / demo.fps;
export const demoExpected = (id: string): number => demo.moves[id]!.expected;

/** Поза демонстрации в момент t. Движение повторяется по кругу. */
export function demoPose(id: string, t: number): PoseFrame {
  const move = demo.moves[id]!;
  // Метка кадра анимации бывает чуть раньше начала отсчёта.
  const at = (Math.max(0, t) % demoDuration(id)) * demo.fps;
  const i = Math.min(move.frames.length - 2, Math.floor(at));
  const part = at - i;
  const [a, b] = [move.frames[i]!, move.frames[i + 1]!];
  const points = new Map<number, Landmark>();
  demo.points.forEach((key, n) => {
    const mix = (k: number): number => (a[k]! + (b[k]! - a[k]!) * part) / 10000;
    points.set(key, { x: mix(2 * n), y: mix(2 * n + 1), confidence: key % 2 === 0 && key > 0 ? 0.95 * move.far : 0.95 });
  });
  return { t, points, ...DEMO_SIZE };
}

export interface Box { x: number; y: number; w: number; h: number }
const boxes = new Map<string, Box>();

/** Крайние точки движения в долях высоты кадра. */
export function demoBox(id: string): Box {
  const known = boxes.get(id);
  if (known) return known;
  const aspect = DEMO_SIZE.width / DEMO_SIZE.height;
  let [x0, x1, y0, y1] = [9, -9, 9, -9];
  for (const f of demo.moves[id]!.frames) {
    for (let i = 0; i < f.length; i += 2) {
      const [x, y] = [(f[i]! / 10000) * aspect, f[i + 1]! / 10000];
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
  }
  const b = { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
  boxes.set(id, b);
  return b;
}
