import type { ComponentChildren } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { catalog, type Exercise } from "../core/catalog";
import { EDGES, LM } from "../core/pose";
import { t } from "../app/i18n";
import { ICONS } from "./icons";
import { DEMO_SIZE, demoBox, demoDuration, demoPose } from "../app/sources";

export function Icon({ name, size = 22 }: { name: string; size?: number }) {
  return (
    <svg
      width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: catalog.icons[name] ?? ICONS[name] ?? "" }}
    />
  );
}

export const Logo = ({ size = 36 }: { size?: number }) => (
  <span class="logo" style={{ width: `${size}px`, height: `${size}px` }} aria-hidden="true" dangerouslySetInnerHTML={{ __html: catalog.logo }} />
);

type ButtonProps = {
  children: ComponentChildren;
  icon?: string;
  kind?: "primary" | "danger" | "ghost" | "";
  href?: string;
  onClick?: () => void;
  disabled?: boolean;
  label?: string;
  wide?: boolean;
  pressed?: boolean;
};

export function Button({ children, icon, kind = "", href, onClick, disabled, label, wide, pressed }: ButtonProps) {
  const cls = `btn ${kind} ${wide ? "wide" : ""}`;
  const inner = <>{icon && <Icon name={icon} size={20} />}<span>{children}</span></>;
  if (href) return <a class={cls} href={href} aria-label={label}>{inner}</a>;
  return <button type="button" class={cls} onClick={onClick} disabled={disabled} aria-label={label} aria-pressed={pressed}>{inner}</button>;
}

export const IconButton = ({ icon, label, onClick, disabled }: { icon: string; label: string; onClick: () => void; disabled?: boolean }) => (
  <button type="button" class="icon-btn" aria-label={label} title={label} onClick={onClick} disabled={disabled}><Icon name={icon} /></button>
);

export function Page({ title, subtitle, back, phoneBack, actions, wide, children }: {
  title: string; subtitle?: string; back?: string; phoneBack?: string; actions?: ComponentChildren; wide?: boolean; children: ComponentChildren;
}) {
  useEffect(() => {
    document.title = `${title} — AI-Coach`;
  }, [title]);
  return (
    <main class={`page ${wide ? "full" : ""}`} id="main" tabIndex={-1}>
      <header class="page-head">
        {(back ?? phoneBack) && <a class={`icon-btn ${back ? "" : "phone"}`} href={back ?? phoneBack} aria-label={t("Назад")}><Icon name="back" /></a>}
        <div class="grow"><h1>{title}</h1>{subtitle && <p class="muted">{subtitle}</p>}</div>
        {actions}
      </header>
      {children}
    </main>
  );
}

export const Card = ({ title, children, accent }: { title?: string; children: ComponentChildren; accent?: boolean }) => (
  <section class={`card ${accent ? "accent" : ""}`}>{title && <h2>{title}</h2>}{children}</section>
);

const NOTICE_ICON = { info: "info", warning: "warning", error: "error", ok: "check" };
export const Notice = ({ kind, children, action }: { kind: keyof typeof NOTICE_ICON; children: ComponentChildren; action?: ComponentChildren }) => (
  <div class={`notice ${kind}`} role={kind === "error" ? "alert" : "status"}>
    <Icon name={NOTICE_ICON[kind]} /><div class="grow">{children}</div>{action}
  </div>
);

export const Metric = ({ label, value, note }: { label: string; value: string; note?: string }) => (
  <div class="metric"><span class="muted">{label}</span><strong>{value}</strong>{note && <small>{note}</small>}</div>
);

export const Empty = ({ icon, title, text, children }: { icon: string; title: string; text: string; children?: ComponentChildren }) => (
  <div class="empty"><Icon name={icon} size={40} /><h2>{title}</h2><p class="muted">{text}</p>{children && <div class="row center">{children}</div>}</div>
);

export function Switch({ label, note, checked, onChange }: { label: string; note?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label class="field">
      <span class="grow">{label}{note && <small>{note}</small>}</span>
      <input type="checkbox" role="switch" checked={checked} onChange={(e) => onChange(e.currentTarget.checked)} />
    </label>
  );
}

