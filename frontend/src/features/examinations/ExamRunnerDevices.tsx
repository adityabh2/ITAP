/**
 * Proctored-mode preflight: browser support, camera and microphone permission, real streams, a live preview bound to
 * the actual stream and a microphone level meter driven by an AnalyserNode on the actual audio track. Nothing here
 * runs for normal assessments. No recording or upload happens here; the device-check request only records the
 * candidate's consent and which devices worked.
 */
import { AlertTriangle, Camera, CheckCircle2, Globe, Mic, RefreshCw, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Checkbox, ErrorBox } from "@/components/ui";
import { post } from "@/services/api-client";
import { cn } from "@/utils";
import { detectorCapability, stopStream } from "@/features/proctoring/proctor";
import { useExamHome } from "./useExamHome";

/** RMS level (0..1, scaled) above which the microphone counts as picking up real input. */
export const MIC_THRESHOLD = 0.08;
const MIC_FRAMES_NEEDED = 4; // consecutive 50 ms samples above the threshold (~0.2 s of voice)

export type Check = "pending" | "passed" | "failed";

export function browserSupport(): string | null {
  if (typeof window === "undefined") return "Unsupported browser";
  if (!window.isSecureContext) return "This page is not served over a secure connection (HTTPS), so the browser blocks the camera and microphone.";
  if (!navigator.mediaDevices?.getUserMedia) return "This browser cannot access a camera and microphone. Use a current version of Chrome, Edge, Firefox or Safari.";
  if (!(window.AudioContext || (window as any).webkitAudioContext)) return "This browser cannot measure microphone input. Use a current version of Chrome, Edge, Firefox or Safari.";
  return null;
}

/** A specific, actionable message for a getUserMedia failure. */
export function deviceErrorMessage(e: any, which = "camera and microphone"): string {
  switch (e?.name) {
    case "NotAllowedError": case "PermissionDeniedError":
      return `Permission was denied. Allow the ${which} for this site in the browser's address bar or site settings, then press Retry.`;
    case "NotFoundError": case "DevicesNotFoundError":
      return `No ${which} was found. Connect the device and press Retry.`;
    case "NotReadableError": case "TrackStartError":
      return `The ${which} is busy or blocked by another application (for example a video call). Close it and press Retry.`;
    case "OverconstrainedError":
      return `The ${which} does not support the required settings. Try another device and press Retry.`;
    case "SecurityError":
      return "The browser blocked device access for security reasons (the page must be served over HTTPS).";
    case "AbortError":
      return `The ${which} could not be started. Press Retry.`;
    default:
      return e?.message ?? `Could not access the ${which}.`;
  }
}

export const trackOk = (t?: MediaStreamTrack) => !!t && t.readyState === "live" && t.enabled;

/** Live microphone level from an AnalyserNode on the stream's audio track; `heard` turns true only after real input. */
export function useMicLevel(stream: MediaStream | null) {
  const [level, setLevel] = useState(0);
  const [heard, setHeard] = useState(false);
  useEffect(() => {
    setHeard(false);
    if (!stream || !stream.getAudioTracks().length) { setLevel(0); return; }
    const Ctx = window.AudioContext || (window as any).webkitAudioContext;
    if (!Ctx) return;
    const ctx: AudioContext = new Ctx();
    ctx.resume?.().catch(() => {});
    const src = ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks()));
    const an = ctx.createAnalyser();
    an.fftSize = 1024;
    src.connect(an);
    const buf = new Uint8Array(an.fftSize);
    let above = 0;
    // Sample on a fixed 50 ms timer, not animation frames: frames stop or slow down when the tab is not painted, which
    // made the "input detected" check depend on the window state rather than on the microphone.
    const sample = () => {
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      an.getByteTimeDomainData(buf);
      let sum = 0;
      for (const b of buf) sum += ((b - 128) / 128) ** 2;
      const v = Math.min(1, Math.sqrt(sum / buf.length) * 4);
      setLevel(v);
      above = v > MIC_THRESHOLD ? above + 1 : 0;
      if (above >= MIC_FRAMES_NEEDED) setHeard(true);
    };
    sample();
    const timer = window.setInterval(sample, 50);
    return () => { window.clearInterval(timer); src.disconnect(); ctx.close().catch(() => {}); };
  }, [stream]);
  return { level, heard };
}

