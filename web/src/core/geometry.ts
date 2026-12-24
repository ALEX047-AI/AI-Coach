/** Геометрия на плоскости кадра. Некорректный вход даёт null, а не ноль. Порт biomechanics/geometry.py. */

export type Point = readonly [number, number];
export type Maybe<T> = T | null;
export const EPS = 1e-9;
const DEG = 180 / Math.PI;

export const finite = (p: Maybe<Point> | undefined): p is Point =>
  p != null && Number.isFinite(p[0]) && Number.isFinite(p[1]);
export const vector = (a: Point, b: Point): Point => [b[0] - a[0], b[1] - a[1]];
export const dot = (u: Point, v: Point): number => u[0] * v[0] + u[1] * v[1];
export const cross = (u: Point, v: Point): number => u[0] * v[1] - u[1] * v[0];
export const norm = (u: Point): number => Math.hypot(u[0], u[1]);
const degenerate = (u: Point): boolean => !Number.isFinite(norm(u)) || norm(u) < EPS;

export function distance(a?: Maybe<Point>, b?: Maybe<Point>): Maybe<number> {
  return finite(a) && finite(b) ? norm(vector(a, b)) : null;
}

export function midpoint(a?: Maybe<Point>, b?: Maybe<Point>): Maybe<Point> {
  return finite(a) && finite(b) ? [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] : null;
}

export function angleBetween(u: Point, v: Point): Maybe<number> {
  if (degenerate(u) || degenerate(v)) return null;
  return Math.atan2(Math.abs(cross(u, v)), dot(u, v)) * DEG;
}

export function angleAt(a: Maybe<Point>, vertex: Maybe<Point>, c: Maybe<Point>): Maybe<number> {
  if (!finite(a) || !finite(vertex) || !finite(c)) return null;
  return angleBetween(vector(vertex, a), vector(vertex, c));
}

export function inclinationFromVertical(lower: Maybe<Point>, upper: Maybe<Point>): Maybe<number> {
  return finite(lower) && finite(upper) ? angleBetween(vector(lower, upper), [0, -1]) : null;
}

export function relative(value: Maybe<number>, reference: Maybe<number>): Maybe<number> {
  if (value === null || reference === null || !Number.isFinite(value) || !Number.isFinite(reference)) return null;
  return Math.abs(reference) < EPS ? null : value / reference;
}

export function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid]! : (s[mid - 1]! + s[mid]!) / 2;
}
