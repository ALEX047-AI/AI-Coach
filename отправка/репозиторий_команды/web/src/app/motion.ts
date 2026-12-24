/** Объёмная запись движения: по ней отчёт показывает подход трёхмерной фигурой. Изображения в записи нет. */

/** 33 точки распознавания, по три числа в метрах; начало — середина таза. */
export type World = ArrayLike<number>;
/** Точки, из которых собирается фигура: без глаз, рта и пяток. */
const POINTS = [0, 7, 8, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 23, 24, 25, 26, 27, 28, 31, 32];
export const REPLAY_FPS = 12;
/** Дольше десяти минут подход не записывается. */
const MAX_FRAMES = REPLAY_FPS * 600;

export interface Motion {
  /** Номер подхода. */
  id: string;
  fps: number;
  /** Миллиметры, int16, base64. */
  data: string;
}

export class Tape {
  private readonly frames: Int16Array[] = [];
  private zero: number | null = null;

  /** Кадры ложатся на равномерную сетку времени: пропуск повторяет последнюю позу. */
  add(t: number, world: World | undefined): void {
    this.zero ??= t;
    const n = Math.floor((t - this.zero) * REPLAY_FPS);
    if (!world || n < this.frames.length || n >= MAX_FRAMES) return;
    const f = new Int16Array(POINTS.length * 3);
    POINTS.forEach((k, i) => {
      for (let a = 0; a < 3; a++) f[i * 3 + a] = Math.max(-32000, Math.min(32000, Math.round(world[k * 3 + a]! * 1000)));
    });
    while (this.frames.length <= n) this.frames.push(f);
  }

  toMotion(id: string): Motion | null {
    if (this.frames.length < REPLAY_FPS) return null;
    const bytes = new Uint8Array(this.frames.length * POINTS.length * 6);
    this.frames.forEach((f, n) => bytes.set(new Uint8Array(f.buffer), n * POINTS.length * 6));
    let text = "";
    for (let k = 0; k < bytes.length; k += 8192) text += String.fromCharCode(...bytes.subarray(k, k + 8192));
    return { id, fps: REPLAY_FPS, data: btoa(text) };
  }
}

export function unpack(m: Motion): World[] {
  const bytes = Uint8Array.from(atob(m.data), (c) => c.charCodeAt(0));
  const size = POINTS.length * 3;
  const all = new Int16Array(bytes.buffer, 0, bytes.length >> 1);
  return Array.from({ length: Math.floor(all.length / size) }, (_, f) => {
    const w = new Float32Array(99);
    POINTS.forEach((k, i) => {
      for (let a = 0; a < 3; a++) w[k * 3 + a] = all[f * size + i * 3 + a]! / 1000;
    });
    return w;
  });
}
