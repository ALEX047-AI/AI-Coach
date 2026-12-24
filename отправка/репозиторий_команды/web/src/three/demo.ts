/** Демонстрация: трёхмерное движение снимается воображаемой камерой, и его считает тот же алгоритм, что и человека. */
import type { PoseFrame } from "../core/pose";
import { moveAt, MOVES } from "./moves";
import { project } from "./project";

export const demoFrame = (id: string, t: number): PoseFrame => project(moveAt(id, t).joints, MOVES[id]!.view, t);
