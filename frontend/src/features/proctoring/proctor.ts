/**
 * Proctoring helpers for PROCTORED assessments only. Nothing in this file runs for normal assessments.
 *
 * Browser restrictions here are deterrents, not a lockdown: an ordinary browser cannot stop screenshots,
 * other devices, or OS-level app switching. AI findings are reported as flags for human review with a
 * confidence and explanation; they never sanction anyone automatically (the backend enforces that).
 *
 * The camera models live in ./vision (and @mediapipe/tasks-vision), which is only reached through a dynamic import
 * from startProctorMonitor, so they are a separate chunk that normal exams never download.
 */
import { ApiError, auth } from "@/services/api-client";
import { bandPowerDb, createVisionDebouncer, createVoiceDetector, visionCounts, type IndicatorType, type VisionSample } from "./detection";

export type ProctorEvent = {
  event_type: string;
  source?: "browser" | "ai" | "device";
  confidence?: number;
  explanation?: string;
  details?: Record<string, unknown>;
  duration_ms?: number;
};

export type EventResult = { action: string; occurrence?: number; event_id?: number; snapshot: boolean; status: string };

// ---------------------------------------------------------------- exam session (X-Exam-Session)
//
// Every exam write carries the current exam session token. The server answers 409 `session_superseded` when another
// tab/device took over, 401 `session_expired` after 30 minutes without exam activity (the account stays signed in:
// the runner resumes, which issues a new token) and 429 `rate_limited` with Retry-After when calls come too fast.

type SessionHooks = { token: () => string | null | undefined; renew: () => Promise<boolean> };
let sessionHooks: SessionHooks = { token: () => null, renew: async () => false };

/** The exam runner registers how to read the current session token and how to renew an expired session. */
export function configureExamSession(hooks: SessionHooks) {
  sessionHooks = hooks;
}

export function examSessionHeader(): Record<string, string> {
  return { "X-Exam-Session": sessionHooks.token() ?? "" };
}

/** ApiError plus the server's Retry-After (seconds) on 429. */
export class ExamApiError extends ApiError {
  retryAfter?: number;
  constructor(status: number, detail: unknown, code?: string, retryAfter?: number) {
    super(status, detail, code);
    this.retryAfter = retryAfter;
  }
}

export const isSessionExpired = (e: unknown) => e instanceof ApiError && e.status === 401 && e.code === "session_expired";
export const isRateLimited = (e: unknown) => e instanceof ApiError && e.status === 429;
export const retryAfterMs = (e: unknown) =>
  Math.min(10_000, Math.max(250, ((e instanceof ExamApiError && e.retryAfter) || 1) * 1000));
export const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

type ExamOpts = { method?: string; body?: unknown; headers?: Record<string, string>; form?: FormData };

/**
 * fetch for examination endpoints. Same as the shared api client except that a 401 `session_expired` (the exam
 * session idled out) is NOT a sign-out: it is thrown to the runner, which resumes. Any other 401 still signs out.
 */
export async function examApi<T = any>(path: string, opts: ExamOpts = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers ?? {}) };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(`/api${path}`, { method: opts.method ?? (body ? "POST" : "GET"), headers, body });
  if (!res.ok) {
    let detail: unknown = res.statusText;
    let code: string | undefined;
    try {
      const json = await res.json();
      detail = json.detail;
      if (typeof json.code === "string") code = json.code;
    } catch {
      /* non-JSON error */
    }
    if (res.status === 401 && code !== "session_expired" && auth.token) {
      auth.set(null);
      window.dispatchEvent(new Event("itap:logout"));
    }
    const ra = Number(res.headers.get("Retry-After"));
    throw new ExamApiError(res.status, detail, code, Number.isFinite(ra) && ra > 0 ? ra : undefined);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Run an exam call with the session header; renew an expired session and back off on 429 (bounded retries). */
export async function withExamSession<T>(call: (headers: Record<string, string>) => Promise<T>, attempts = 3): Promise<T> {
  for (let i = 0; ; i++) {
    try {
      return await call(examSessionHeader());
    } catch (e) {
      if (i < attempts && isSessionExpired(e) && (await sessionHooks.renew())) continue;
      if (i < attempts && isRateLimited(e)) { await sleep(retryAfterMs(e)); continue; }
      throw e;
    }
  }
}

export async function requestDevices(): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser cannot access a camera and microphone.");
  return navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: true });
}

export function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((t) => t.stop());
}