function Row({ icon, label, state, message, children }: { icon: ReactNode; label: string; state: Check; message?: string | null; children?: ReactNode }) {
  return (
    <li className="rounded-lg border border-slate-200 px-3 py-2.5">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-slate-500 [&_svg]:h-4 [&_svg]:w-4" aria-hidden>{icon}</span>
        <span className="font-medium text-slate-800">{label}</span>
        <span className="ml-auto">
          {state === "passed" ? <Badge tone="green"><CheckCircle2 className="mr-1 inline h-3 w-3" />Passed</Badge>
            : state === "failed" ? <Badge tone="red"><XCircle className="mr-1 inline h-3 w-3" />Failed</Badge>
              : <Badge tone="slate">Waiting</Badge>}
        </span>
      </div>
      {message && <p className={cn("mt-1.5 break-words text-xs [overflow-wrap:anywhere]", state === "failed" ? "text-red-700" : "text-slate-500")}>{message}</p>}
      {children}
    </li>
  );
}

export function DeviceCheck({ instanceId, name, recordingEnabled, retentionDays, resuming, error, onReady }: {
  instanceId: number; name: string; recordingEnabled: boolean; retentionDays: number; resuming: boolean; error: unknown;
  onReady: (s: MediaStream, attestation: { consent_given: boolean; camera_ok: boolean; microphone_ok: boolean; recording_consent: boolean }) => Promise<void>;
}) {
  const { home } = useExamHome();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [unsupported] = useState(browserSupport);
  const [camErr, setCamErr] = useState<string | null>(null);
  const [micErr, setMicErr] = useState<string | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [attempted, setAttempted] = useState(false); // after the first try the button is a retry, matching the messages
  const [, setTick] = useState(0);
  const [consent, setConsent] = useState(false);
  const [recConsent, setRecConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(error);
  const handedOver = useRef(false);
  // A failed start is caught by the page (it never throws back here), so show the page's error when it arrives and
  // keep ownership of the stream: the exam did not take it.
  useEffect(() => {
    if (!error) return;
    setErr(error);
    handedOver.current = false;
  }, [error]);
  const { level, heard } = useMicLevel(stream);

  const request = useCallback(async () => {
    if (unsupported) return;
    setRequesting(true);
    setAttempted(true);
    setCamErr(null);
    setMicErr(null);
    stopStream(stream);
    setStream(null);
    try {
      setStream(await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: true }));
    } catch (e: any) {
      // Find out which device failed so the message is specific.
      let cam: MediaStream | null = null, which = 0;
      try { cam = await navigator.mediaDevices.getUserMedia({ video: true }); } catch (ce) { which++; setCamErr(deviceErrorMessage(ce, "camera")); }
      try { const m = await navigator.mediaDevices.getUserMedia({ audio: true }); stopStream(m); } catch (me) { which++; setMicErr(deviceErrorMessage(me, "microphone")); }
      stopStream(cam);
      if (!which) setCamErr(deviceErrorMessage(e));
    } finally {
      setRequesting(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unsupported, stream]);

  // Turn the camera and microphone on as soon as the check opens (the candidate got here by pressing "Continue", so
  // the browser allows the request; the first time on a site the browser still asks for permission once).
  const autoRequested = useRef(false);
  useEffect(() => {
    if (autoRequested.current || unsupported) return;
    autoRequested.current = true;
    void request();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Bind the preview to the real stream and re-render when a track ends or is muted.
  useEffect(() => {
    if (!stream) return;
    if (videoRef.current) videoRef.current.srcObject = stream;
    const bump = () => setTick((t) => t + 1);
    const tracks = stream.getTracks();
    tracks.forEach((t) => { t.addEventListener("ended", bump); t.addEventListener("mute", bump); t.addEventListener("unmute", bump); });
    return () => tracks.forEach((t) => { t.removeEventListener("ended", bump); t.removeEventListener("mute", bump); t.removeEventListener("unmute", bump); });
  }, [stream]);
  useEffect(() => () => { if (!handedOver.current) stopStream(stream); }, [stream]);

  const video = stream?.getVideoTracks()[0];
  const audio = stream?.getAudioTracks()[0];
  const camOk = trackOk(video) && !video!.muted;
  const micLive = trackOk(audio);
  const micOk = micLive && heard;
  const camState: Check = camOk ? "passed" : camErr || (stream && !camOk) ? "failed" : "pending";
  const micState: Check = micOk ? "passed" : micErr || (stream && !micLive) ? "failed" : "pending";
  const ready = !unsupported && camOk && micOk && consent;

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-surface p-4 sm:p-6">
      <Card className="w-full max-w-3xl">
        <div className="border-b border-slate-100 px-6 py-4">
          <h1 className="text-base font-semibold">{resuming ? "Device check to resume" : "Device check and consent"}</h1>
          <p className="text-xs text-slate-500">{name} · camera and microphone are required for this proctored examination{resuming ? ". Your clock has kept running." : ""}</p>
        </div>
        <div className="grid gap-6 px-6 py-5 md:grid-cols-2">
          <div>
            <div className="relative aspect-[4/3] overflow-hidden rounded-md bg-navy-950">
              <video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" aria-label="Your camera preview" />
              {!camOk && <div className="absolute inset-0 flex items-center justify-center text-sm text-slate-400">Camera preview</div>}
            </div>
            <ul className="mt-3 space-y-2">
              <Row icon={<Globe />} label="Browser" state={unsupported ? "failed" : "passed"} message={unsupported ?? "Supports camera, microphone and level measurement."} />
              <Row icon={<Camera />} label="Camera" state={camState}
                message={camErr ?? (stream && !camOk ? "The camera stream stopped or is turned off. Press Retry." : camOk ? `${video!.label || "Camera"} is live.` : null)} />
              <Row icon={<Mic />} label="Microphone" state={micState}
                message={micErr ?? (stream && !micLive ? "The microphone stream stopped or is muted. Press Retry."
                  : micLive && !heard ? "Say something: input is verified only once your voice is detected." : micOk ? "Input detected." : null)}>
                {micLive && (
                  <div className="mt-2 h-1.5 w-full rounded bg-slate-100" role="meter" aria-label="Microphone input level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)}>
                    <div className={cn("h-full rounded transition-[width] duration-75", level > MIC_THRESHOLD ? "bg-emerald-500" : "bg-slate-300")} style={{ width: `${Math.round(level * 100)}%` }} />
                  </div>
                )}
              </Row>
            </ul>
            {!unsupported && (
              <Button className="mt-3 w-full" variant={stream ? "secondary" : "primary"} onClick={request} loading={requesting}>
                {attempted || stream ? <><RefreshCw className="h-4 w-4" aria-hidden /> Retry device check</> : <><Camera className="h-4 w-4" aria-hidden /> Allow camera and microphone</>}
              </Button>
            )}
          </div>
          <div className="space-y-3 text-[13px] text-slate-700">
            <h2 className="text-sm font-semibold text-slate-900">Privacy notice</h2>
            <ul className="list-disc space-y-1.5 pl-4">
              <li>Your camera and microphone stay on during the examination and their availability is monitored.</li>
              <li>When a configured event occurs (for example switching tabs, leaving fullscreen or the camera stopping), the event is recorded and a single still image may be taken from your camera.</li>
              <li>Automated checks run on this device only: they count faces and people in the camera image, look for a mobile phone, detect an obstructed camera and notice sustained speech near the microphone (they cannot tell whose voice it is).{detectorCapability() === "face" ? "" : " If this browser cannot run them, only the obstruction check is used."} They do not identify you; their findings are flags for a human reviewer, never proof of misconduct.</li>
              <li>Evidence is encrypted, visible only to authorised reviewers (every access is logged) and deleted after {retentionDays} days.</li>
              <li>{recordingEnabled ? "This assessment can also record continuous video and audio, only if you separately agree below." : "No continuous audio or video recording is made."}</li>
            </ul>
            <Checkbox id="proctoring-consent" checked={consent} onChange={setConsent} label="I have read the notice and consent to proctoring for this examination." />
            {recordingEnabled && <Checkbox id="recording-consent" checked={recConsent} onChange={setRecConsent} label="I also consent to continuous recording (optional)." />}
            {!ready && (
              <p className="flex gap-1.5 text-xs text-slate-500"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
                {unsupported ? "This browser cannot be used for proctored examinations." : !camOk || !micLive ? "Allow the camera and microphone to continue." : !heard ? "Speak so the microphone check can pass." : "Give your consent to continue."}
              </p>
            )}
            <ErrorBox error={err} />
          </div>
        </div>
        <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/50 px-6 py-3">
          <Button variant="ghost" asChild><Link to={home}>Cancel</Link></Button>
          <Button disabled={!ready} loading={busy} onClick={async () => {
            setBusy(true);
            setErr(null);
            const attestation = { camera_ok: camOk, microphone_ok: micOk, consent_given: consent, recording_consent: recConsent };
            try {
              await post(`/exams/${instanceId}/device-check`, attestation);
              handedOver.current = true;
              await onReady(stream!, attestation);
            } catch (e) {
              handedOver.current = false;
              setErr(e);
            } finally {
              setBusy(false);
            }
          }}>{resuming ? "Resume proctored examination" : "Start proctored examination"}</Button>
        </div>
      </Card>
    </div>
  );
}
