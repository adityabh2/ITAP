import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check, ImageOff, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Badge, Button, Card, CardHeader, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, PageHeader, Select, Spinner, StatCard,
  StatusBadge, TBody, Td, Textarea, Th, THead, Table, Tabs, TabsContent, TabsList, TabsTrigger, type Tone,
} from "@/components/ui";
import { api, get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useSkills } from "@/hooks/useApi";
import { cn, fmtDateTime, pct, titleCase } from "@/utils";
import { AiFlagNote, ModeBadge, REVIEW_TYPES, SUBMIT_REASONS, ServerClockNote, qtypeLabel } from "@/components/shared/assessment";

const fmtPrecise = (v?: string | null) => fmtDateTime(v, { timeStyle: "medium" });

const OUTCOME: Record<string, { tone: Tone; label: string }> = {
  correct: { tone: "green", label: "Correct" }, partial: { tone: "amber", label: "Partial" },
  wrong: { tone: "red", label: "Wrong" }, unanswered: { tone: "slate", label: "Unanswered" },
};
const ACTION_TONE: Record<string, Tone> = { logged: "slate", warn: "amber", final_warn: "red", submit: "red" };
const CLASSIFY = [
  { v: "pending", l: "Pending review" }, { v: "false_positive", l: "False positive" },
  { v: "technical_issue", l: "Technical issue" }, { v: "confirmed", l: "Confirmed" },
];
const DECISIONS = [
  { v: "approved", l: "Approve result as is" }, { v: "adjusted", l: "Adjust score" }, { v: "false_positive", l: "False positive" },
  { v: "technical_issue", l: "Technical issue" }, { v: "confirmed", l: "Confirmed violation" }, { v: "escalated", l: "Escalate" },
  { v: "note", l: "Add note only (keeps item open)" },
];

function Details({ d }: { d: Record<string, any> | null | undefined }) {
  const entries = Object.entries(d ?? {});
  if (!entries.length) return null;
  return (
    <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-500">
      {entries.map(([k, v]) => <span key={k}><span className="text-slate-400">{k}:</span> {typeof v === "object" ? JSON.stringify(v) : String(v)}</span>)}
    </div>
  );
}

/** Authenticated evidence fetch → object URL (revoked on unmount). */
function useEvidenceUrl(path: string | null) {
  const [state, setState] = useState<{ url?: string; error?: string; loading: boolean }>({ loading: !!path });
  useEffect(() => {
    if (!path) return;
    let url: string | undefined;
    let alive = true;
    setState({ loading: true });
    api<Blob>(path)
      .then((b) => { url = URL.createObjectURL(b); if (alive) setState({ url, loading: false }); else URL.revokeObjectURL(url); })
      .catch((e) => alive && setState({ error: (e as Error).message, loading: false }));
    return () => { alive = false; if (url) URL.revokeObjectURL(url); };
  }, [path]);
  return state;
}

function Snapshot({ s, onOpen }: { s: any; onOpen: (url: string) => void }) {
  const fetchable = s.capture_ok && !s.deleted_at;
  const img = useEvidenceUrl(fetchable ? `/evidence/snapshots/${s.id}` : null);
  return (
    <figure className="overflow-hidden rounded-md border border-slate-200 bg-white">
      <div className="flex aspect-video items-center justify-center bg-slate-100">
        {!s.capture_ok ? (
          <div className="px-3 text-center text-xs text-red-700"><ImageOff className="mx-auto mb-1 h-4 w-4" />Capture failed: {s.failure_reason || "no reason reported"}</div>
        ) : s.deleted_at ? (
          <div className="px-3 text-center text-xs text-slate-500">Deleted under the retention policy ({fmtDateTime(s.deleted_at)})</div>
        ) : img.loading ? <Spinner /> : img.error ? (
          <div className="px-3 text-center text-xs text-red-700">{img.error}</div>
        ) : (
          <button className="h-full w-full" onClick={() => img.url && onOpen(img.url)}><img src={img.url} alt={`Snapshot ${s.id}`} className="h-full w-full object-cover" /></button>
        )}
      </div>
      <figcaption className="px-2 py-1.5 text-[11px] text-slate-500">
        {fmtPrecise(s.at)}{s.event_id ? ` · event #${s.event_id}` : ""}
      </figcaption>
    </figure>
  );
}

