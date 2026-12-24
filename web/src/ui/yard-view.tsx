/** Окно полигона на странице. */
import type { ComponentChildren } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import type { Course } from "../app/course";
import { t } from "../app/i18n";
import type { Yard, YardEvents } from "../three/yard";
import { SceneTools } from "./body-view";
import { Empty } from "./kit";

export function YardView({ course, selected = null, broken, path, events, onReady, children, label }: {
  course: Course; selected?: string | null; broken?: Set<string>; path?: boolean; events?: YardEvents; onReady?: (y: Yard) => void; children?: ComponentChildren; label: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [yard, setYard] = useState<Yard | null>(null);
  const [failed, setFailed] = useState(false);
  // Обработчики меняются при каждой отрисовке, а сцена создаётся один раз.
  const live = useRef(events);
  live.current = events;
  useEffect(() => {
    let [gone, made] = [false, null as Yard | null];
    void import("../three/yard").then(({ Yard }) => {
      if (gone) return;
      made = new Yard(canvas.current!, events ? {
        onSelect: (id) => live.current?.onSelect?.(id), onMove: (...a) => live.current?.onMove?.(...a), onTime: (...a) => live.current?.onTime?.(...a),
      } : {});
      setYard(made);
      onReady?.(made);
    }).catch((e: unknown) => {
      console.warn(e);
      if (!gone) setFailed(true);
    });
    return () => {
      gone = true;
      made?.dispose();
    };
  }, []);
  useEffect(() => yard?.show(course, { selected, broken, path }), [yard, course, selected, broken, path]);
  if (failed) return <div class="scene"><Empty icon="cube" title={t("3D недоступно")} text={t("Браузер отключил графику WebGL. Включите аппаратное ускорение или откройте AI-Coach в другом браузере.")} /></div>;
  return (
    <div class="scene free">
      <canvas ref={canvas} role="img" aria-label={label} />
      {children}
      {events && <SceneTools studio={yard} />}
    </div>
  );
}
