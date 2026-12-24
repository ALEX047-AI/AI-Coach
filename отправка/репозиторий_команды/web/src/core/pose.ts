/** Точки тела и кадр позы. Нумерация BlazePose, как в ядре на Python. */

export const LM = {
  NOSE: 0, LEFT_EAR: 7, RIGHT_EAR: 8,
  LEFT_SHOULDER: 11, RIGHT_SHOULDER: 12, LEFT_ELBOW: 13, RIGHT_ELBOW: 14, LEFT_WRIST: 15, RIGHT_WRIST: 16,
  LEFT_HIP: 23, RIGHT_HIP: 24, LEFT_KNEE: 25, RIGHT_KNEE: 26, LEFT_ANKLE: 27, RIGHT_ANKLE: 28,
  LEFT_HEEL: 29, RIGHT_HEEL: 30, LEFT_FOOT_INDEX: 31, RIGHT_FOOT_INDEX: 32,
} as const;

/** Линии скелета. Голова рисуется отдельно, пальцы в измерениях не участвуют. */
export const EDGES: readonly (readonly [number, number])[] = [
  [11, 12], [23, 24], [11, 23], [12, 24], [11, 13], [13, 15], [12, 14], [14, 16],
  [23, 25], [25, 27], [24, 26], [26, 28], [27, 29], [29, 31], [27, 31], [28, 30], [30, 32], [28, 32],
];

export interface Landmark {
  x: number;
  y: number;
  /** null: модель не сообщила видимость, точка считается уверенной. */
  confidence: number | null;
}

export interface PoseFrame {
  t: number;
  /** Пустая карта означает, что человек не найден. */
  points: Map<number, Landmark>;
  width: number;
  height: number;
  /** Объёмные точки в метрах для трёхмерной фигуры. В измерениях не участвуют. */
  world?: ArrayLike<number>;
}

export const confidence = (p: Landmark): number => p.confidence ?? 1;

export function joint(side: "left" | "right", name: string): number {
  return LM[`${side.toUpperCase()}_${name.toUpperCase()}` as keyof typeof LM];
}

/** Формат ai-coach/pose-sequence, общий с программой для компьютера. */
export interface PoseSequence {
  schema: "ai-coach/pose-sequence";
  version: 1;
  label: string;
  exercise_id: string;
  source: string;
  width: number;
  height: number;
  frames: { t: number; p: Record<string, [number, number, number | null]> }[];
}

export function decode(data: PoseSequence): PoseFrame[] {
  return data.frames.map((f) => ({
    t: f.t,
    width: data.width,
    height: data.height,
    points: new Map(Object.entries(f.p).map(([k, [x, y, c]]) => [Number(k), { x, y, confidence: c }])),
  }));
}
