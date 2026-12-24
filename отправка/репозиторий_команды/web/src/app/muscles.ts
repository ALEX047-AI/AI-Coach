/** Мышцы на трёхмерной фигуре и их участие в упражнениях. Общеизвестная анатомия, а не измерение нагрузки. */
export interface Muscle { title: string; role: string; color: string }

export const MUSCLES: Record<string, Muscle> = {
  chest: { title: "Грудные", role: "Сводят руки перед собой и толкают вперёд.", color: "#FF6B6B" },
  delts: { title: "Дельтовидные", role: "Поднимают руку вперёд, в сторону и вверх.", color: "#FF9F43" },
  biceps: { title: "Бицепсы", role: "Сгибают руку в локте.", color: "#FFD43B" },
  triceps: { title: "Трицепсы", role: "Разгибают руку в локте.", color: "#A9E34B" },
  forearms: { title: "Предплечья", role: "Держат предмет и управляют кистью.", color: "#38D9A9" },
  traps: { title: "Трапециевидные", role: "Поднимают и сводят лопатки.", color: "#9775FA" },
  lats: { title: "Широчайшие", role: "Тянут руку вниз и назад.", color: "#DA77F2" },
  abs: { title: "Прямая мышца живота", role: "Сгибает корпус и не даёт пояснице прогнуться.", color: "#3BC9DB" },
  obliques: { title: "Косые мышцы живота", role: "Поворачивают корпус и удерживают его ровно.", color: "#4DABF7" },
  lower_back: { title: "Разгибатели спины", role: "Держат спину прямой при наклоне.", color: "#F783AC" },
  glutes: { title: "Ягодичные", role: "Разгибают бедро: подъём из приседа и мостика.", color: "#FF8787" },
  quads: { title: "Квадрицепсы", role: "Разгибают ногу в колене.", color: "#FFC078" },
  hamstrings: { title: "Задняя поверхность бедра", role: "Сгибает колено и помогает разогнуть бедро.", color: "#8CE99A" },
  adductors: { title: "Приводящие", role: "Сводят бёдра и удерживают колени.", color: "#66D9E8" },
  calves: { title: "Икроножные", role: "Поднимают на носки и отталкивают при беге.", color: "#74C0FC" },
  tibialis: { title: "Передняя большеберцовая", role: "Поднимает носок и смягчает приземление.", color: "#B197FC" },
};
export type MuscleId = keyof typeof MUSCLES;

/** Первые — основные, вторые — помогают. */
export const WORK: Record<string, [string[], string[]]> = {
  squat: [["quads", "glutes"], ["hamstrings", "adductors", "lower_back", "calves"]],
  push_up: [["chest", "triceps"], ["delts", "abs", "obliques"]],
  lunge: [["quads", "glutes"], ["hamstrings", "adductors", "calves"]],
  plank: [["abs", "obliques"], ["delts", "lower_back", "glutes"]],
  lateral_raise: [["delts"], ["traps", "forearms"]],
  biceps_curl: [["biceps"], ["forearms", "delts"]],
  overhead_raise: [["delts"], ["traps", "triceps"]],
  torso_bend: [["lower_back", "hamstrings"], ["glutes"]],
  knee_raise: [["quads", "abs"], ["glutes", "calves"]],
  jumping_jack: [["calves", "delts"], ["quads", "adductors", "glutes"]],
  glute_bridge: [["glutes", "hamstrings"], ["lower_back", "abs"]],
  calf_raise: [["calves"], ["tibialis"]],
};
export const share = (exercise: string, muscle: string): number => (WORK[exercise]?.[0].includes(muscle) ? 1 : WORK[exercise]?.[1].includes(muscle) ? 0.4 : 0);
export const usedIn = (muscle: string): string[] => Object.keys(WORK).filter((e) => share(e, muscle) === 1);
