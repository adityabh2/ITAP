/**
 * Web Worker running the on-device camera models (MediaPipe Tasks Vision) off the main thread, so inference (a few
 * hundred ms per frame on CPU) never stalls the exam UI. Built by Vite as a classic (IIFE) worker: MediaPipe loads its
 * same-origin WASM loader with importScripts. Only frames handed over by ./vision are processed; nothing is uploaded.
 *
 * Messages in:  {type: "init"} | {type: "frame", bitmap: ImageBitmap, ts: number} | {type: "close"}
 * Messages out: {type: "ready"} | {type: "error", message} | {type: "sample", faces, persons, phones}
 */
import "./worker-guard"; // first: same-origin requests only (blocks the library's built-in usage logging)
import { FaceDetector, FilesetResolver, ObjectDetector } from "@mediapipe/tasks-vision";

const WASM_BASE = "/mediapipe/wasm";
const OBJECT_MODEL = "/models/efficientdet_lite0.tflite";
const FACE_MODEL = "/models/blaze_face_short_range.tflite";

type In = { type: "init" } | { type: "frame"; bitmap: ImageBitmap; ts: number } | { type: "close" };
const scope = self as unknown as { postMessage: (m: unknown) => void; onmessage: ((e: MessageEvent<In>) => void) | null; close: () => void };

let objects: ObjectDetector | null = null;
let faces: FaceDetector | null = null;
let lastTs = 0;

async function init() {
  const fileset = await FilesetResolver.forVisionTasks(WASM_BASE);
  [objects, faces] = await Promise.all([
    ObjectDetector.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: OBJECT_MODEL, delegate: "CPU" },
      runningMode: "VIDEO", scoreThreshold: 0.3, maxResults: 10, categoryAllowlist: ["person", "cell phone"],
    }),
    FaceDetector.createFromOptions(fileset, {
      baseOptions: { modelAssetPath: FACE_MODEL, delegate: "CPU" },
      runningMode: "VIDEO", minDetectionConfidence: 0.5,
    }),
  ]);
}

function closeAll() {
  try { objects?.close(); } catch { /* already closed */ }
  try { faces?.close(); } catch { /* already closed */ }
  objects = faces = null;
}

scope.onmessage = async (e) => {
  const msg = e.data;
  if (msg.type === "init") {
    try {
      await init();
      scope.postMessage({ type: "ready" });
    } catch (err) {
      scope.postMessage({ type: "error", message: err instanceof Error ? err.message : String(err) });
    }
  } else if (msg.type === "frame") {
    try {
      if (!objects || !faces) throw new Error("models not ready");
      const ts = Math.max(msg.ts, lastTs + 1); // VIDEO mode needs strictly increasing timestamps
      lastTs = ts;
      const persons: number[] = [];
      const phones: number[] = [];
      for (const d of objects.detectForVideo(msg.bitmap, ts).detections) {
        const c = d.categories[0];
        if (c?.categoryName === "person") persons.push(c.score);
        else if (c?.categoryName === "cell phone") phones.push(c.score);
      }
      const faceScores = faces.detectForVideo(msg.bitmap, ts).detections.map((d) => d.categories[0]?.score ?? 0);
      scope.postMessage({ type: "sample", faces: faceScores, persons, phones });
    } catch (err) {
      scope.postMessage({ type: "error", message: err instanceof Error ? err.message : String(err) });
    } finally {
      msg.bitmap.close();
    }
  } else if (msg.type === "close") {
    closeAll();
    scope.close();
  }
};