/** Camera / microphone indicators raised by the candidate's on-device detector. */
const AI_INDICATORS: Record<string, string> = {
  multiple_people: "Another person in view", multiple_faces: "More than one face in view",
  phone_detected: "Mobile phone in view", voice_detected: "Speech near the candidate",
};
const fmtSecs = (ms?: number | null) => (ms ? `${Math.max(1, Math.round(ms / 1000))} s` : null);
const fmtConf = (c?: number | null) => (c != null ? `${Math.round(c * (c <= 1 ? 100 : 1))}%` : "n/a");

/**
 * The attempt's AI indicators, each with the snapshot captured for it (fetched through the audited evidence endpoint)
 * and its own classification control. They are observations for a person to judge, never a finding by themselves.
 */
function AiIndicators({ events, snapshots, canReview, onClassify, onOpen }: {
  events: any[]; snapshots: any[]; canReview: boolean; onClassify: (evId: number, status: string) => void; onOpen: (url: string) => void;
}) {
  const flags = events.filter((e) => e.event_type in AI_INDICATORS);
  const unavailable = events.filter((e) => e.event_type === "detector_unavailable");
  if (!flags.length && !unavailable.length) return null;
  return (
    <Card>
      <CardHeader title={`AI indicators (${flags.length})`}
        description="Raised on the candidate's device when another person, a phone or sustained speech was detected. AI indicator — needs human review; never proof on its own." />
      {unavailable.length > 0 && (
        <p className="mx-5 mt-4 rounded-control border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          Person and phone detection was not available on this device for part of the attempt; only the basic camera checks ran. {unavailable[0].explanation ?? ""}
        </p>
      )}
      {flags.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {flags.map((ev) => {
            const snaps = snapshots.filter((s) => s.event_id === ev.id);
            return (
              <li key={ev.id} className="grid gap-4 px-5 py-4 sm:grid-cols-[200px_1fr]">
                <div>
                  {snaps.length ? <Snapshot s={snaps[0]} onOpen={onOpen} />
                    : <div className="flex aspect-video items-center justify-center rounded-md border border-dashed border-slate-200 bg-slate-50 px-3 text-center text-[11px] text-slate-500">
                      {ev.event_type === "voice_detected" ? "Audio is not recorded; no image for this indicator" : "No snapshot stored for this indicator"}</div>}
                </div>
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900">{AI_INDICATORS[ev.event_type]}</span>
                    <Badge tone={ev.severity === "high" ? "amber" : "slate"}>{titleCase(ev.severity ?? "info")}</Badge>
                    <Badge tone="amber">AI indicator — needs human review</Badge>
                  </div>
                  <div className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-slate-500">
                    <span className="tabular-nums">{fmtPrecise(ev.at)}</span>
                    <span>Confidence {fmtConf(ev.ai_confidence)}</span>
                    {fmtSecs(ev.duration_ms) && <span>Lasted {fmtSecs(ev.duration_ms)}</span>}
                    <span>Event #{ev.id}</span>
                  </div>
                  {ev.explanation && <p className="text-sm text-slate-700">{ev.explanation}</p>}
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {canReview ? (
                      <Select className="h-8 w-44 py-1 text-xs" value={ev.review_status} aria-label={`Classification of event ${ev.id}`}
                        onChange={(e) => onClassify(ev.id, e.target.value)}>
                        {CLASSIFY.map((c) => <option key={c.v} value={c.v}>{c.l}</option>)}
                      </Select>
                    ) : <StatusBadge status={ev.review_status} />}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function Recording({ r }: { r: any }) {
  const [play, setPlay] = useState(false);
  const vid = useEvidenceUrl(play && !r.deleted_at ? `/evidence/recordings/${r.id}` : null);
  return (
    <div className="rounded-md border border-slate-200 p-3">
      <div className="flex items-center justify-between text-sm">
        <span>Chunk {r.chunk_no} · {fmtPrecise(r.at)} · {(r.size_bytes / 1024 / 1024).toFixed(1)} MB</span>
        {r.deleted_at ? <span className="text-xs text-slate-500">Deleted under retention policy</span>
          : !play && <Button size="sm" variant="secondary" onClick={() => setPlay(true)}>Load</Button>}
      </div>
      {play && (vid.loading ? <Loading /> : vid.error ? <ErrorBox error={vid.error} /> : vid.url && <video controls src={vid.url} className="mt-2 w-full rounded" />)}
    </div>
  );
}

function DecisionForm({ item, maxScore, score, onDone }: { item: any; maxScore?: number; score?: number; onDone: () => void }) {
  const [decision, setDecision] = useState(item.item_type === "ai_flag" || item.item_type === "proctoring_flag" ? "false_positive" : "approved");
  const [note, setNote] = useState("");
  const [adj, setAdj] = useState(score != null ? String(score) : "");
  const [err, setErr] = useState("");
  const decide = useAction((b: any) => post(`/review-queue/${item.id}/decision`, b), { success: "Decision recorded", invalidate: [["review-queue"]], onSuccess: () => { setNote(""); onDone(); } });

  function submit() {
    if (note.trim().length < 3) return setErr("A note explaining the decision is required");
    const body: any = { decision, note: note.trim() };
    if (decision === "adjusted") {
      const n = Number(adj);
      if (adj === "" || Number.isNaN(n)) return setErr("Enter the adjusted score");
      if (maxScore != null && (n < -maxScore || n > maxScore)) return setErr(`Score must be between ${-maxScore} and ${maxScore}`);
      body.adjusted_score = n;
    }
    setErr("");
    decide.mutate(body);
  }

  return (
    <div className="space-y-3 rounded-md bg-slate-50 p-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Decision">
          <Select value={decision} onChange={(e) => setDecision(e.target.value)}>{DECISIONS.map((d) => <option key={d.v} value={d.v}>{d.l}</option>)}</Select>
        </Field>
        {decision === "adjusted" && (
          <Field label={`Adjusted score${maxScore != null ? ` (of ${maxScore})` : ""}`} hint="The original computed score is preserved and shown alongside.">
            <Input type="number" step="0.25" value={adj} onChange={(e) => setAdj(e.target.value)} />
          </Field>
        )}
      </div>
      {["false_positive", "technical_issue", "confirmed"].includes(decision) && (
        <p className="text-xs text-slate-500">Also applies this classification to the attempt’s proctoring events that are still pending review.</p>
      )}
      <Field label="Note (required, audited)" error={err}>
        <Textarea className="min-h-[60px]" value={note} onChange={(e) => setNote(e.target.value)} placeholder="What did you check and why this decision?" />
      </Field>
      <div className="flex justify-end"><Button loading={decide.isPending} onClick={submit}>Record decision</Button></div>
    </div>
  );
}

export default function AttemptReview() {
  const { id } = useParams();
  const { can } = useAuth();
  const canReview = can("exams.review");
  const q = useQuery({ queryKey: ["attempt-review", id], queryFn: () => get<any>(`/attempts/${id}/review`) });
  const skills = useSkills();
  const skillName = useMemo(() => new Map((skills.data ?? []).map((s) => [String(s.id), s.name])), [skills.data]);
  const [lightbox, setLightbox] = useState<string | null>(null);
  const classify = useAction(({ evId, status }: { evId: number; status: string }) => post(`/proctoring-events/${evId}/classify`, { review_status: status }),
    { success: "Event classified", invalidate: [["attempt-review", id]] });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  const adjusted = d.original_score != null && d.score !== d.original_score;
  const hasEvidence = "proctoring_events" in d;
  const refresh = () => { q.refetch(); };

  return (
    <div>
      <Link to="/admin/review" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> Review queue</Link>
      <PageHeader title={`${d.employee} — ${d.assessment}`}
        description={<span className="flex flex-wrap items-center gap-2">
          Attempt #{d.attempt_id} <ModeBadge mode={d.mode} /> <StatusBadge status={d.status} />
          {d.review_status && d.review_status !== "none" && <StatusBadge status={d.review_status} />}
        </span>} />

      {d.result_visible ? (
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
          <StatCard label={d.raw_score < 0 ? "Credited score" : "Score"} value={`${d.credited_score ?? d.score} / ${d.max_score}`}
            hint={d.raw_score < 0 ? `Raw score ${d.raw_score} · credited ${d.credited_score} (never below 0)` : adjusted ? `Original computed score: ${d.original_score}` : "As computed"}
            tone={adjusted ? "warn" : "default"} />
          <StatCard label="Percentage" value={pct(d.percentage)} hint={`Pass mark ${d.pass_percentage}%`} />
          <StatCard label="Result" value={d.passed ? "Pass" : "Fail"} tone={d.passed ? "good" : "bad"} />
          <StatCard label="Correct / wrong" value={`${d.correct_count} / ${d.wrong_count}`} />
          <StatCard label="Unanswered" value={d.unanswered_count} />
        </div>
      ) : (
        <div className="mb-4 rounded-md border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">{d.display_status}</div>
      )}

      <Card className="mb-4">
        <div className="p-5">
          <KeyValue items={[
            ["Started", fmtPrecise(d.started_at)],
            ["Deadline", fmtPrecise(d.deadline_at)],
            ["Submitted", fmtPrecise(d.submitted_at)],
            ["Submission reason", d.submit_reason ? (SUBMIT_REASONS[d.submit_reason] ?? titleCase(d.submit_reason)) : "—"],
          ]} />
          <div className="mt-3"><ServerClockNote /></div>
        </div>
      </Card>

      <Tabs defaultValue={d.review_items?.length ? "review" : "answers"}>
        <TabsList>
          <TabsTrigger value="review">Review items ({d.review_items?.length ?? 0})</TabsTrigger>
          <TabsTrigger value="answers">Answers</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
          {hasEvidence && d.mode === "proctored" && <TabsTrigger value="proctoring">Proctoring ({d.proctoring_events?.length ?? 0})</TabsTrigger>}
          {hasEvidence && d.mode === "proctored" && <TabsTrigger value="evidence">Snapshots & recordings</TabsTrigger>}
        </TabsList>

        <TabsContent value="review">
          {!d.review_items?.length ? <Card><EmptyState title="No review items" description="Nothing has been flagged for this attempt." /></Card> : (
            <div className="space-y-4">
              {d.review_items.map((it: any) => (
                <Card key={it.id}>
                  <CardHeader title={<span className="flex items-center gap-2">{REVIEW_TYPES[it.item_type] ?? it.item_type} <StatusBadge status={it.status} />{it.priority === "high" && <Badge tone="red">High priority</Badge>}</span>}
                    description={<>Raised {fmtDateTime(it.created_at)}{it.assigned_to_name ? ` · assigned to ${it.assigned_to_name}` : ""}</>} />
                  <div className="space-y-4 p-5">
                    {it.item_type === "ai_flag" && <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2"><AiFlagNote /></div>}
                    <p className="whitespace-pre-line text-sm text-slate-700">{it.summary}</p>
                    {it.decisions?.length > 0 && (
                      <div>
                        <div className="label">Decision history</div>
                        <ol className="space-y-2 border-l-2 border-slate-200 pl-4">
                          {it.decisions.map((dec: any) => (
                            <li key={dec.id} className="text-sm">
                              <div className="flex flex-wrap items-center gap-2"><Badge tone={dec.decision === "adjusted" ? "amber" : dec.decision === "escalated" ? "red" : "slate"}>{titleCase(dec.decision)}</Badge>
                                <span className="text-xs text-slate-500">{fmtDateTime(dec.at)} · reviewer #{dec.reviewer_id}</span>
                                {dec.score_after != null && <span className="text-xs text-slate-600">score {dec.score_before} → {dec.score_after}</span>}
                              </div>
                              {dec.note && <p className="mt-0.5 text-slate-700">{dec.note}</p>}
                            </li>
                          ))}
                        </ol>
                      </div>
                    )}
                    {canReview && <DecisionForm item={it} maxScore={d.max_score} score={d.score} onDone={refresh} />}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="answers">
          {!d.result_visible ? <Card><EmptyState title="Not evaluated yet" description={d.display_status} /></Card> : (
            <div className="space-y-3">
              {(d.skill_breakdown ?? []).some((m: any) => m.skill_id) ? (
                <Card>
                  <CardHeader title="By skill" description="Marks obtained ÷ maximum marks of the questions mapped to each skill." />
                  <div className="flex flex-wrap gap-4 p-4 text-sm">
                    {d.skill_breakdown.filter((m: any) => m.skill_id).map((m: any) => (
                      <div key={m.skill_id}><span className="text-slate-500">{m.name}:</span> <b>{pct(m.percentage)}</b> <span className="text-xs text-slate-400">({m.earned}/{m.max} · {m.questions} q)</span></div>
                    ))}
                  </div>
                </Card>
              ) : d.per_skill && Object.keys(d.per_skill).length > 0 && (
                <Card>
                  <CardHeader title="By skill" />
                  <div className="flex flex-wrap gap-4 p-4 text-sm">
                    {Object.entries(d.per_skill).map(([sid, v]: [string, any]) => (
                      <div key={sid}><span className="text-slate-500">{skillName.get(sid) ?? `Skill #${sid}`}:</span> <b>{pct(v.percentage)}</b> <span className="text-xs text-slate-400">({v.earned}/{v.max})</span></div>
                    ))}
                  </div>
                </Card>
              )}
              {(d.module_breakdown ?? []).some((m: any) => m.module_id) && (
                <Card>
                  <CardHeader title="By module" description="Marks obtained ÷ maximum marks per module." />
                  <div className="flex flex-wrap gap-4 p-4 text-sm">
                    {d.module_breakdown.filter((m: any) => m.module_id).map((m: any) => (
                      <div key={m.module_id}><span className="text-slate-500">{m.name}:</span> <b>{pct(m.percentage)}</b> <span className="text-xs text-slate-400">({m.earned}/{m.max})</span></div>
                    ))}
                  </div>
                </Card>
              )}
              {(d.questions ?? []).map((qq: any) => {
                const o = OUTCOME[qq.outcome] ?? OUTCOME.unanswered;
                return (
                  <Card key={qq.id} className="p-4">
                    <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span className="font-semibold text-slate-700">Q{qq.position + 1}</span><span>{qtypeLabel(qq.qtype)}</span>
                      <Badge tone={o.tone}>{o.label}</Badge><span>{qq.earned ?? 0} / {qq.marks} marks</span>
                    </div>
                    {qq.scenario && <p className="mb-2 whitespace-pre-line rounded bg-slate-50 p-2 text-sm text-slate-600">{qq.scenario}</p>}
                    <p className="text-sm font-medium text-slate-800">{qq.title}</p>
                    <ul className="mt-2 space-y-1">
                      {qq.options.map((op: any) => {
                        const sel = (qq.selected ?? []).includes(op.id);
                        return (
                          <li key={op.id} className={cn("flex items-center gap-2 rounded px-2 py-1 text-sm",
                            op.is_correct ? "bg-emerald-50 text-emerald-800" : sel ? "bg-red-50 text-red-800" : "text-slate-600")}>
                            {op.is_correct ? <Check className="h-3.5 w-3.5" /> : sel ? <X className="h-3.5 w-3.5" /> : <span className="w-3.5" />}
                            <span>{op.text}</span>
                            {sel && <Badge tone="blue" className="ml-auto">Selected</Badge>}
                          </li>
                        );
                      })}
                    </ul>
                    {qq.explanation && <p className="mt-2 text-xs text-slate-500"><b>Explanation:</b> {qq.explanation}</p>}
                  </Card>
                );
              })}
            </div>
          )}
        </TabsContent>

        <TabsContent value="timeline">
          <Card>
            <CardHeader title="Attempt timeline" description="Server-recorded events with server timestamps. Answers received after the deadline are rejected and logged." />
            {!d.timeline?.length ? <EmptyState title="No events recorded" /> : (
              <ol className="divide-y divide-slate-100">
                {d.timeline.map((ev: any) => (
                  <li key={ev.id} className="flex gap-4 px-5 py-2.5">
                    <span className="w-44 shrink-0 text-xs tabular-nums text-slate-500">{fmtPrecise(ev.at)}</span>
                    <div>
                      <span className={cn("text-sm font-medium", ev.event_type === "answer_rejected" ? "text-red-700" : ev.event_type === "submitted" ? "text-navy-900" : "text-slate-800")}>{titleCase(ev.event_type)}</span>
                      <Details d={ev.details} />
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </TabsContent>

        {hasEvidence && d.mode === "proctored" && (
          <TabsContent value="proctoring">
            <div className="space-y-4">
              <Card>
                <CardHeader title="Pre-exam checks and consent" />
                <div className="p-5">
                  {!d.proctoring_session ? <p className="text-sm text-slate-500">No device check recorded for this attempt.</p> : (
                    <KeyValue items={[
                      ["Camera", d.proctoring_session.camera_ok ? <Badge tone="green">OK</Badge> : <Badge tone="red">Failed</Badge>],
                      ["Microphone", d.proctoring_session.microphone_ok ? <Badge tone="green">OK</Badge> : <Badge tone="red">Failed</Badge>],
                      ["Proctoring consent", d.proctoring_session.consent_given ? `Given (text v${d.proctoring_session.consent_text_version ?? "?"})` : "Not given"],
                      ["Recording consent", d.proctoring_session.recording_consent ? "Given" : "Not given"],
                      ["Checked at", fmtPrecise(d.proctoring_session.checked_at)],
                      ["Browser", <span className="text-xs">{d.proctoring_session.user_agent ?? "—"}</span>],
                    ]} />
                  )}
                </div>
              </Card>
              <AiIndicators events={d.proctoring_events ?? []} snapshots={d.snapshots ?? []} canReview={canReview} onOpen={setLightbox}
                onClassify={(evId, status) => classify.mutate({ evId, status })} />
              <Card>
                <CardHeader title="Proctoring events" description="Classify each event after reviewing the evidence. AI-sourced events are observations only — never proof of misconduct." />
                {!d.proctoring_events?.length ? <EmptyState title="No proctoring events" /> : (
                  <Table>
                    <THead><Th>Time</Th><Th>Event</Th><Th>Source</Th><Th>#</Th><Th>Action taken</Th><Th>Explanation</Th><Th>Classification</Th></THead>
                    <TBody>
                      {d.proctoring_events.map((ev: any) => (
                        <tr key={ev.id} className={ev.source === "ai" ? "bg-amber-50/30" : ""}>
                          <Td className="whitespace-nowrap text-xs tabular-nums">{fmtPrecise(ev.at)}</Td>
                          <Td className="font-mono text-xs">{ev.event_type}</Td>
                          <Td>
                            <Badge tone={ev.source === "ai" ? "amber" : "slate"}>{ev.source}</Badge>
                            {ev.source === "ai" && <div className="mt-1 text-[11px] text-slate-500">confidence {ev.ai_confidence != null ? `${Math.round(ev.ai_confidence * (ev.ai_confidence <= 1 ? 100 : 1))}%` : "n/a"}</div>}
                          </Td>
                          <Td className="tabular-nums">{ev.occurrence}</Td>
                          <Td><Badge tone={ACTION_TONE[ev.action_taken] ?? "slate"}>{titleCase(ev.action_taken)}</Badge></Td>
                          <Td className="max-w-xs text-xs text-slate-600">{ev.explanation ?? "—"}
                            {ev.duration_ms ? <div className="text-[11px] text-slate-500">Duration {fmtSecs(ev.duration_ms)}</div> : null}
                            {ev.source === "ai" && <div><AiFlagNote /></div>}<Details d={ev.details} /></Td>
                          <Td>
                            {canReview ? (
                              <Select className="h-8 w-40 py-1 text-xs" value={ev.review_status} aria-label="Classification"
                                onChange={(e) => classify.mutate({ evId: ev.id, status: e.target.value })}>
                                {CLASSIFY.map((c) => <option key={c.v} value={c.v}>{c.l}</option>)}
                              </Select>
                            ) : <StatusBadge status={ev.review_status} />}
                          </Td>
                        </tr>
                      ))}
                    </TBody>
                  </Table>
                )}
              </Card>
            </div>
          </TabsContent>
        )}

        {hasEvidence && d.mode === "proctored" && (
          <TabsContent value="evidence">
            <div className="space-y-4">
              <p className="text-xs text-slate-500">Evidence is encrypted at rest. Every view is recorded in the audit log. Files are deleted automatically when their retention period ends.</p>
              <Card>
                <CardHeader title={`Snapshots (${d.snapshots?.length ?? 0})`} />
                {!d.snapshots?.length ? <EmptyState title="No snapshots" description="Snapshots are captured only for configured events." /> : (
                  <div className="grid grid-cols-2 gap-3 p-4 md:grid-cols-4 xl:grid-cols-6">
                    {d.snapshots.map((s: any) => <Snapshot key={s.id} s={s} onOpen={setLightbox} />)}
                  </div>
                )}
              </Card>
              <Card>
                <CardHeader title={`Recordings (${d.recordings?.length ?? 0})`} description="Only present when recording was enabled and the candidate gave recording consent." />
                {!d.recordings?.length ? <EmptyState title="No recordings" /> : (
                  <div className="space-y-2 p-4">{d.recordings.map((r: any) => <Recording key={r.id} r={r} />)}</div>
                )}
              </Card>
            </div>
          </TabsContent>
        )}
      </Tabs>

      {lightbox && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/80 p-6" onClick={() => setLightbox(null)} role="dialog" aria-label="Snapshot">
          <img src={lightbox} alt="Snapshot enlarged" className="max-h-full max-w-full rounded" />
        </div>
      )}
    </div>
  );
}
