/** Распознавание позы MediaPipe прямо в браузере. Файлы лежат рядом с приложением. */
import type { PoseLandmarker } from "@mediapipe/tasks-vision";
import type { PoseFrame } from "../core/pose";

export interface Detector {
  name: string;
  modelId: string;
  detect(image: HTMLVideoElement | HTMLCanvasElement, t: number, width: number, height: number): PoseFrame;
  close(): void;
}

const base = (): string => new URL("vision/", document.baseURI).href;
/** Без WebGL распознавание не работает даже на процессоре: через него MediaPipe читает кадр. */
export class NoGraphics extends Error {}

let cached: { model: string; landmarker: PoseLandmarker; name: string; renderer: string } | null = null;
let clockMs = 0;

/** Модель грузится один раз и остаётся в памяти до смены в настройках. */
export async function createDetector(model: string): Promise<Detector> {
  if (cached?.model !== model) {
    const renderer = graphics();
    if (renderer === null) throw new NoGraphics("WebGL2");
    cached?.landmarker.close();
    cached = null;
    const { PoseLandmarker } = await import("@mediapipe/tasks-vision");
    const files = { wasmLoaderPath: `${base()}vision_wasm_internal.js`, wasmBinaryPath: `${base()}vision_wasm_internal.wasm` };
    const make = (delegate: "GPU" | "CPU"): Promise<PoseLandmarker> =>
      PoseLandmarker.createFromOptions(files, {
        baseOptions: { modelAssetPath: `${base()}${model}.task`, delegate },
        runningMode: "VIDEO",
        numPoses: 1,
        minPoseDetectionConfidence: 0.5,
        minPosePresenceConfidence: 0.5,
        minTrackingConfidence: 0.5,
      });
    // Программная отрисовка вместо видеокарты медленнее расчёта на процессоре.
    let delegate: "GPU" | "CPU" = /swiftshader|llvmpipe|software/i.test(renderer) ? "CPU" : "GPU";
    let landmarker: PoseLandmarker;
    try {
      landmarker = await make(delegate);
    } catch (e) {
      if (delegate === "CPU") throw e;
      delegate = "CPU"; // драйвер видеокарты не подошёл
      landmarker = await make(delegate);
    }
    cached = { model, landmarker, renderer, name: `mediapipe-web/${delegate.toLowerCase()}` };
  }
  const { landmarker, name, renderer } = cached;
  let last = -Infinity;
  let shift = 0;
  return {
    name,
    modelId: model,
    detect(image, t, width, height) {
      // MediaPipe требует строго растущих меток на всё время жизни объекта, а новый сеанс начинается с нуля.
      if (last === -Infinity) shift = clockMs + 1000 - t * 1000;
      last = Math.max(last + 1, t * 1000 + shift);
      clockMs = last;
      let result;
      try {
        result = landmarker.detectForVideo(image, last);
      } catch (e) {
        cached = null; // после сбоя объект не восстанавливается, следующая попытка создаёт новый
        // Firefox без видеокарты: MediaPipe не принимает его программную графику.
        throw /llvmpipe/i.test(renderer) ? new NoGraphics(renderer) : e;
      }
      const points = new Map();
      result.landmarks[0]?.forEach((p, i) => points.set(i, { x: p.x, y: p.y, confidence: p.visibility ?? null }));
      const body = result.worldLandmarks[0];
      const world = body && Float32Array.from(body.flatMap((p) => [p.x, p.y, p.z]));
      result.close?.();
      return { t, width, height, points, ...(world ? { world } : {}) };
    },
    close() {
      last = -Infinity;
    },
  };
}

/** Название видеокарты или null, если браузер не даёт WebGL 2. */
function graphics(): string | null {
  const gl = document.createElement("canvas").getContext("webgl2");
  if (!gl) return null;
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return name;
}