/** Live microphone level 0..1 via an analyser; returns a stop function. */
export function watchMicLevel(stream: MediaStream, onLevel: (v: number) => void): () => void {
  const Ctx = window.AudioContext || (window as any).webkitAudioContext;
  if (!Ctx) return () => {};
  const ctx: AudioContext = new Ctx();
  const src = ctx.createMediaStreamSource(stream);
  const an = ctx.createAnalyser();
  an.fftSize = 512;
  src.connect(an);
  const buf = new Uint8Array(an.fftSize);
  let raf = 0;
  const loop = () => {
    an.getByteTimeDomainData(buf);
    let sum = 0;
    for (const b of buf) sum += ((b - 128) / 128) ** 2;
    onLevel(Math.min(1, Math.sqrt(sum / buf.length) * 4));
    raf = requestAnimationFrame(loop);
  };
  loop();
  return () => {
    cancelAnimationFrame(raf);
    ctx.close().catch(() => {});
  };
}

export async function sendEvent(attemptId: number, ev: ProctorEvent, keepalive = false): Promise<EventResult | null> {
  try {
    if (keepalive) {
      // Page is closing: fire-and-forget with keepalive so the event survives navigation.
      fetch(`/api/attempts/${attemptId}/proctoring-events`, {
        method: "POST", keepalive: true,
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${auth.token}`, ...examSessionHeader() },
        body: JSON.stringify({ source: "browser", ...ev }),
      }).catch(() => {});
      return null;
    }
    // Events are evidence for a reviewer, never worth hammering the server for: one back-off retry on 429.
    return await withExamSession((headers) =>
      examApi<EventResult>(`/attempts/${attemptId}/proctoring-events`, { method: "POST", body: { source: "browser", ...ev }, headers }), 1);
  } catch {
    return null;
  }
}

/** Grab a JPEG frame from the live (already authorised) camera stream and upload it. Failures are recorded
 *  as failures â€” the UI never claims a snapshot exists when it doesn't. */
export async function captureSnapshot(attemptId: number, video: HTMLVideoElement | null, eventId?: number) {
  const form = new FormData();
  if (eventId) form.set("event_id", String(eventId));
  try {
    if (!video || video.readyState < 2 || !video.videoWidth) throw new Error("Camera frame not available");
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")!.drawImage(video, 0, 0);
    const blob: Blob | null = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.7));
    if (!blob) throw new Error("Could not encode the frame");
    form.set("capture_ok", "true");
    form.set("file", blob, "snapshot.jpg");
  } catch (e) {
    form.set("capture_ok", "false");
    form.set("failure_reason", e instanceof Error ? e.message : "Capture failed");
  }
  try {
    await withExamSession((headers) => examApi(`/attempts/${attemptId}/snapshots`, { method: "POST", form, headers }), 1);
  } catch {
    /* upload failure: nothing more we can do client-side */
  }
}

// ---------------------------------------------------------------- on-device checks (camera + microphone)

export type MonitorFinding = {
  type: "face_not_visible" | "camera_obstructed" | "detector_unavailable" | IndicatorType;
  confidence?: number;
  explanation: string;
  durationMs?: number;
  details?: Record<string, unknown>;
};

/** What the self-view shows: live counts (null = not measured) and which camera checks are running. */
export type MonitorStatus = {
  engine: "loading" | "models" | "basic";
  faces: number | null;
  persons: number | null;
  phone: boolean | null;
  voice: "quiet" | "speaking" | null;
};

/** Which camera checks exist before the models load (the browser's own face counter, or none). */
export function detectorCapability(): "face" | "obstruction" {
  return "FaceDetector" in window ? "face" : "obstruction";
}

const VISION_INTERVAL_MS = 1000;
const OBSTRUCTION_INTERVAL_MS = 3000;
const VOICE_INTERVAL_MS = 100;
const MODEL_LOAD_TIMEOUT_MS = 45_000;
const NO_FACE_MS = 12_000;

/**
 * Runs every on-device check for a PROCTORED attempt and reports sustained findings through `report`:
 *  - obstruction / very dark camera (frame statistics, always on);
 *  - faces, people and a mobile phone (MediaPipe models, loaded lazily; about one frame per second, paused while the
 *    tab is hidden). If the models cannot load, it keeps the obstruction check (plus the browser's own FaceDetector
 *    where present) and reports one logged-only `detector_unavailable` event. It never blocks the exam;
 *  - sustained speech near the microphone (voice-band energy against a running noise floor; no model).
 * Findings are rate-limited per type; every report is an indicator for human review, never an automatic sanction.
 * Returns a stop function that releases timers, models and the audio context (the stream itself is not stopped).
 */
export function startProctorMonitor(video: HTMLVideoElement, stream: MediaStream, report: (f: MonitorFinding) => void,
  onStatus: (s: MonitorStatus) => void = () => {}): () => void {
  let stopped = false;
  const intervals: number[] = [];
  let status: MonitorStatus = { engine: "loading", faces: null, persons: null, phone: null, voice: null };
  const setStatus = (patch: Partial<MonitorStatus>) => {
    const next = { ...status, ...patch };
    if ((Object.keys(next) as (keyof MonitorStatus)[]).every((k) => next[k] === status[k])) return;
    status = next;
    onStatus(status);
  };
  onStatus(status);
  const lastSent: Record<string, number> = {};
  const emit = (f: MonitorFinding, minGapMs = 30_000) => {
    if (stopped) return;
    const now = Date.now();
    if (lastSent[f.type] !== undefined && now - lastSent[f.type] < minGapMs) return;
    lastSent[f.type] = now;
    report(f);
  };

  // ---- obstruction, plus the browser FaceDetector while (or if) the models are not running
  const canvas = document.createElement("canvas");
  canvas.width = 160;
  canvas.height = 120;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let shapeDetector: any = null;
  try {
    const FD = (window as any).FaceDetector;
    shapeDetector = FD ? new FD({ fastMode: true, maxDetectedFaces: 4 }) : null;
  } catch { shapeDetector = null; }
  let modelsRunning = false;
  let dark = 0, noFace = 0, multi = 0;
  const obstructionTick = async () => {
    if (stopped || !ctx || video.readyState < 2 || document.hidden) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
    let sum = 0, sumSq = 0;
    const n = data.length / 4;
    for (let i = 0; i < data.length; i += 4) {
      const y = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      sum += y;
      sumSq += y * y;
    }
    const mean = sum / n;
    const std = Math.sqrt(Math.max(0, sumSq / n - mean * mean));
    dark = mean < 18 || std < 6 ? dark + 1 : 0;
    if (dark >= 3) {
      emit({ type: "camera_obstructed", confidence: Math.min(0.95, 0.6 + dark * 0.05),
        explanation: `Camera image very dark or uniform for ~${dark * 3}s (brightness ${mean.toFixed(0)}, contrast ${std.toFixed(1)}).` });
    }
    if (modelsRunning || !shapeDetector) return;
    try {
      const faces: unknown[] = await shapeDetector.detect(canvas);
      if (!modelsRunning) setStatus({ faces: faces.length });
      noFace = faces.length === 0 ? noFace + 1 : 0;
      multi = faces.length > 1 ? multi + 1 : 0;
      if (noFace >= 4) emit({ type: "face_not_visible", confidence: Math.min(0.9, 0.5 + noFace * 0.08),
        explanation: `No face detected in ${noFace} consecutive samples (~${noFace * 3}s).` });
      if (multi >= 2) emit({ type: "multiple_faces", confidence: Math.min(0.9, 0.55 + multi * 0.1),
        explanation: `${faces.length} face regions detected in ${multi} consecutive samples.` });
    } catch { /* detector unavailable for this frame */ }
  };
  intervals.push(window.setInterval(obstructionTick, OBSTRUCTION_INTERVAL_MS));

  // ---- camera models (lazy chunk)
  let models: { detect: (v: HTMLVideoElement) => Promise<VisionSample | null>; close: () => void } | null = null;
  let unavailableSent = false;
  const fallBack = (reason: string) => {
    if (stopped) return;
    modelsRunning = false;
    setStatus({ engine: "basic", persons: null, phone: null, faces: shapeDetector ? status.faces : null });
    if (unavailableSent) return;
    unavailableSent = true;
    emit({ type: "detector_unavailable",
      explanation: `On-device person and phone detection could not run (${reason}). Only the obstruction check${shapeDetector ? " and the browser's face count" : ""} ran.` });
  };
  let loadTimer = 0;
  const timeout = new Promise<never>((_, rej) => { loadTimer = window.setTimeout(() => rej(new Error("timed out loading the models")), MODEL_LOAD_TIMEOUT_MS); });
  const loading = import("./vision").then((v) => v.loadVisionModels());
  // If the timeout wins, release the models should they still arrive later.
  timeout.catch(() => loading.then((m) => { if (!modelsRunning || stopped) m.close(); }, () => {}));
  Promise.race([loading, timeout]).then((m) => {
    window.clearTimeout(loadTimer);
    if (stopped) { m.close(); return; }
    models = m;
    modelsRunning = true;
    setStatus({ engine: "models" });
    const debounce = createVisionDebouncer();
    let noFaceSince: number | null = null;
    let failures = 0;
    let busy = false;
    const tick = async () => {
      // Paused while the tab is hidden; a slow device simply skips ticks while the previous frame is in the worker.
      if (stopped || !models || busy || document.hidden) return;
      busy = true;
      try {
        const s = await models.detect(video);
        if (!s || stopped) return;
        failures = 0;
        const c = visionCounts(s);
        setStatus({ faces: c.faces, persons: c.persons, phone: c.phone });
        for (const f of debounce(s)) {
          emit({ type: f.type, confidence: f.confidence, explanation: f.explanation, durationMs: f.durationMs, details: f.details });
        }
        // Nobody in front of the camera for a sustained period (kept from the earlier check, now from the models).
        noFaceSince = c.faces === 0 && c.persons === 0 ? noFaceSince ?? s.t : null;
        if (noFaceSince !== null && s.t - noFaceSince >= NO_FACE_MS) {
          emit({ type: "face_not_visible", confidence: 0.7, durationMs: s.t - noFaceSince,
            explanation: `No face or person detected for ${Math.round((s.t - noFaceSince) / 1000)} s.` });
        }
      } catch (e) {
        if (++failures >= 5) { // the runtime keeps failing (GPU / memory): drop it and keep the basic checks
          models?.close();
          models = null;
          fallBack(e instanceof Error ? e.message.slice(0, 160) : "detector error");
        }
      } finally {
        busy = false;
      }
    };
    intervals.push(window.setInterval(tick, VISION_INTERVAL_MS));
  }).catch((e) => {
    window.clearTimeout(loadTimer);
    fallBack(e instanceof Error ? e.message.slice(0, 160) : "unknown error");
  });

  // ---- microphone: sustained speech (no model, no download)
  let audioCtx: AudioContext | null = null;
  const Ctx = window.AudioContext || (window as any).webkitAudioContext;
  const audioTracks = stream.getAudioTracks();
  if (Ctx && audioTracks.length) {
    try {
      const ac: AudioContext = new Ctx();
      audioCtx = ac;
      const src = ac.createMediaStreamSource(new MediaStream(audioTracks));
      const an = ac.createAnalyser();
      an.fftSize = 2048;
      an.smoothingTimeConstant = 0.5;
      src.connect(an);
      const spectrum = new Float32Array(an.frequencyBinCount);
      const voice = createVoiceDetector();
      intervals.push(window.setInterval(() => {
        if (stopped) return;
        if (ac.state === "suspended") ac.resume().catch(() => {});
        an.getFloatFrequencyData(spectrum);
        const { band, total } = bandPowerDb(spectrum, ac.sampleRate, an.fftSize);
        const r = voice.push(Date.now(), band, total);
        setStatus({ voice: r.speaking ? "speaking" : "quiet" });
        if (r.finding) {
          emit({ type: "voice_detected", confidence: r.finding.confidence, explanation: r.finding.explanation,
            durationMs: r.finding.durationMs, details: r.finding.details }, 45_000);
        }
      }, VOICE_INTERVAL_MS));
    } catch { /* no audio analysis in this browser; the device overlay still requires a live microphone */ }
  }

  return () => {
    stopped = true;
    window.clearTimeout(loadTimer);
    intervals.forEach((t) => window.clearInterval(t));
    models?.close();
    models = null;
    audioCtx?.close().catch(() => {});
  };
}

/** Optional continuous recording (only when enabled by the assessment AND consented to by the candidate). */
export function startRecording(attemptId: number, stream: MediaStream): () => void {
  if (typeof MediaRecorder === "undefined") return () => {};
  let chunk = 0;
  const rec = new MediaRecorder(stream, { mimeType: MediaRecorder.isTypeSupported("video/webm") ? "video/webm" : undefined });
  rec.ondataavailable = (e) => {
    if (!e.data.size) return;
    const form = new FormData();
    form.set("chunk_no", String(chunk++));
    form.set("file", e.data, `chunk-${chunk}.webm`);
    examApi(`/attempts/${attemptId}/recordings`, { method: "POST", form, headers: examSessionHeader() }).catch(() => {});
  };
  rec.start(30_000);
  return () => {
    if (rec.state !== "inactive") rec.stop();
  };
}
