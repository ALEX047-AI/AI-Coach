/** Двойник: трёхмерная фигура повторяет движения человека перед камерой или показывает демонстрацию. */
import { useEffect, useRef } from "preact/hooks";

import { MUSCLES, WORK } from "../app/muscles";
import { t } from "../app/i18n";
import type { Trainer } from "../app/trainer";
import { BodyView } from "./body-view";

/** Подсветка работающих мышц упражнения. */
export function workColors(exercise: string | null): Record<string, { color: string; glow: number }> {
  if (!exercise) return {};
  const [main, help] = WORK[exercise]!;
  return Object.fromEntries([...main.map((m) => [m, { color: MUSCLES[m]!.color, glow: 0.3 }]), ...help.map((m) => [m, { color: mixGrey(MUSCLES[m]!.color), glow: 0.04 }])]);
}
function mixGrey(hex: string): string {
  const n = parseInt(hex.slice(1), 16);
  return `#${[n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * 0.45 + 110).toString(16).padStart(2, "0")).join("")}`;
}

export function Twin({ trainer, exercise }: { trainer: Trainer; exercise: string }) {
  const stop = useRef(false);
  useEffect(() => () => void (stop.current = true), []);
  return (
    <BodyView label={t("Трёхмерный двойник")} state={{ exercise, colors: workColors(exercise), playing: false }} options={{ shift: (_, h) => (trainer.demo ? [0, -h * 0.1] : [0, 0]) }}
      onReady={(studio) => {
        // Без видеокарты распознавание важнее: двойник отобрал бы у него процессор.
        if (!trainer.demo && studio.viewer.software) return void (studio.canvas.closest<HTMLElement>(".twin")?.setAttribute("hidden", ""));
        void import("../three/mirror").then(({ Smooth, toJoints }) => {
          const smooth = new Smooth();
          let seen = 0;
          const loop = (): void => {
            if (stop.current) return;
            requestAnimationFrame(loop);
            if (trainer.demo) studio.time = trainer.moving ? trainer.demoClock : 0;
            else if (trainer.world && trainer.world.t !== seen) {
              seen = trainer.world.t;
              studio.pose = smooth.next(toJoints(trainer.world.points), seen);
            }
          };
          loop();
        });
      }} />
  );
}
