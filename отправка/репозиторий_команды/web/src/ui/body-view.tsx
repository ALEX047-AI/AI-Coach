/** Трёхмерная фигура на странице. Графика загружается отдельным файлом; без WebGL остаётся плоская схема. */
import type { ComponentChildren } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { getExercise } from "../core/catalog";
import { t } from "../app/i18n";
import type { Studio, StudioOptions, StudioState } from "../three/studio";
import { Figure, Icon } from "./kit";

export const calm = (): boolean => matchMedia("(prefers-reduced-motion: reduce)").matches;

export function BodyView({ state, options, label, tools, free, onReady, children }: {
  state: Partial<StudioState>; options?: StudioOptions; label: string; tools?: boolean; free?: boolean; onReady?: (s: Studio) => void; children?: ComponentChildren;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [studio, setStudio] = useState<Studio | null>(null);
  const [flat, setFlat] = useState(false);
  useEffect(() => {
    let [gone, made] = [false, null as Studio | null];
    void import("../three/studio").then(({ Studio }) => (gone ? null : Studio.create(canvas.current!, { ...options, ...state }))).then((s) => {
      if (!s) return;
      if (gone) return s.dispose();
      made = s;
      setStudio(s);
      onReady?.(s);
    }).catch((e: unknown) => {
      if (gone) return;
      console.warn(e);
      setFlat(true);
    });
    return () => {
      gone = true;
      made?.dispose();
    };
  }, []);
  useEffect(() => studio?.set(state), [studio, JSON.stringify(state)]);
  const exercise = state.exercise ? getExercise(state.exercise) : null;
  return (
    <div class={`scene ${free ? "free" : ""}`}>
      {flat ? <Figure exercise={exercise ?? getExercise("squat")} animated /> : <canvas ref={canvas} role="img" aria-label={label} />}
      {children}
      {tools && !flat && <SceneTools studio={studio} />}
    </div>
  );
}

export const ToolButton = ({ icon, label, onClick, pressed, disabled }: { icon: string; label: string; onClick: () => void; pressed?: boolean; disabled?: boolean }) => (
  <button type="button" class="icon-btn" aria-label={label} title={label} aria-pressed={pressed} disabled={disabled} onClick={onClick}><Icon name={icon} /></button>
);

export function SceneTools({ studio }: { studio: Pick<Studio, "viewer"> | null }) {
  const v = studio?.viewer;
  return (
    <div class="scene-tools">
      <ToolButton icon="zoom_in" label={t("Приблизить")} onClick={() => v?.zoom(0.8)} />
      <ToolButton icon="zoom_out" label={t("Отдалить")} onClick={() => v?.zoom(1.25)} />
      <ToolButton icon="turn_left" label={t("Повернуть влево")} onClick={() => v?.turn(-Math.PI / 6)} />
      <ToolButton icon="turn_right" label={t("Повернуть вправо")} onClick={() => v?.turn(Math.PI / 6)} />
      <ToolButton icon="center" label={t("Вернуть вид")} onClick={() => v?.reset()} />
    </div>
  );
}
