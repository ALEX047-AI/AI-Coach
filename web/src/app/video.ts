/** Разбор видеофайла. Файл читается с устройства и никуда не отправляется. */
import { type Motion, Tape } from "./motion";
import { getExercise } from "../core/catalog";
import { AnalysisSession, type AnalysisFrame, type SessionRecord } from "../core/session";
import { createDetector, NoGraphics } from "./detector";
import { drawPose, fitCanvas } from "./draw";

export class VideoError extends Error {
  constructor(readonly reason: "format" | "model" | "graphics" | "empty") {
    super(reason);
  }
}

export interface VideoProgress {
  part: number;
  frame: AnalysisFrame;
}

/** Предел обработки: чаще движение не меняется заметно, а время растёт. */
const MAX_FPS = 30;

function event(target: EventTarget, name: string, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const done = (): void => {
      target.removeEventListener(name, ok);
      target.removeEventListener("error", bad);
      signal.removeEventListener("abort", stop);
    };
    const ok = (): void => (done(), resolve());
    const bad = (): void => (done(), reject(new VideoError("format")));
    const stop = (): void => (done(), reject(signal.reason as Error));
    target.addEventListener(name, ok);
    target.addEventListener("error", bad);
    signal.addEventListener("abort", stop);
  });
}

/**
 * Кадры берутся перемоткой с шагом 1/30 с, а не воспроизведением: на медленном устройстве разбор идёт
 * дольше, но кадры не теряются и счёт от скорости устройства не зависит.
 */
export async function analyzeVideo(
  file: File,
  exerciseId: string,
  model: string,
  canvas: HTMLCanvasElement,
  signal: AbortSignal,
  onProgress: (p: VideoProgress) => void,
): Promise<{ record: SessionRecord; motion: Motion | null }> {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.muted = video.playsInline = true;
  video.preload = "auto";
  // Safari на iPhone отдаёт кадры только у видео на странице и только после начала воспроизведения.
  video.className = "source";
  document.body.append(video);
  try {
    const ready = event(video, "loadeddata", signal);
    video.src = url;
    const started = video.play().then(() => video.pause(), () => undefined);
    await ready;
    await started;
    const detector = await createDetector(model).catch((e: unknown) => {
      console.error(e);
      throw new VideoError(e instanceof NoGraphics ? "graphics" : "model");
    });
    const length = Number.isFinite(video.duration) ? video.duration : await realDuration(video, signal);
    const session = new AnalysisSession(getExercise(exerciseId));
    const tape = new Tape();
    const [w, h] = [video.videoWidth, video.videoHeight];
    if (!w || !h) throw new VideoError("format");
    for (let i = 0; i / MAX_FPS < length; i++) {
      signal.throwIfAborted();
      const t = i / MAX_FPS;
      if (Math.abs(video.currentTime - t) > 1e-4) {
        const sought = event(video, "seeked", signal);
        video.currentTime = t;
        await sought;
      }
      const c = fitCanvas(canvas, w, h);
      c.drawImage(video, 0, 0, w, h);
      let pose;
      try {
        pose = detector.detect(canvas, t, w, h);
      } catch (e) {
        console.error(e);
        throw new VideoError(e instanceof NoGraphics ? "graphics" : "model");
      }
      const frame = session.process(pose);
      tape.add(t, pose.world);
      drawPose(c, frame.pose, w, h);
      onProgress({ part: Math.min(1, t / length), frame });
      if (i % 5 === 0) await new Promise((r) => setTimeout(r)); // экран успевает обновиться
    }
    session.finish();
    detector.close();
    if (session.duration < 1) throw new VideoError("empty");
    const record = session.toRecord({ origin: "video", detector: detector.name, model_id: model, source_label: file.name });
    return { record, motion: tape.toMotion(record.id) };
  } finally {
    video.removeAttribute("src");
    video.load();
    video.remove();
    URL.revokeObjectURL(url);
  }
}

/** WebM из MediaRecorder не содержит длительности, браузер узнаёт её после перемотки в конец. */
async function realDuration(video: HTMLVideoElement, signal: AbortSignal): Promise<number> {
  const known = event(video, "durationchange", signal);
  video.currentTime = 1e7;
  await known;
  const end = Number.isFinite(video.duration) ? video.duration : video.currentTime;
  const back = event(video, "seeked", signal);
  video.currentTime = 0;
  await back;
  return end;
}
