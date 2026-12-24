/** Картинка с итогом подхода. Кадров с камеры на ней нет: только числа и график движения. */
import { catalog, getExercise } from "../core/catalog";
import { amplitude, duration } from "../core/fsm";
import type { SessionRecord } from "../core/session";
import { clock, dateTime, t, value } from "./i18n";

const [W, H, PAD] = [1080, 1350, 80];
const COLOR = { bg: "#0B1018", panel: "#121B27", line: "#243246", text: "#F1F5F9", muted: "#94A3B8", accent: "#38BDF8", soft: "#143247", sport: "#A3E635" };

const mean = (v: number[]): number | null => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : null);

function facts(s: SessionRecord): [string, string][] {
  const done = s.reps.filter((r) => r.status === "complete");
  const notes = s.events.filter((e) => e.category === "deviation").length;
  const rows: [string, string][] = [[t("Длительность"), clock(s.duration_s)]];
  if (getExercise(s.exercise_id).kind !== "hold") {
    rows.push([t("Средняя амплитуда"), value(mean(done.map(amplitude).filter((v) => v !== null)), done[0]?.unit ?? null)]);
    rows.push([t("Среднее повторение"), value(mean(done.map(duration)), "s")]);
  }
  rows.push([t("Отклонения"), String(notes)]);
  return rows;
}

function fitText(c: CanvasRenderingContext2D, text: string, size: number, weight: number, width: number): void {
  let px = size;
  do c.font = `${weight} ${px}px Inter, system-ui, sans-serif`;
  while (c.measureText(text).width > width && (px -= 2) > 20);
}

export async function drawCard(s: SessionRecord): Promise<HTMLCanvasElement> {
  await Promise.all(["400 40px Inter", "600 40px Inter", "700 40px Inter"].map((f) => document.fonts.load(f, "\u0410A1")));
  const logo = new Image();
  logo.src = `data:image/svg+xml,${encodeURIComponent(catalog.logo.replace("<svg ", '<svg width="128" height="128" '))}`;
  await logo.decode();
  const canvas = Object.assign(document.createElement("canvas"), { width: W, height: H });
  const c = canvas.getContext("2d")!;
  const text = (line: string, x: number, y: number, size: number, weight: number, color: string, width = W - 2 * PAD): void => {
    fitText(c, line, size, weight, width);
    c.fillStyle = color;
    c.fillText(line, x, y);
  };
  c.fillStyle = COLOR.bg;
  c.fillRect(0, 0, W, H);
  c.drawImage(logo, PAD, PAD, 96, 96);
  text("AI-Coach", PAD + 120, PAD + 64, 48, 700, COLOR.text);
  c.textAlign = "right";
  text(s.origin === "synthetic" ? t("Демонстрация") : dateTime(s.started_at), W - PAD, PAD + 62, 32, 400, COLOR.muted, 420);
  c.textAlign = "left";

  const hold = getExercise(s.exercise_id).kind === "hold";
  const main = hold ? clock(s.reps.reduce((n, r) => n + duration(r), 0)) : String(s.reps.filter((r) => r.status === "complete").length);
  text(t(getExercise(s.exercise_id).name), PAD, 300, 64, 700, COLOR.text);
  text(main, PAD - 8, 570, 300, 700, COLOR.sport);
  const end = PAD + c.measureText(main).width + 20;
  text(hold ? t("Удержание") : t("Повторения"), end, 570, 52, 600, COLOR.muted, W - PAD - end);

  graph(c, s, 640, 250);
  facts(s).forEach(([label, v], i) => {
    const y = 990 + i * 76;
    text(label, PAD, y, 36, 400, COLOR.muted, 420);
    c.textAlign = "right";
    text(v, W - PAD, y, 36, 600, COLOR.text, 480);
    c.textAlign = "left";
    if (i) {
      c.fillStyle = COLOR.line;
      c.fillRect(PAD, y - 52, W - 2 * PAD, 2);
    }
  });
  text(t("Подсчитано на устройстве, видео никуда не отправлялось"), PAD, H - 60, 28, 400, COLOR.muted);
  return canvas;
}

function graph(c: CanvasRenderingContext2D, s: SessionRecord, top: number, height: number): void {
  const values = s.series.map((p) => p[1]).filter((v) => v !== null);
  c.fillStyle = COLOR.panel;
  c.beginPath();
  c.roundRect(PAD, top, W - 2 * PAD, height, 28);
  c.fill();
  if (values.length < 2) return;
  const [lo, hi, end] = [Math.min(...values), Math.max(...values), s.series.at(-1)![0] || 1];
  const x = (at: number): number => PAD + 30 + ((W - 2 * PAD - 60) * at) / end;
  const y = (v: number): number => top + height - 36 - ((height - 72) * (v - lo)) / (hi - lo || 1);
  c.fillStyle = COLOR.soft;
  for (const r of s.reps) if (r.status === "complete") c.fillRect(x(r.started_at), top + 24, Math.max(2, x(r.ended_at) - x(r.started_at) - 6), height - 48);
  c.strokeStyle = COLOR.accent;
  c.lineWidth = 6;
  c.lineJoin = c.lineCap = "round";
  c.beginPath();
  let gap = true;
  for (const [at, v] of s.series) {
    if (v !== null) c[gap ? "moveTo" : "lineTo"](x(at), y(v));
    gap = v === null;
  }
  c.stroke();
}