export function Select<T extends string>({ label, note, value, options, onChange }: {
  label: string; note?: string; value: T; options: [T, string][]; onChange: (v: T) => void;
}) {
  return (
    <label class="field">
      <span class="grow">{label}{note && <small>{note}</small>}</span>
      <select value={value} onChange={(e) => onChange(e.currentTarget.value as T)}>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </select>
    </label>
  );
}

/** Подтверждение необратимого действия. Фокус стоит на отмене. */
export function Confirm({ title, text, action, onYes, onNo }: { title: string; text: string; action: string; onYes: () => void; onNo: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => ref.current?.showModal(), []);
  return (
    <dialog ref={ref} onCancel={onNo} aria-labelledby="confirm-title">
      <h2 id="confirm-title">{title}</h2>
      <p class="muted">{text}</p>
      <div class="row end"><Button onClick={onNo}>{t("Отменить")}</Button><Button kind="danger" onClick={onYes}>{action}</Button></div>
    </dialog>
  );
}

/** Наименьший охват схемы: движения получают одинаковый масштаб и общий пол. */
const REACH_W = 0.62;
const REACH_H = 0.82;
const ASPECT = DEMO_SIZE.width / DEMO_SIZE.height;
function extreme(id: string): number {
  const first = demoPose(id, 0).points;
  let best = 0;
  let far = -1;
  for (let at = 0; at < demoDuration(id) / 3; at += 0.1) {
    let d = 0;
    for (const [k, p] of demoPose(id, at).points) d += Math.hypot(p.x - first.get(k)!.x, p.y - first.get(k)!.y);
    if (d > far) [far, best] = [d, at];
  }
  return best;
}

/** Схема движения из той же кинематической модели, что и в программе для компьютера. */
export function Figure({ exercise, animated }: { exercise: Exercise; animated?: boolean }) {
  const id = exercise.id;
  const [time, setTime] = useState(() => extreme(id));
  useEffect(() => {
    if (!animated || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let handle = 0;
    const start = performance.now();
    const loop = (now: number): void => {
      setTime((now - start) / 1000);
      handle = requestAnimationFrame(loop);
    };
    handle = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(handle);
  }, [animated, id]);
  const b = demoBox(id);
  const [w, h] = [Math.max(b.w, REACH_W) + 0.12, Math.max(b.h, REACH_H) + 0.12];
  const pose = demoPose(id, time);
  const at = (k: number): [number, number] => {
    const p = pose.points.get(k)!;
    return [p.x * ASPECT, p.y];
  };
  const lines = (side: number) =>
    EDGES.filter(([a, c]) => a % 2 === side && c % 2 === side && !(a >= 27 && a <= 28 && c >= 31))
      .map(([a, c]) => `M${at(a).join(" ")}L${at(c).join(" ")}`).join("");
  const middle = [[11, 12], [23, 24]].map(([a, c]) => `M${at(a!).join(" ")}L${at(c!).join(" ")}`).join("");
  const face = [LM.NOSE, LM.LEFT_EAR, LM.RIGHT_EAR].map(at);
  const floor = b.y + b.h + 0.025;
  return (
    <svg class="figure" viewBox={`${b.x + b.w / 2 - w / 2} ${b.y + b.h + 0.06 - h} ${w} ${h}`} role="img" aria-label={`${t("Схема упражнения")}: ${t(exercise.name)}`}>
      <path class="floor" d={`M${b.x + b.w / 2 - w / 2} ${floor}h${w}`} />
      <path class="far" d={lines(0)} /><path class="near" d={lines(1) + middle} />
      <circle cx={(face[0]![0] + face[1]![0] + face[2]![0]) / 3} cy={(face[0]![1] + face[1]![1] + face[2]![1]) / 3} r="0.05" />
    </svg>
  );
}


export function Slider({ label, value, min, max, step, text, onChange, onDone }: {
  label: string; value: number; min: number; max: number; step: number; text?: string; onChange: (v: number) => void; onDone?: () => void;
}) {
  return (
    <label class="slider">
      <span>{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} style={{ "--part": `${((value - min) / (max - min || 1)) * 100}%` }} aria-valuetext={text} onInput={(e) => onChange(Number(e.currentTarget.value))} onChange={onDone} />
      <span aria-hidden="true">{text ?? value}</span>
    </label>
  );
}
