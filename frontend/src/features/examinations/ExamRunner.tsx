/**
 * Examination runner (full screen, no app menus).
 *
 * The server is the only clock that matters: the deadline comes from the backend, the countdown is corrected for
 * client clock skew, and every answer is shown as "Saved" only after the backend confirms it. At the deadline the UI
 * locks immediately; the backend independently rejects late answers and auto-submits even if this page is closed.
 *
 * Refresh / resume: POST /exams/{id}/start returns the attempt already in progress (with a fresh session token and
 * its unchanged deadline) instead of creating a new one, so the start screen detects an in-progress attempt from
 * /my/assessments and offers "Resume" with the real remaining time. Proctored attempts always pass the device check
 * again before resuming. Normal mode never touches the camera or microphone.
 */
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, Camera, CheckCircle2, ChevronLeft, ChevronRight, CircleAlert, Clock, Flag, Keyboard, Loader2, Lock, Maximize, Mic, ShieldCheck, WifiOff,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, Dialog, ErrorBox, Loading } from "@/components/ui";
import { ApiError, get, post } from "@/services/api-client";
import { cn, fmtDateTime, fmtDuration, titleCase } from "@/utils";
import { Countdown, formatCountdown, useServerNow } from "@/components/shared/Countdown";
import {
  captureSnapshot, configureExamSession, examApi, sendEvent, startProctorMonitor, withExamSession, startRecording, stopStream, type EventResult, type MonitorFinding, type MonitorStatus, type ProctorEvent,
} from "@/features/proctoring/proctor";
import { NOTICE, type IndicatorType } from "@/features/proctoring/detection";
import { DeviceCheck, MIC_THRESHOLD, deviceErrorMessage, useMicLevel } from "./ExamRunnerDevices";
import { askFullscreen, createDeviceWatch, deviceProblemMessage, deviceStatus, deviceTransitions, devicesOk, frameFingerprint, isDevicesRequired, type DeviceStatus } from "./devices";
import { policySentence, readAutoSubmit, warningCopy } from "./policy";
import { useExamHome } from "./useExamHome";

type Option = { id: number; text: string };
type Question = {
  id: number; position: number; qtype: string; title: string; description: string | null; scenario: string | null; image_url: string | null;
  marks: number; negative_marks: number; options: Option[];
  answer: { selected: number[]; visited: boolean; marked_for_review: boolean; saved_at: string | null };
};
type AttemptState = {
  attempt: {
    id: number; status: string; mode: string; attempt_number: number; started_at: string; deadline_at: string; deadline_reason: string;
    server_now: string; remaining_ms: number; current_index: number; max_index_reached: number; submit_reason: string | null; submitted_at: string | null;
    warnings: Record<string, number>;
  };
  assessment: {
    name: string; navigation: "free" | "sequential" | "locked"; total_marks: number; multi_select_mode: string;
    security: { block_copy_paste: boolean; block_right_click: boolean; require_fullscreen: boolean; snapshot_events: string[]; auto_submit?: boolean } | null;
    violation_policy: Record<string, string[]> | null; recording_enabled: boolean;
  };
  questions: Question[];
  session_token?: string | null;
};
type Briefing = {
  name: string; description: string | null; mode: "normal" | "proctored"; duration_minutes: number; opens_at: string; closes_at: string; server_now: string;
  navigation: string; pass_percentage: number; negative_marking: boolean; multi_select: { mode: string };
  /** `auto_submit` decides whether a "submit" policy step really submits; servers that do not send it leave it unknown. */
  security: { block_copy_paste: boolean; block_right_click: boolean; require_fullscreen: boolean; auto_submit?: boolean } | null;
  violation_policy: Record<string, string[]> | null; recording_enabled: boolean; consent_version: string; evidence_retention_days: number;
};
type SaveState = "saving" | "saved" | "failed";
/** What /my/assessments (or a future briefing field) tells us about this instance for the signed-in employee. */
type Standing = {
  inProgress: { id: number; deadline_at: string | null; attempt_number?: number } | null;
  phase: string | null; attemptsUsed: number; attemptsAllowed: number | null; serverNow: string | null; lastAttemptId: number | null;
};

const REASONS: Record<string, string> = {
  manual: "You submitted the examination.",
  time_expired: "Time ran out. Your saved answers were submitted automatically at the deadline.",
  window_closed: "The assessment window closed. Your saved answers were submitted automatically.",
  violation: "Your examination was ended automatically under this assessment's proctoring rules (for example, leaving the exam tab). Your saved answers were submitted, and a reviewer will look at the recorded events.",
  admin: "The examination was closed by an administrator.",
};

const same = (a: number[] = [], b: number[] = []) => a.length === b.length && [...a].sort().every((v, i) => v === [...b].sort()[i]);
const letter = (i: number) => String.fromCharCode(65 + i);

function useStanding(instanceId: string | undefined, briefing: any) {
  const mine = useQuery({ queryKey: ["my-assessments"], queryFn: () => get<any>("/my/assessments"), staleTime: 0 });
  return useMemo<Standing | null>(() => {
    if (mine.isLoading && !briefing) return null;
    // Prefer explicit briefing fields if the backend provides them; fall back to the list.
    const b = briefing ?? {};
    const item = (mine.data?.items ?? []).find((x: any) => String(x.instance_id) === String(instanceId));
    const attempts: any[] = item?.attempts ?? [];
    const running = b.in_progress_attempt ?? b.attempt_in_progress ?? attempts.find((a) => a.status === "in_progress") ?? null;
    return {
      inProgress: running ? { id: running.id ?? running.attempt_id, deadline_at: running.deadline_at ?? null, attempt_number: running.attempt_number } : null,
      phase: item?.phase ?? null, attemptsUsed: item?.attempts_used ?? attempts.length,
      attemptsAllowed: item?.attempts_allowed ?? null, serverNow: mine.data?.server_now ?? b.server_now ?? null,
      lastAttemptId: attempts.length ? attempts[attempts.length - 1].id : null,
    };
  }, [mine.data, mine.isLoading, briefing, instanceId]);
}

