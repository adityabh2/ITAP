/**
 * Main-thread side of the on-device camera models. Only ever loaded with a dynamic import from a PROCTORED attempt,
 * so normal exams and the rest of the app never download it, the worker, the WASM runtime or the models.
 *
 * Inference runs in ./vision.worker (a separate chunk); this module hands it a downscaled frame of the live self-view
 * as an ImageBitmap (transferred, not copied) and gets the detection scores back. Everything is served by this app
 * (same origin, no CDN): the WASM runtime from /mediapipe/wasm and the models from /models.
 */
import type { VisionSample } from "./detection";

export type VisionModels = {
  /** Scores for the current frame, or null when no frame is available. Rejects when the worker fails. */
  detect: (video: HTMLVideoElement) => Promise<VisionSample | null>;
  close: () => void;
};

const FRAME_WIDTH = 480; // the object model works at 320 px; this keeps faces in the distance detectable

type Out = { type: "ready" } | { type: "error"; message: string } | { type: "sample"; faces: number[]; persons: number[]; phones: number[] };

export async function loadVisionModels(): Promise<VisionModels> {
  if (typeof Worker === "undefined" || typeof createImageBitmap === "undefined") throw new Error("this browser has no worker or ImageBitmap support");
  const worker = new Worker(new URL("./vision.worker.ts", import.meta.url));
  let pending: { resolve: (m: Out) => void; reject: (e: Error) => void } | null = null;
  const next = () => new Promise<Out>((resolve, reject) => { pending = { resolve, reject }; });
  worker.onmessage = (e: MessageEvent<Out>) => { const p = pending; pending = null; p?.resolve(e.data); };
  worker.onerror = (e) => { e.preventDefault(); const p = pending; pending = null; p?.reject(new Error(e.message || "worker failed")); };
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    try { worker.postMessage({ type: "close" }); } catch { /* gone */ }
    window.setTimeout(() => worker.terminate(), 500);
  };

  const ready = next();
  worker.postMessage({ type: "init" });
  const first = await ready.catch((e) => { close(); throw e; });
  if (first.type !== "ready") { close(); throw new Error(first.type === "error" ? first.message : "unexpected worker reply"); }

  return {
    async detect(video) {
      if (closed) throw new Error("detector closed");
      if (video.readyState < 2 || !video.videoWidth) return null;
      const scale = Math.min(1, FRAME_WIDTH / video.videoWidth);
      const bitmap = await createImageBitmap(video, {
        resizeWidth: Math.round(video.videoWidth * scale), resizeHeight: Math.round(video.videoHeight * scale), resizeQuality: "low",
      });
      const reply = next();
      worker.postMessage({ type: "frame", bitmap, ts: performance.now() }, [bitmap]);
      const r = await reply;
      if (r.type === "error") throw new Error(r.message);
      if (r.type !== "sample") return null;
      return { t: Date.now(), faces: r.faces, persons: r.persons, phones: r.phones };
    },
    close,
  };
}