export default function ExamRunner() {
  const { instanceId } = useParams();
  const nav = useNavigate();
  const { candidate, home, label } = useExamHome();
  const briefing = useQuery({ queryKey: ["briefing", instanceId], queryFn: () => get<Briefing>(`/exams/${instanceId}/briefing`) });
  const standing = useStanding(instanceId, briefing.data);
  const [phase, setPhase] = useState<"briefing" | "devices" | "running" | "finishing" | "finished">("briefing");
  const [state, setState] = useState<AttemptState | null>(null);
  const [resumed, setResumed] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [starting, setStarting] = useState(false);
  const streamRef = useRef<MediaStream | null>(null);

  const finish = useCallback(async (attemptId: number) => {
    setPhase("finishing");
    stopStream(streamRef.current);
    streamRef.current = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    // The backend closes and evaluates the attempt the moment it's accessed after the deadline.
    for (let i = 0; i < 20; i++) {
      try {
        const s = await get<AttemptState>(`/attempts/${attemptId}`);
        if (s.attempt.status !== "in_progress") {
          setState(s);
          setPhase("finished");
          return;
        }
      } catch { /* retry */ }
      await new Promise((r) => setTimeout(r, 700));
    }
    setPhase("finished");
  }, []);

  const start = async (attestation?: Record<string, boolean>) => {
    setStarting(true);
    setError(null);
    const wasInProgress = !!standing?.inProgress;
    try {
      if (briefing.data?.security?.require_fullscreen && !document.fullscreenElement) {
        await askFullscreen();
      }
      // Returns the attempt already in progress (same deadline) when there is one; never a second attempt.
      const s = await post<AttemptState>(`/exams/${instanceId}/start`, attestation ?? {});
      setState(s);
      setResumed(wasInProgress || Date.parse(s.attempt.started_at) < Date.parse(s.attempt.server_now) - 15_000);
      if (s.attempt.status !== "in_progress") setPhase("finished");
      else setPhase("running");
    } catch (e) {
      setError(e);
      if (e instanceof ApiError && e.status === 412) setPhase("devices");
    } finally {
      setStarting(false);
    }
  };

  useEffect(() => () => stopStream(streamRef.current), []);

  // A candidate pressed Start on their own page, which already said all of this: go straight on, once.
  const go = (useLocation().state as { go?: boolean } | null)?.go;
  const went = useRef(false);
  useEffect(() => {
    const b = briefing.data;
    if (!candidate || !go || went.current || !b || !standing || phase !== "briefing") return;
    went.current = true;
    const now = Date.parse(b.server_now);
    if (now < Date.parse(b.opens_at) || now >= Date.parse(b.closes_at) || (!standing.inProgress && standing.attemptsAllowed != null && standing.attemptsUsed >= standing.attemptsAllowed)) return;
    if (b.mode === "proctored") setPhase("devices"); else void start();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [briefing.data, standing, candidate, go, phase]);

  if (briefing.isLoading || !standing) return <Loading />;
  if (briefing.error) return <Centered><ErrorBox error={briefing.error} /><Button variant="secondary" className="mt-4" onClick={() => nav(home)}>{candidate ? label : "Back to my assessments"}</Button></Centered>;
  const b = briefing.data!;

  if (phase === "running" && state) {
    return <Runner initial={state} stream={streamRef.current} resumed={resumed} onDone={finish}
      onStreamChange={(s) => { streamRef.current = s; }} />;
  }
  if (phase === "finishing") return <Centered><div className="flex items-center gap-2 text-sm text-slate-600" role="status"><Loader2 className="h-4 w-4 animate-spin" /> Submitting your saved answers…</div></Centered>;
  if (phase === "finished") {
    const a = state?.attempt;
    return (
      <Centered>
        <Card className="w-full max-w-lg p-8 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-accent-600" />
          <h1 className="mt-3 text-lg font-semibold">{candidate ? "Your examination has been submitted successfully." : "Examination submitted"}</h1>
          <p className="mt-2 text-sm text-slate-600">{REASONS[a?.submit_reason ?? "manual"] ?? "Your attempt is closed."}</p>
          {a?.submitted_at && <p className="mt-1 text-xs text-slate-500">Recorded by the server at {fmtDateTime(a.submitted_at, { timeStyle: "medium" })}</p>}
          {candidate && a && <p className="mt-4 text-sm text-slate-700">Submission reference <b className="select-all tabular-nums text-slate-900">{`TLV-${String(a.id).padStart(6, "0")}`}</b></p>}
          <p className="mt-4 text-xs text-slate-500">Answers can no longer be changed. {candidate ? "The recruitment team will contact you by e-mail." : "Results appear under My results according to the publication policy."}</p>
          <div className="mt-6 flex justify-center gap-2">
            {a && !candidate && <Button asChild><Link to={`/my/results/${a.id}`}>View result</Link></Button>}
            <Button variant="secondary" asChild><Link to={home}>{label}</Link></Button>
          </div>
        </Card>
      </Centered>
    );
  }
  if (phase === "devices") {
    return <DeviceCheck instanceId={Number(instanceId)} name={b.name} recordingEnabled={b.recording_enabled} retentionDays={b.evidence_retention_days}
      resuming={!!standing.inProgress} error={error}
      onReady={async (stream, attestation) => { streamRef.current = stream; await start(attestation); }} />;
  }
  return <BriefingView b={b} standing={standing} error={error} starting={starting}
    onStart={() => (b.mode === "proctored" ? setPhase("devices") : start())} />;
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-screen flex-col items-center justify-center bg-surface p-4 sm:p-6">{children}</div>;
}

// ---------------------------------------------------------------- briefing / resume screen

function BriefingView({ b, standing, error, starting, onStart }: { b: Briefing; standing: Standing; error: unknown; starting: boolean; onStart: () => void }) {
  const { candidate, home } = useExamHome();
  const now = useServerNow(b.server_now);
  const opens = Date.parse(b.opens_at);
  const closes = Date.parse(b.closes_at);
  const notOpen = now < opens;
  const closed = now >= closes;
  const effective = Math.min(b.duration_minutes * 60_000, closes - now);
  const running = standing.inProgress;
  const deadline = running?.deadline_at ? Date.parse(running.deadline_at) : null;
  const left = deadline != null ? deadline - now : null;
  const expired = left != null && left <= 0;
  const used = standing.attemptsAllowed != null && standing.attemptsUsed >= standing.attemptsAllowed && !running;
  const done = !running && (standing.phase === "completed" || used);

  return (
    <Centered>
      <Card className="w-full max-w-2xl">
        <div className="border-b border-slate-100 px-6 py-5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={b.mode === "proctored" ? "navy" : "teal"}>{b.mode === "proctored" ? "Proctored" : "Normal"}</Badge>
            <span className="text-xs text-slate-500">Window: {fmtDateTime(b.opens_at)} – {fmtDateTime(b.closes_at)}</span>
          </div>
          <h1 className="mt-2 text-lg font-semibold text-slate-900">{b.name}</h1>
          {b.description && <p className="mt-1 text-sm text-slate-600">{b.description}</p>}
        </div>
        <div className="space-y-4 px-6 py-5 text-sm text-slate-700">
          {running && (
            <div className="rounded-md border border-accent-200 bg-accent-50 px-3 py-2.5 text-[13px] text-slate-800" role="status">
              <b>Your examination is in progress.</b>{" "}
              {deadline != null ? (expired ? "Its time is up; it is being submitted with your saved answers."
                : <>The clock kept running: <b className="tabular-nums">{fmtDuration(left!)}</b> left (ends {fmtDateTime(running.deadline_at!, { dateStyle: undefined, timeStyle: "medium" })}).</>)
                : "The clock kept running while you were away."}
              {" "}Your saved answers and marked questions are restored when you resume{b.mode === "proctored" ? ", after the device check" : ""}.
            </div>
          )}
          {!running && (
            <ul className="grid gap-2 sm:grid-cols-2">
              <li><b>Duration:</b> {b.duration_minutes} minutes</li>
              <li><b>Pass mark:</b> {b.pass_percentage}%</li>
              <li><b>Navigation:</b> {titleCase(b.navigation)}</li>
              <li><b>Negative marking:</b> {b.negative_marking ? "Yes" : "No"}</li>
              <li className="sm:col-span-2"><b>Multiple-select scoring:</b> {b.multi_select.mode === "exact" ? "Full marks only for the exact set of correct options" : "Partial credit; incorrect selections reduce the score"}</li>
            </ul>
          )}
          {!running && !done && (
            <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-[13px] text-amber-900">
              <b>The clock starts when you press Start and does not pause</b>, not for refreshes, lost connections or a closed tab.
              Your attempt ends at whichever comes first: {b.duration_minutes} minutes after starting, or the window closing at {fmtDateTime(b.closes_at)}.
              {!notOpen && !closed && effective < b.duration_minutes * 60_000 && <> If you start now you will have <b>{fmtDuration(effective)}</b>.</>}
              {" "}Each answer is saved to the server as you select it; only answers saved before the deadline count.
            </div>
          )}
          {b.mode === "proctored" && !done && (
            <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2.5 text-[13px]">
              <b>This is a proctored examination.</b> Your camera and microphone must stay on. Tab switching, leaving fullscreen and device interruptions are recorded
              {b.violation_policy?.tab_switch && <> (tab switching: {policySentence(b.violation_policy.tab_switch, readAutoSubmit(b))})</>}.
              {readAutoSubmit(b) === false && <> This assessment is never submitted automatically for a violation; a final warning flags the attempt for review by a person.</>}
              {" "}TALVO watches this browser page only; it does not lock your computer or look at your files.
              {" "}You review the privacy notice, consent and check your devices on the next step{running ? " before resuming" : ""}.
              {b.security && (b.security.block_copy_paste || b.security.block_right_click) && <> Copy, paste and right-click are blocked as a deterrent only; attempts may be logged.</>}
              {" "}Camera checks only raise flags for a human reviewer; they never decide anything on their own.
            </div>
          )}
          {done && (
            <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2.5 text-[13px]" role="status">
              You have already submitted this examination{standing.attemptsAllowed && standing.attemptsAllowed > 1 ? ` (${standing.attemptsUsed} of ${standing.attemptsAllowed} attempts used)` : ""}. Answers can no longer be changed.
            </div>
          )}
          <ErrorBox error={error} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/50 px-6 py-3">
          <Button variant="ghost" asChild><Link to={home}>Back</Link></Button>
          {done ? (standing.lastAttemptId && !candidate ? <Button asChild variant="secondary"><Link to={`/my/results/${standing.lastAttemptId}`}>View result</Link></Button> : null)
            : running ? <Button onClick={onStart} loading={starting}>{b.mode === "proctored" ? "Continue to device check" : "Resume examination"}</Button>
              : notOpen ? <span className="text-sm text-slate-500"><Countdown to={b.opens_at} serverNow={b.server_now} prefix="Opens in" done="Opening…" /></span>
                : closed ? <span className="text-sm text-red-600">This assessment has closed.</span>
                  : <Button onClick={onStart} loading={starting}>{b.mode === "proctored" ? "Continue to device check" : "Start examination"}</Button>}
        </div>
      </Card>
    </Centered>
  );
}

// ---------------------------------------------------------------- running exam

function Runner({ initial, stream: initialStream, resumed, onDone, onStreamChange }: {
  initial: AttemptState; stream: MediaStream | null; resumed: boolean; onDone: (attemptId: number) => void;
  /** Tells the page which stream is current after "Reconnect devices", so leaving the page releases that one. */
  onStreamChange?: (s: MediaStream) => void;
}) {
  const attemptId = initial.attempt.id;
  const navMode = initial.assessment.navigation;
  const proctored = initial.attempt.mode === "proctored";
  const sec = initial.assessment.security;
  const [questions, setQuestions] = useState<Question[]>(initial.questions);
  const [idx, setIdx] = useState(initial.attempt.current_index);
  const [maxIdx, setMaxIdx] = useState(initial.attempt.max_index_reached);
  const [selection, setSelection] = useState<Record<number, number[]>>({});
  const [saveState, setSaveState] = useState<Record<number, SaveState>>({});
  const [locked, setLocked] = useState(false);
  const [offline, setOffline] = useState(false);
  const [superseded, setSuperseded] = useState(false);
  const [warning, setWarning] = useState<{ title: string; body: string } | null>(null);
  const [reviewOpen, setReviewOpen] = useState(false);
  const [keysOpen, setKeysOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [deviceProblem, setDeviceProblemState] = useState<string | null>(null);
  // Real per-device state from the tracks (never from message text), and the stream the self-view / level meter use.
  const [devices, setDevices] = useState<DeviceStatus>(() => deviceStatus(initialStream));
  const [liveStream, setLiveStream] = useState<MediaStream | null>(initialStream);
  const [reconnecting, setReconnecting] = useState(false);
  const [reconnectError, setReconnectError] = useState<string | null>(null);
  // While a device is off nothing may be answered, saved, marked or navigated: handlers read this ref, so the
  // block does not depend on the overlay being painted.
  const deviceBlocked = useRef(false);
  const setDeviceProblem = useCallback((msg: string | null) => { deviceBlocked.current = !!msg; setDeviceProblemState(msg); }, []);
  /** Saves refused or held back because devices were off; retried automatically once they are restored. */
  const heldSaves = useRef<Set<number>>(new Set());
  const serverRefusals = useRef(0);
  const flushRef = useRef<(qid: number) => void>(() => {});
  /** Set by the device effect: attach a new stream / re-announce device state to the server. */
  const attachStream = useRef<(s: MediaStream) => void>(() => {});
  const resyncDevices = useRef<() => void>(() => {});
  /** The server believes fullscreen was left: say again that it is on, or ask for it. */
  const fullscreenRefused = useRef<() => void>(() => {});
  const [needFullscreen, setNeedFullscreen] = useState(false);
  const fsBlocked = useRef(false);
  const token = useRef<string | null | undefined>(initial.session_token);
  // Answer saves carry a monotonic `seq` so a slow, older save can never overwrite a newer one on the server. It is
  // the server-corrected time since the attempt started (centiseconds), so it also keeps growing across a reload.
  const lastSeq = useRef(0);
  const startedAtMs = Date.parse(initial.attempt.started_at || initial.attempt.server_now);
  const offset = useRef(Date.parse(initial.attempt.server_now) - Date.now());
  const deadline = Date.parse(initial.attempt.deadline_at);
  const [remaining, setRemaining] = useState(initial.attempt.remaining_ms);
  const desired = useRef<Record<number, number[]>>({});
  const inflight = useRef<Set<number>>(new Set());
  const lockedRef = useRef(false);
  const streamRef = useRef<MediaStream | null>(initialStream);
  const videoRef = useRef<HTMLVideoElement>(null);
  const lastLog = useRef<Record<string, number>>({});
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // The exam owns whichever stream is current — the one handed over by the device check, or one obtained later by
  // "Reconnect devices". Release it when the attempt ends and when this screen goes away, so the camera light and the
  // microphone never stay on after an examination (the page only knows the stream it handed over).
  const releaseDevices = useCallback(() => {
    stopStream(streamRef.current);
    if (videoRef.current) videoRef.current.srcObject = null;
  }, []);

  const lockAndFinish = useCallback(() => {
    if (lockedRef.current) return;
    lockedRef.current = true;
    setLocked(true);
    releaseDevices();
    onDone(attemptId);
  }, [attemptId, onDone, releaseDevices]);

  // ------------------------------------------------ server-corrected countdown
  useEffect(() => {
    const id = setInterval(() => {
      const r = deadline - (Date.now() + offset.current);
      setRemaining(r);
      if (r <= 0) lockAndFinish();
    }, 250);
    const sync = setInterval(async () => {
      const t0 = Date.now();
      try {
        const { server_now } = await get<{ server_now: string }>("/time");
        const rtt = Date.now() - t0;
        offset.current = Date.parse(server_now) + rtt / 2 - Date.now();
        setOffline(false);
      } catch { setOffline(true); }
    }, 30_000);
    return () => { clearInterval(id); clearInterval(sync); };
  }, [deadline, lockAndFinish]);

  /** The exam session idled out (401 session_expired): resume for a fresh token without touching local answers. */
  const renewSession = useCallback(async (): Promise<boolean> => {
    try {
      const s = await examApi<AttemptState>(`/attempts/${attemptId}/resume`, { method: "POST", body: {} });
      if (s.attempt.status !== "in_progress") { lockAndFinish(); return false; }
      token.current = s.session_token;
      return !!s.session_token;
    } catch {
      return false;
    }
  }, [attemptId, lockAndFinish]);
  useEffect(() => {
    configureExamSession({ token: () => token.current, renew: renewSession });
  }, [renewSession]);
  const nextSeq = () => {
    const now = Math.floor((Date.now() + offset.current - startedAtMs) / 10);
    lastSeq.current = Math.max(lastSeq.current + 1, Number.isFinite(now) ? now : 0);
    return lastSeq.current;
  };

  const handleError = useCallback((e: unknown): boolean => {
    if (e instanceof ApiError) {
      if (e.status === 410) { lockAndFinish(); return true; }
      // The server invalidated this window's session token because the exam was opened elsewhere.
      if ((e.status === 409 || e.status === 401 || e.status === 403) && /another (session|tab|window|device)|session (token )?(expired|superseded|invalid|replaced)|superseded/i.test(e.message)) {
        setSuperseded(true);
        return true;
      }
    }
    return false;
  }, [lockAndFinish]);

  // ------------------------------------------------ autosave (latest selection wins, one request in flight per question)
  const flush = useCallback(async (qid: number) => {
    if (inflight.current.has(qid)) return;
    inflight.current.add(qid);
    try {
      for (;;) {
        if (lockedRef.current || supersededRef.current) return;
        if (deviceBlocked.current || fsBlocked.current) { holdSave(qid); return; }
        const sel = desired.current[qid];
        setSaveState((s) => ({ ...s, [qid]: "saving" }));
        try {
          const seq = nextSeq();
          // A stale reply (an older save arriving late) still reports the server's current, newer selection.
          const r = await withExamSession((headers) => examApi<{ selected: number[]; saved_at: string; stale?: boolean }>(
            `/attempts/${attemptId}/answers`, { method: "PUT", body: { attempt_question_id: qid, selected_option_ids: sel, seq }, headers }));
          setOffline(false);
          serverRefusals.current = 0;
          setQuestions((qs) => qs.map((q) => (q.id === qid ? { ...q, answer: { ...q.answer, selected: r.selected, visited: true, saved_at: r.saved_at } } : q)));
          if (same(desired.current[qid], sel)) {
            setSaveState((s) => ({ ...s, [qid]: "saved" }));
            return;
          }
        } catch (e) {
          if (e instanceof ApiError && e.code === "fullscreen_required") { holdSave(qid); fullscreenRefused.current(); return; }
          if (isDevicesRequired(e)) { devicesRefused(qid, (e as ApiError).message); return; }
          if (handleError(e)) return;
          if (e instanceof ApiError && e.status === 409) setWarning({ title: "Answer not saved", body: e.message });
          if (!(e instanceof ApiError)) setOffline(true);
          setSaveState((s) => ({ ...s, [qid]: "failed" }));
          // Retry network failures while time remains; the server decides whether it was before the deadline.
          if (!(e instanceof ApiError)) setTimeout(() => { inflight.current.delete(qid); if (!lockedRef.current) flush(qid); }, 2000);
          return;
        }
      }
    } finally {
      inflight.current.delete(qid);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attemptId, handleError]);
  flushRef.current = flush;

  /** Keep an answer as "not saved" (red in the palette) until the devices are back; it is then saved automatically. */
  function holdSave(qid: number) {
    heldSaves.current.add(qid);
    setSaveState((s) => ({ ...s, [qid]: "failed" }));
  }
  /**
   * The server refused a save with 423 "devices_required": it believes the camera or microphone is off. This is
   * never a sign-out. Hold the answer, block the screen and re-announce the real device state; when the devices are
   * (or already were) on, the device effect reports them restored and retries the held saves.
   */
  function devicesRefused(qid: number | null, message: string) {
    serverRefusals.current += 1;
    if (serverRefusals.current > 3) {
      // Devices are on here yet the server keeps refusing: stop looping and leave the manual "Not saved - retry".
      if (qid != null) setSaveState((s) => ({ ...s, [qid]: "failed" }));
      setWarning({ title: "Answer not saved", body: `${message} Your camera and microphone look fine in this browser; press "Not saved" on the question to try again.` });
      return;
    }
    if (qid != null) holdSave(qid);
    if (!deviceBlocked.current) setDeviceProblem(message || "Camera and microphone are required to continue; the clock keeps running.");
    resyncDevices.current();
  }

  const supersededRef = useRef(false);
  useEffect(() => { supersededRef.current = superseded; }, [superseded]);
  const choose = (q: Question, optionId: number) => {
    if (locked || supersededRef.current || deviceBlocked.current || fsBlocked.current) return;
    const current = selection[q.id] ?? q.answer.selected;
    const next = q.qtype === "multiple"
      ? (current.includes(optionId) ? current.filter((x) => x !== optionId) : [...current, optionId])
      : [optionId];
    setSelection((s) => ({ ...s, [q.id]: next }));
    desired.current[q.id] = next;
    flush(q.id);
  };
  const clearAnswer = (q: Question) => {
    if (locked || supersededRef.current || deviceBlocked.current) return;
    setSelection((s) => ({ ...s, [q.id]: [] }));
    desired.current[q.id] = [];
    flush(q.id);
  };

  const canGo = (pos: number) => !(locked || pos < 0 || pos >= questions.length || (navMode === "locked" && pos < idx) || (navMode !== "free" && pos > maxIdx + 1));
  const goTo = async (pos: number, marked?: boolean) => {
    if (!canGo(pos) || deviceBlocked.current) return;
    try {
      const r = await withExamSession((headers) => examApi<{ current_index: number; max_index_reached: number }>(
        `/attempts/${attemptId}/navigate`, { method: "POST", body: { position: pos, marked_for_review: marked }, headers }));
      setIdx(r.current_index);
      setMaxIdx(r.max_index_reached);
      setQuestions((qs) => qs.map((q) => (q.position === pos ? { ...q, answer: { ...q.answer, visited: true, ...(marked !== undefined ? { marked_for_review: marked } : {}) } } : q)));
    } catch (e) {
      if (isDevicesRequired(e)) devicesRefused(null, (e as ApiError).message);
      else if (!handleError(e)) setWarning({ title: "Navigation", body: e instanceof Error ? e.message : String(e) });
    }
  };

  const submit = async () => {
    setSubmitting(true);
    try {
      await withExamSession((headers) => examApi(`/attempts/${attemptId}/submit`, { method: "POST", body: {}, headers }));
    } catch (e) {
      if (handleError(e)) return;
    } finally {
      setSubmitting(false);
    }
    lockAndFinish();
  };

  const resumeHere = async () => {
    try {
      const s = await examApi<AttemptState>(`/attempts/${attemptId}/resume`, { method: "POST", body: {} });
      if (s.attempt.status !== "in_progress") return lockAndFinish();
      token.current = s.session_token;
      setQuestions(s.questions);
      setSelection({});
      desired.current = {};
      setSuperseded(false);
    } catch (e) { handleError(e); }
  };

  // ------------------------------------------------ proctoring (proctored mode only)
  const report = useCallback(async (ev: ProctorEvent, opts: { throttleMs?: number; fallback?: string } = {}): Promise<EventResult | null> => {
    if (!proctored || lockedRef.current) return null;
    const k = ev.event_type;
    if (opts.throttleMs && Date.now() - (lastLog.current[k] ?? 0) < opts.throttleMs) return null;
    lastLog.current[k] = Date.now();
    let r: EventResult | null = await sendEvent(attemptId, ev);
    // Older servers only know the original event names (e.g. tab_switch); retry once under that name.
    if (!r && opts.fallback && navigator.onLine) r = await sendEvent(attemptId, { ...ev, event_type: opts.fallback });
    if (!r) return null;
    if (r.snapshot && r.event_id) captureSnapshot(attemptId, videoRef.current, r.event_id);
    if (r.action === "submit" || r.status === "submitted") { lockAndFinish(); return r; }
    if (r.action === "warn" || r.action === "final_warn") {
      const policyKey = initial.assessment.violation_policy?.[k] ? k : opts.fallback ?? k;
      const steps = initial.assessment.violation_policy?.[policyKey] ?? [];
      // Title and body follow the effective policy: a "submit" step only submits when auto_submit is on.
      setWarning(warningCopy({ action: r.action, occurrence: r.occurrence, steps, autoSubmit: readAutoSubmit(initial.assessment), eventLabel: titleCase(policyKey) }));
    }
    return r;
  }, [attemptId, initial.assessment, lockAndFinish, proctored]);

  // On-device indicators: live counts for the self-view and a brief, non-blocking notice once a flag is recorded.
  const [monitor, setMonitor] = useState<MonitorStatus | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const noticeTimer = useRef<number>();
  useEffect(() => () => window.clearTimeout(noticeTimer.current), []);
  const reportFinding = useCallback(async (f: MonitorFinding) => {
    const r = await report({ event_type: f.type, source: "ai", confidence: f.confidence, explanation: f.explanation,
      details: f.details, duration_ms: f.durationMs });
    const label = NOTICE[f.type as IndicatorType];
    if (!r || !label || lockedRef.current) return;
    setNotice(`Recorded for review: ${label}`);
    window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(null), 6000);
  }, [report]);

  // A proctored attempt that was resumed after a refresh/close is recorded once.
  useEffect(() => { if (proctored && resumed) report({ event_type: "page_reload", details: { resumed: true } }); }, [proctored, resumed, report]);

  // Camera / microphone: streams are kept for the whole attempt; any loss blocks the screen until restored.
  // Normal (non-proctored) attempts never reach this code and never touch a device.
  useEffect(() => {
    if (!proctored) return;
    let stopAnalysis = () => {};
    let stopRec = () => {};
    let cancelled = false;
    // What the server has been told. `check` is the only place that reports lost / restored, and only on a change.
    let known: DeviceStatus = { camera: true, microphone: true };
    let watch = createDeviceWatch();
    const small = document.createElement("canvas");
    small.width = 64; small.height = 48;
    const pen = small.getContext("2d", { willReadFrequently: true });
    const fingerprint = (): string | null => {
      const v = videoRef.current;
      if (!v || !pen || document.hidden || v.paused || v.readyState < 2 || !v.videoWidth) return null;
      try { pen.drawImage(v, 0, 0, small.width, small.height); return frameFingerprint(pen.getImageData(0, 0, small.width, small.height).data); } catch { return null; }
    };
    const check = () => {
      if (cancelled) return;
      const now = watch.check(deviceStatus(streamRef.current), fingerprint(), !!streamRef.current?.getAudioTracks()[0]?.muted, Date.now());
      const why = (e: string) => (e === "camera_lost" && now.frozen ? { reason: "frozen_picture" } : e === "microphone_lost" && now.muted ? { reason: "muted" } : undefined);
      const sent = deviceTransitions(known, now).map((event_type) => report({ event_type, source: "device", details: why(event_type) }));
      known = now;
      setDevices((d) => (d.camera === now.camera && d.microphone === now.microphone ? d : now));
      setDeviceProblem(streamRef.current ? deviceProblemMessage(now)
        : "Camera and microphone are required. Allow access to continue; the clock keeps running.");
      // Devices are on again: once the server has the restore events, save the answers that were held back.
      if (devicesOk(now) && heldSaves.current.size) {
        const ids = [...heldSaves.current];
        heldSaves.current.clear();
        Promise.allSettled(sent).then(() => setTimeout(() => { if (!cancelled) ids.forEach((id) => flushRef.current(id)); }, 500));
      }
    };
    const bind = (s: MediaStream) => s.getTracks().forEach((t) => { t.onended = check; t.onmute = check; t.onunmute = check; });
    const unbind = (s: MediaStream | null) => s?.getTracks().forEach((t) => { t.onended = null; t.onmute = null; t.onunmute = null; });
    /** Bind a stream exactly like the first one: track listeners, self-view, camera analysis, recording, then check. */
    const attach = (s: MediaStream, replace: boolean) => {
      if (replace) {
        stopAnalysis(); stopRec();
        const old = streamRef.current;
        if (old && old !== s) { unbind(old); stopStream(old); }
        streamRef.current = s;
        watch = createDeviceWatch();
        setLiveStream(s);
        onStreamChange?.(s);
      }
      bind(s);
      if (videoRef.current) videoRef.current.srcObject = s;
      // Camera models + speech check run only here (proctored attempts); they load lazily and never block the exam.
      stopAnalysis = videoRef.current ? startProctorMonitor(videoRef.current, s, reportFinding, setMonitor) : () => {};
      if (initial.assessment.recording_enabled) stopRec = startRecording(attemptId, s);
      check();
    };
    attachStream.current = (s) => attach(s, true);
    // The server says a device is lost although it may be on here: forget what was announced, so `check` reports
    // "restored" for every device that really is on (and nothing for one that is off).
    resyncDevices.current = () => { known = { camera: false, microphone: false }; check(); };
    if (streamRef.current) attach(streamRef.current, false);
    // Never continue a proctored attempt without streams: block until the devices are back.
    else setDeviceProblem("Camera and microphone are required. Allow access to continue; the clock keeps running.");
    const poll = setInterval(check, 2000);
    // Tells the server that this page is still here and which devices are on. Silence is noticed there, not here.
    const beat = () => { void withExamSession((headers) => examApi(`/attempts/${attemptId}/heartbeat`, { method: "POST", headers, body: { camera: known.camera, microphone: known.microphone } }), 1).catch(() => {}); };
    beat();
    const pulse = setInterval(beat, 20_000);
    const onDevices = () => check();
    navigator.mediaDevices?.addEventListener?.("devicechange", onDevices);
    // Permission revoked from the browser UI while the exam runs.
    let perm: PermissionStatus | null = null;
    const onPerm = () => { if (perm?.state === "denied") report({ event_type: "permission_revoked", source: "device", details: { device: "camera" } }, { fallback: "camera_lost" }); };
    navigator.permissions?.query({ name: "camera" as PermissionName }).then((p) => { perm = p; p.addEventListener("change", onPerm); }).catch(() => {});
    return () => {
      cancelled = true; clearInterval(poll); clearInterval(pulse); stopAnalysis(); stopRec();
      unbind(streamRef.current);
      attachStream.current = () => {}; resyncDevices.current = () => {};
      navigator.mediaDevices?.removeEventListener?.("devicechange", onDevices);
      perm?.removeEventListener("change", onPerm);
    };
  }, [attemptId, initial.assessment.recording_enabled, proctored, report, reportFinding, setDeviceProblem]);

  useEffect(() => {
    if (!proctored) return;
    let hiddenAt = 0;
    let offlineAt: string | null = null;
    // One user action fires several browser events: switching tabs fires `blur` and then `visibilitychange`
    // (hidden); coming back fires `visibilitychange` (visible) and `focus`. Coalesce them so one switch is ONE
    // incident: a blur only counts on its own if the page is still visible a moment later (another application,
    // a browser dialog, a second monitor) — never in addition to the tab switch it was part of.
    let blurTimer: number | undefined;
    let blurReported = false;
    const BLUR_SETTLE_MS = 600;
    const onVis = () => {
      if (document.hidden) {
        window.clearTimeout(blurTimer);
        if (hiddenAt) return; // already counted for this switch
        hiddenAt = Date.now();
        report({ event_type: "tab_hidden" }, { fallback: "tab_switch" });
      } else {
        if (!hiddenAt) return; // a "visible" with no recorded switch away is not a return; don't clutter the timeline
        const hidden_ms = Date.now() - hiddenAt;
        hiddenAt = 0;
        report({ event_type: "tab_visible", details: { hidden_ms } });
      }
    };
    const onBlur = () => {
      if (document.hidden || hiddenAt) return;
      window.clearTimeout(blurTimer);
      blurTimer = window.setTimeout(() => {
        if (document.hidden || hiddenAt || document.hasFocus()) return; // it was a tab switch, or focus came back
        blurReported = true;
        report({ event_type: "window_blur" }, { throttleMs: 1500 });
      }, BLUR_SETTLE_MS);
    };
    const onFocus = () => {
      window.clearTimeout(blurTimer);
      if (!blurReported) return; // the return from a tab switch is already recorded as tab_visible
      blurReported = false;
      report({ event_type: "window_focus" }, { throttleMs: 1500 });
    };
    const onFs = () => {
      if (document.fullscreenElement) {
        fsBlocked.current = false;
        setNeedFullscreen(false);
        // Answers held back while fullscreen was off are saved once the server knows it is on again.
        void report({ event_type: "fullscreen_enter" }).then(() => {
          if (deviceBlocked.current || !heldSaves.current.size) return;
          const ids = [...heldSaves.current];
          heldSaves.current.clear();
          ids.forEach((id) => flushRef.current(id));
        });
        return;
      }
      if (sec?.require_fullscreen && !lockedRef.current) { fsBlocked.current = true; setNeedFullscreen(true); report({ event_type: "fullscreen_exit" }); }
    };
    let refusals = 0;
    fullscreenRefused.current = () => {
      if (!document.fullscreenElement) { fsBlocked.current = true; setNeedFullscreen(true); }  // already recorded: never counted twice
      else if (refusals++ < 3) onFs();
    };
    // Offline events cannot be sent while offline: record the time and report both on reconnect.
    const onOffline = () => { offlineAt = new Date().toISOString(); };
    const onOnline = () => {
      if (offlineAt) report({ event_type: "network_lost", details: { offline_at: offlineAt } }).then(() => report({ event_type: "network_restored", details: { offline_at: offlineAt } }));
      offlineAt = null;
    };
    const block = (type: string) => (e: Event) => { e.preventDefault(); report({ event_type: type }, { throttleMs: 5000 }); };
    const onCopy = block("copy_attempt"), onPaste = block("paste_attempt"), onCut = block("cut_attempt");
    const onCtx = block("right_click"), onDrag = block("text_drag");
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if (e.key === "F12" || ((e.ctrlKey || e.metaKey) && ["c", "v", "x", "a", "p", "s", "u"].includes(k)) || ((e.ctrlKey || e.metaKey) && e.shiftKey && ["i", "j", "c"].includes(k))) {
        e.preventDefault();
        report({ event_type: "shortcut_blocked", details: { key: e.key } }, { throttleMs: 5000 });
      }
    };
    const onPop = () => { history.pushState(null, "", location.href); report({ event_type: "back_navigation" }, { throttleMs: 2000 }); };
    const onUnload = () => { if (!lockedRef.current) sendEvent(attemptId, { event_type: "page_close" }, true); };
    history.pushState(null, "", location.href);
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("blur", onBlur);
    window.addEventListener("focus", onFocus);
    window.addEventListener("offline", onOffline);
    window.addEventListener("online", onOnline);
    document.addEventListener("fullscreenchange", onFs);
    if (sec?.block_copy_paste) { document.addEventListener("copy", onCopy); document.addEventListener("paste", onPaste); document.addEventListener("cut", onCut); document.addEventListener("dragstart", onDrag); }
    if (sec?.block_right_click) document.addEventListener("contextmenu", onCtx);
    document.addEventListener("keydown", onKey);
    window.addEventListener("popstate", onPop);
    window.addEventListener("pagehide", onUnload);
    if (sec?.require_fullscreen && !document.fullscreenElement) { fsBlocked.current = true; setNeedFullscreen(true); }
    return () => {
      window.clearTimeout(blurTimer);
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("blur", onBlur);
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("offline", onOffline);
      window.removeEventListener("online", onOnline);
      document.removeEventListener("fullscreenchange", onFs);
      document.removeEventListener("copy", onCopy); document.removeEventListener("paste", onPaste); document.removeEventListener("cut", onCut);
      document.removeEventListener("dragstart", onDrag); document.removeEventListener("contextmenu", onCtx);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("popstate", onPop);
      window.removeEventListener("pagehide", onUnload);
    };
  }, [attemptId, proctored, report, sec?.block_copy_paste, sec?.block_right_click, sec?.require_fullscreen]);

  /** Overlay button: ask for the devices again and hand the new stream to the same binding as the first one. */
  const reconnectDevices = async () => {
    setReconnecting(true);
    setReconnectError(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: true });
      attachStream.current(s); // `check` then reports restored only for the device(s) that were off
    } catch (e) {
      setReconnectError(deviceErrorMessage(e));
    } finally {
      setReconnecting(false);
    }
  };
  // A block replaces any open review / shortcut dialog, so nothing sits above the overlay.
  useEffect(() => { if (deviceProblem) { setReviewOpen(false); setKeysOpen(false); } else setReconnectError(null); }, [deviceProblem]);

  // Connection indicator (both modes).
  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
  }, []);

  // Ask before leaving (both modes); the attempt keeps running server-side regardless.
  useEffect(() => {
    const h = (e: BeforeUnloadEvent) => { if (!lockedRef.current) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, []);

  // ------------------------------------------------ derived
  const sel = (q: Question) => selection[q.id] ?? q.answer.selected;
  const statusOf = (q: Question) => {
    const answered = sel(q).length > 0;
    if (q.answer.marked_for_review) return answered ? "answered_marked" : "marked";
    if (answered) return "answered";
    return q.answer.visited || q.position === idx ? "unanswered" : "not_visited";
  };
  const counts = useMemo(() => {
    const c = { answered: 0, unanswered: 0, marked: 0, answered_marked: 0, not_visited: 0 };
    questions.forEach((q) => { c[statusOf(q) as keyof typeof c]++; });
    return c;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [questions, selection, idx]);
  const q = questions[idx];
  const pending = Object.values(saveState).filter((s) => s === "saving").length;
  const failedIds = questions.filter((qq) => saveState[qq.id] === "failed");
  const failed = failedIds.length;
  const low = remaining <= 60_000;
  const answeredCount = questions.filter((qq) => sel(qq).length > 0).length;
  const unansweredList = questions.filter((qq) => sel(qq).length === 0);
  const markedList = questions.filter((qq) => qq.answer.marked_for_review);

  // ------------------------------------------------ keyboard: ←/→ previous/next, M mark, 1–9 or A–I choose, ? help
  const dialogOpen = reviewOpen || keysOpen || !!warning || superseded;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (locked || dialogOpen || deviceProblem || needFullscreen || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      const inOptions = !!t?.closest?.("[data-options]");
      if (!q) return;
      const k = e.key;
      if (k === "ArrowRight" && !inOptions) { e.preventDefault(); if (idx < questions.length - 1) goTo(idx + 1); }
      else if (k === "ArrowLeft" && !inOptions) { e.preventDefault(); goTo(idx - 1); }
      else if (k.toLowerCase() === "m") { e.preventDefault(); goTo(idx, !q.answer.marked_for_review); }
      else if (k === "?") { e.preventDefault(); setKeysOpen(true); }
      else {
        const n = /^[1-9]$/.test(k) ? Number(k) - 1 : /^[a-i]$/i.test(k) && k.length === 1 ? k.toLowerCase().charCodeAt(0) - 97 : -1;
        if (n >= 0 && n < q.options.length) { e.preventDefault(); choose(q, q.options[n].id); optionRefs.current[n]?.focus(); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  /** Arrow keys move focus between options (radio-group pattern); Space/Enter select. */
  const onOptionsKey = (e: ReactKeyboardEvent) => {
    if (!q) return;
    const i = optionRefs.current.findIndex((el) => el === document.activeElement);
    if (i < 0) return;
    const next = e.key === "ArrowDown" || e.key === "ArrowRight" ? i + 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? i - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const j = (next + q.options.length) % q.options.length;
    optionRefs.current[j]?.focus();
    if (q.qtype !== "multiple") choose(q, q.options[j].id);
  };

  const multi = q?.qtype === "multiple";
  const selectedIdx = q ? q.options.findIndex((o) => sel(q).includes(o.id)) : -1;

  return (
    <div className={cn("flex min-h-screen flex-col bg-surface", proctored && "exam-lock")}>
      {/* top bar */}
      <header className="sticky top-0 z-20 flex min-h-14 flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-slate-200 bg-white px-4 py-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-semibold text-slate-900">{initial.assessment.name}</span>
            {proctored && <Badge tone="slate" className="hidden shrink-0 sm:inline-flex"><ShieldCheck className="mr-1 h-3 w-3" aria-hidden />Proctored</Badge>}
          </div>
          <div className="text-[11px] text-slate-500">
            Attempt {initial.attempt.attempt_number}{proctored ? <span className="sm:hidden"> · Proctored</span> : " · Normal"} · ends {fmtDateTime(initial.attempt.deadline_at, { dateStyle: undefined, timeStyle: "medium" })}
            {initial.attempt.deadline_reason === "window_close" && " (window close)"}
          </div>
        </div>
        <div className="flex items-center gap-2 sm:gap-3">
          {offline && <span className="flex items-center gap-1 text-xs text-amber-700" role="status"><WifiOff className="h-3.5 w-3.5" /><span className="hidden sm:inline">Reconnecting; the clock keeps running</span></span>}
          <span className="text-xs text-slate-500" role="status" aria-live="polite">
            {pending ? <span className="inline-flex items-center gap-1"><Loader2 className="h-3 w-3 animate-spin" /> Saving…</span>
              : failed ? <span className="font-medium text-red-600">{failed} not saved</span> : <span className="inline-flex items-center gap-1 text-emerald-700"><CheckCircle2 className="h-3 w-3" /> All saved</span>}
          </span>
          <div className={cn("flex h-control items-center gap-1.5 rounded-control px-3 font-mono text-[15px] font-semibold tabular-nums",
            low ? "bg-red-600 text-white" : "bg-slate-900 text-white")} role="timer" aria-label={`Time remaining ${fmtDuration(remaining)}`} aria-live={low ? "assertive" : "off"}>
            <Clock className="h-4 w-4" aria-hidden /> {fmtDuration(remaining)}
          </div>
          <Button variant="ghost" size="icon" className="hidden sm:inline-flex" aria-label="Keyboard shortcuts" onClick={() => setKeysOpen(true)}><Keyboard className="h-4 w-4" /></Button>
          <Button onClick={() => setReviewOpen(true)} disabled={locked}>Review & submit</Button>
        </div>
      </header>
      <div className="sticky top-14 z-10 h-1 bg-slate-200/60" role="progressbar" aria-label="Questions answered" aria-valuemin={0} aria-valuenow={answeredCount} aria-valuemax={questions.length}>
        <div className="h-full bg-accent-600 transition-[width] duration-300" style={{ width: `${questions.length ? (answeredCount / questions.length) * 100 : 0}%` }} />
      </div>

      <div className="mx-auto grid w-full max-w-6xl flex-1 gap-5 p-4 lg:grid-cols-[1fr_280px]">
        {/* question */}
        <main>
          {q && (
            <Card key={q.id} className="p-5 sm:p-7 animate-fade-in">
              <div className="mb-5 flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex items-center gap-2 text-xs font-semibold text-slate-500">
                  <span className="grid h-7 min-w-7 place-items-center rounded-lg bg-accent-600 px-1.5 text-sm font-bold text-white">{idx + 1}</span>
                  of {questions.length} · {answeredCount} answered
                  {q.answer.marked_for_review && <Badge tone="amber">Marked for review</Badge>}
                </div>
                <div className="flex items-center gap-3 text-xs text-slate-500">
                  <span>{q.marks} mark{q.marks === 1 ? "" : "s"}{q.negative_marks ? ` · −${q.negative_marks} if wrong` : ""}</span>
                  <SaveIndicator s={saveState[q.id]} onRetry={() => flush(q.id)} />
                </div>
              </div>
              {q.scenario && <div className="mb-4 whitespace-pre-wrap rounded-md border-l-4 border-accent-500 bg-accent-50/60 px-4 py-3 text-[15px] leading-relaxed text-slate-700">{q.scenario}</div>}
              <h2 id={`q-${q.id}`} className="whitespace-pre-wrap text-base font-medium leading-relaxed text-slate-900 sm:text-[17px]">{q.title}</h2>
              {q.description && <p className="mt-2 whitespace-pre-wrap text-[15px] leading-relaxed text-slate-600">{q.description}</p>}
              {q.image_url && <img src={q.image_url} alt="Question illustration" className="mt-4 max-h-72 rounded border border-slate-200" draggable={false} />}
              <p className="mt-3 text-xs text-slate-500">
                {multi ? <>Select all that apply. {initial.assessment.multi_select_mode === "exact" ? "Full marks only for exactly the correct set." : "Partial credit; wrong selections reduce the score."}</> : "Choose one answer."}
              </p>
              <div role={multi ? "group" : "radiogroup"} aria-labelledby={`q-${q.id}`} data-options onKeyDown={onOptionsKey} className="mt-4 space-y-2.5">
                {q.options.map((o, i) => {
                  const on = sel(q).includes(o.id);
                  const tabbable = multi || (selectedIdx >= 0 ? i === selectedIdx : i === 0);
                  return (
                    <button key={o.id} ref={(el) => { optionRefs.current[i] = el; }} type="button" onClick={() => choose(q, o.id)}
                      role={multi ? "checkbox" : "radio"} aria-checked={on} aria-label={`Option ${letter(i)}: ${o.text}`} aria-disabled={locked || !!deviceProblem || undefined}
                      tabIndex={tabbable ? 0 : -1} disabled={locked || !!deviceProblem}
                      className={cn("flex w-full items-start gap-3 rounded-lg border px-4 py-3.5 text-left text-[15px] leading-relaxed transition-colors",
                        on ? "border-accent-600 bg-accent-50 ring-1 ring-accent-600" : "border-slate-200 bg-white hover:border-accent-300 hover:bg-slate-50",
                        locked && "cursor-not-allowed opacity-70")}>
                      <span aria-hidden className={cn("mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center border text-xs font-semibold",
                        multi ? "rounded" : "rounded-full", on ? "border-transparent bg-accent-600 text-white" : "border-slate-300 text-slate-500")}>
                        {letter(i)}
                      </span>
                      <span className="whitespace-pre-wrap text-slate-800">{o.text}</span>
                    </button>
                  );
                })}
              </div>
              <div className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" size="sm" disabled={locked || idx === 0 || navMode === "locked"} onClick={() => goTo(idx - 1)}><ChevronLeft className="h-4 w-4" /> Previous</Button>
                  <Button variant="secondary" size="sm" disabled={locked} aria-pressed={q.answer.marked_for_review} onClick={() => goTo(idx, !q.answer.marked_for_review)}>
                    <Flag className={cn("h-4 w-4", q.answer.marked_for_review && "fill-amber-400 text-amber-500")} /> {q.answer.marked_for_review ? "Marked for review" : "Mark for review"}
                  </Button>
                  {sel(q).length > 0 && <Button variant="ghost" size="sm" disabled={locked} onClick={() => clearAnswer(q)}>Clear answer</Button>}
                </div>
                {idx < questions.length - 1
                  ? <Button size="sm" disabled={locked || !canGo(idx + 1)} onClick={() => goTo(idx + 1)}>Next <ChevronRight className="h-4 w-4" /></Button>
                  : <Button size="sm" disabled={locked} onClick={() => setReviewOpen(true)}>Review & submit</Button>}
              </div>
            </Card>
          )}
        </main>

        {/* palette */}
        <aside className="space-y-4" aria-label="Question palette">
          {proctored && (
            // Below the two-column layout the palette stacks under the question: keep the self-view thumbnail-sized there.
            <Card className="ml-auto w-full max-w-[240px] overflow-hidden lg:max-w-none">
              <div className="relative aspect-[4/3] bg-navy-950">
                <video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" aria-label="Your camera (self-view)" />
                <div className="absolute left-2 top-2 flex items-center gap-1 rounded-full bg-black/45 px-2 py-0.5 text-[10px] font-medium text-white"><ShieldCheck className="h-3 w-3" aria-hidden /> Proctored</div>
              </div>
              <div className="space-y-2 px-3 py-2.5 text-[11px] text-slate-600">
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1"><Camera className="h-3 w-3" aria-hidden /> Camera {devices.camera ? "on" : <span className="font-semibold text-red-600">off</span>}</span>
                  <span className="flex items-center gap-1"><Mic className="h-3 w-3" aria-hidden /> Mic {devices.microphone ? "on" : <span className="font-semibold text-red-600">off</span>}
                    {devices.microphone && <MicLevel stream={liveStream} />}</span>
                </div>
                <SelfViewIndicators status={monitor} />
                {notice && (
                  <p role="status" className="rounded-control border border-slate-200 bg-slate-50 px-2 py-1.5 text-[11px] text-slate-600 animate-fade-in">{notice}</p>
                )}
              </div>
            </Card>
          )}
          <Card className="p-4">
            <div className="mb-3 text-xs font-semibold uppercase tracking-wide text-slate-500">Questions</div>
            <div className="grid grid-cols-8 gap-1.5 sm:grid-cols-10 lg:grid-cols-6">
              {questions.map((qq) => {
                const st = statusOf(qq);
                const ss = saveState[qq.id];
                const disabled = !canGo(qq.position) && qq.position !== idx;
                return (
                  <button key={qq.id} type="button" disabled={disabled} onClick={() => goTo(qq.position)} aria-current={qq.position === idx ? "step" : undefined}
                    aria-label={`Question ${qq.position + 1}: ${titleCase(st)}${ss === "failed" ? ", not saved" : ss === "saving" ? ", saving" : ""}`}
                    className={cn("relative h-9 rounded text-xs font-semibold tabular-nums transition-colors disabled:cursor-not-allowed disabled:opacity-40",
                      (st === "answered" || st === "answered_marked") && "bg-accent-600 text-white",
                      st === "marked" && "bg-amber-400 text-amber-950",
                      st === "unanswered" && "border border-slate-300 bg-white text-slate-700",
                      st === "not_visited" && "bg-slate-100 text-slate-500",
                      ss === "failed" && "ring-2 ring-red-500",
                      qq.position === idx && ss !== "failed" && "ring-2 ring-slate-900 ring-offset-1")}>
                    {qq.position + 1}
                    {st === "answered_marked" && <span aria-hidden className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border border-white bg-amber-400" />}
                    {ss === "saving" && <span aria-hidden className="absolute -bottom-0.5 -right-0.5 h-2 w-2 animate-pulse rounded-full bg-slate-400" />}
                  </button>
                );
              })}
            </div>
            <ul className="mt-4 space-y-1.5 text-[11px] text-slate-600">
              <Legend cls="bg-accent-600" label="Answered" n={counts.answered} />
              <Legend cls="border border-slate-300 bg-white" label="Unanswered" n={counts.unanswered} />
              <Legend cls="bg-slate-100" label="Not visited" n={counts.not_visited} />
              <Legend cls="bg-amber-400" label="Marked for review" n={counts.marked} />
              <Legend cls="bg-accent-600 ring-2 ring-amber-400" label="Answered and marked" n={counts.answered_marked} />
              {failed > 0 && <Legend cls="bg-white ring-2 ring-red-500" label="Not saved" n={failed} />}
            </ul>
            {navMode !== "free" && (
              <p className="mt-3 flex gap-1.5 text-[11px] text-slate-500"><Lock className="h-3.5 w-3.5 shrink-0" />
                {navMode === "locked" ? "Locked navigation: once you move on, earlier questions can't be reopened." : "Sequential navigation: questions open in order."}</p>
            )}
          </Card>
        </aside>
      </div>

      {/* overlays */}
      {(deviceProblem || needFullscreen) && !locked && (
        <BlockingOverlay>
          <Card className="max-w-md p-6 text-center">
            <AlertTriangle className="mx-auto h-8 w-8 text-amber-500" aria-hidden />
            <p id="exam-block-msg" className="mt-3 text-sm text-slate-700">{deviceProblem ?? "This examination must be taken in fullscreen. Leaving fullscreen is recorded."}</p>
            {deviceProblem && (
              <p className="mt-2 flex justify-center gap-4 text-xs text-slate-600">
                <span>Camera: <b className={devices.camera ? "text-emerald-700" : "text-red-600"}>{devices.camera ? "on" : "off"}</b></span>
                <span>Microphone: <b className={devices.microphone ? "text-emerald-700" : "text-red-600"}>{devices.microphone ? "on" : "off"}</b></span>
              </p>
            )}
            {deviceProblem && <p className="mt-2 text-xs text-slate-500">Answers cannot be changed or saved until both are on. Anything not yet saved is saved automatically afterwards.</p>}
            <p className="mt-1 text-xs text-slate-500" aria-live="off">Time remaining: {formatCountdown(remaining)}</p>
            {deviceProblem && reconnectError && <p role="alert" className="mt-3 rounded-control border border-danger-line bg-danger-soft px-3 py-2 text-left text-xs text-danger-ink">{reconnectError}</p>}
            <div className="mt-4 flex justify-center gap-2">
              {deviceProblem && <Button onClick={reconnectDevices} loading={reconnecting}><Camera className="h-4 w-4" aria-hidden /> Reconnect devices</Button>}
              {!deviceProblem && needFullscreen && <Button onClick={() => document.documentElement.requestFullscreen().catch(() => {})}><Maximize className="h-4 w-4" aria-hidden /> Return to fullscreen</Button>}
            </div>
          </Card>
        </BlockingOverlay>
      )}
      <Dialog open={!!warning} onOpenChange={() => setWarning(null)} title={warning?.title ?? ""}
        footer={<Button onClick={() => setWarning(null)}>I understand</Button>}>
        <p className="flex gap-2 text-sm text-slate-700"><CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />{warning?.body}</p>
      </Dialog>
      <Dialog open={superseded} onOpenChange={() => {}} title="This examination is open in another tab"
        footer={<Button onClick={resumeHere}>Continue in this tab instead</Button>}>
        <p className="text-sm text-slate-700">The examination was opened in another tab or device, so this tab has stopped saving answers. Close this tab, or continue here (the other tab then stops saving).
          {proctored && " Using more than one session is recorded."} The clock has not paused.</p>
      </Dialog>
      <Dialog open={keysOpen} onOpenChange={setKeysOpen} title="Keyboard shortcuts">
        <ul className="space-y-1.5 text-sm text-slate-700">
          <li><Kbd>←</Kbd> <Kbd>→</Kbd> previous / next question</li>
          <li><Kbd>1</Kbd>–<Kbd>9</Kbd> or <Kbd>A</Kbd>–<Kbd>I</Kbd> choose an option</li>
          <li><Kbd>↑</Kbd> <Kbd>↓</Kbd> move between options; <Kbd>Space</Kbd> selects</li>
          <li><Kbd>M</Kbd> mark or unmark for review</li>
          <li><Kbd>Tab</Kbd> move through the page</li>
        </ul>
      </Dialog>
      <Dialog open={reviewOpen} onOpenChange={setReviewOpen} title="Submit your examination?"
        description="After submitting you cannot change any answer."
        footer={<>
          <Button variant="secondary" onClick={() => setReviewOpen(false)}>Keep working</Button>
          <Button loading={submitting} disabled={pending > 0} onClick={submit}>Submit examination</Button>
        </>}>
        <div className="space-y-3 text-sm text-slate-700">
          <div className="grid grid-cols-3 gap-2">
            <Tally label="Answered" n={counts.answered + counts.answered_marked} />
            <Tally label="Unanswered" n={unansweredList.length} warn={unansweredList.length > 0} />
            <Tally label="Marked for review" n={markedList.length} warn={markedList.length > 0} />
          </div>
          <JumpList label="Unanswered" items={unansweredList} canGo={canGo} onGo={(p) => { setReviewOpen(false); goTo(p); }} />
          <JumpList label="Marked for review" items={markedList} canGo={canGo} onGo={(p) => { setReviewOpen(false); goTo(p); }} />
          {failed > 0 && <p className="text-red-600">{failed} answer(s) failed to save (questions {failedIds.map((x) => x.position + 1).join(", ")}). Retry them before submitting, otherwise the last saved answer is used.</p>}
          {pending > 0 && <p className="text-slate-500" role="status">Waiting for answers to finish saving…</p>}
          <p className="text-xs text-slate-500">Time remaining: {fmtDuration(remaining)}.</p>
        </div>
      </Dialog>
    </div>
  );
}

/**
 * Full-screen block used while a device is off or fullscreen was left. It is a real modal: focus moves into it,
 * Tab cycles inside it, focus that lands outside is pulled back, and focus returns where it was when it closes.
 */
function BlockingOverlay({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = ref.current!;
    const before = document.activeElement as HTMLElement | null;
    const focusables = () => Array.from(root.querySelectorAll<HTMLElement>('button:not(:disabled), [href], [tabindex]:not([tabindex="-1"])'));
    const focusIn = () => (focusables()[0] ?? root).focus();
    focusIn();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab" || (document.activeElement as HTMLElement | null)?.closest?.('[role="dialog"]')) return;
      const f = focusables();
      e.preventDefault();
      if (!f.length) return root.focus();
      const i = f.indexOf(document.activeElement as HTMLElement);
      f[(i + (e.shiftKey ? -1 : 1) + f.length) % f.length].focus();
    };
    // A warning dialog may open on top (it traps focus itself); anything else is pulled back in.
    const onFocus = (e: FocusEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && !root.contains(t) && !t.closest?.('[role="dialog"]')) focusIn();
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocus);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocus);
      before?.focus?.();
    };
  }, []);
  return (
    <div ref={ref} tabIndex={-1} className="fixed inset-0 z-40 flex items-center justify-center bg-navy-950/70 p-6" role="alertdialog" aria-modal="true" aria-labelledby="exam-block-msg">
      {children}
    </div>
  );
}

/**
 * Small live microphone level bar for the self-view, from an AnalyserNode on the real audio track. It only shows the
 * candidate that the microphone is picking up sound; silence is never reported or treated as a violation.
 */
function MicLevel({ stream }: { stream: MediaStream | null }) {
  const { level } = useMicLevel(stream);
  const pct = Math.round(level * 100);
  return (
    <span className="ml-1 inline-block h-1.5 w-10 overflow-hidden rounded-full bg-slate-200" role="meter" aria-label="Microphone input level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <span className={cn("block h-full rounded-full", level > MIC_THRESHOLD ? "bg-emerald-500" : "bg-slate-400")} style={{ width: `${pct}%` }} />
    </span>
  );
}

/**
 * Live, calm read-outs of the on-device checks (faces, phone, speech). They describe what the detector currently
 * sees; only sustained findings are recorded, and every record is for human review.
 */
function SelfViewIndicators({ status }: { status: MonitorStatus | null }) {
  if (!status) return null;
  const models = status.engine === "models";
  const items: { label: string; value: string; attention: boolean }[] = [
    { label: "Faces", value: status.faces == null ? "—" : String(status.faces), attention: (status.faces ?? 1) !== 1 },
    { label: "Phone", value: !models || status.phone == null ? "—" : status.phone ? "yes" : "no", attention: !!status.phone },
    { label: "Voice", value: status.voice ?? "—", attention: status.voice === "speaking" },
  ];
  return (
    <div>
      <dl className="grid grid-cols-3 gap-1.5" aria-label="On-device checks">
        {items.map((it) => (
          <div key={it.label} className="rounded-control border border-slate-200 px-2 py-1">
            <dt className="text-[10px] uppercase tracking-wide text-slate-400">{it.label}</dt>
            <dd className={cn("font-medium tabular-nums", it.attention ? "text-amber-700" : "text-slate-700")}>{it.value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-1.5 text-[10px] leading-snug text-slate-400">
        {status.engine === "loading" ? "Starting on-device checks…"
          : models ? "On-device checks. Nothing here is a decision; a reviewer looks at anything recorded."
            : "Basic camera checks only on this device."}
      </p>
    </div>
  );
}

function Tally({ label, n, warn }: { label: string; n: number; warn?: boolean }) {
  return <div className="rounded border border-slate-200 p-2"><div className="text-xs text-slate-500">{label}</div><div className={cn("text-lg font-semibold tabular-nums", warn && "text-amber-700")}>{n}</div></div>;
}

function JumpList({ label, items, canGo, onGo }: { label: string; items: Question[]; canGo: (p: number) => boolean; onGo: (p: number) => void }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="mb-1 text-xs font-medium text-slate-500">{label}: questions</div>
      <div className="flex flex-wrap gap-1">
        {items.map((x) => (
          <button key={x.id} type="button" disabled={!canGo(x.position)} onClick={() => onGo(x.position)} aria-label={`Go to question ${x.position + 1}`}
            className="h-7 min-w-7 rounded border border-slate-300 px-1.5 text-xs font-semibold tabular-nums text-slate-700 hover:border-accent-400 disabled:opacity-40">{x.position + 1}</button>
        ))}
      </div>
    </div>
  );
}

function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-slate-300 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px]">{children}</kbd>;
}

function SaveIndicator({ s, onRetry }: { s?: SaveState; onRetry: () => void }) {
  return (
    <span role="status" aria-live="polite">
      {s === "saving" ? <span className="inline-flex items-center gap-1 text-slate-500"><Loader2 className="h-3 w-3 animate-spin" /> Saving</span>
        : s === "saved" ? <span className="inline-flex items-center gap-1 text-emerald-700"><CheckCircle2 className="h-3 w-3" /> Saved</span>
          : s === "failed" ? <button type="button" onClick={onRetry} className="inline-flex items-center gap-1 font-medium text-red-600 hover:underline"><CircleAlert className="h-3 w-3" /> Not saved: retry</button>
            : null}
    </span>
  );
}

function Legend({ cls, label, n }: { cls: string; label: string; n: number }) {
  return <li className="flex items-center justify-between"><span className="flex items-center gap-2"><span aria-hidden className={cn("h-3 w-3 rounded-sm", cls)} />{label}</span><span className="tabular-nums">{n}</span></li>;
}
