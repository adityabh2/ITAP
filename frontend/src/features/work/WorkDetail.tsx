import { useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, CheckCircle2, Clock, Gauge, MessageSquare, Star } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, PageHeader,
  ProgressBar, Select, StatusBadge, Textarea,
} from "@/components/ui";
import { get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useSkills } from "@/hooks/useApi";
import { cn, fmtDate, fmtDateTime, titleCase } from "@/utils";
import {
  DIFFICULTY, EMPLOYEE_WORK_STATUSES, EvidenceLink, isHttpUrl, PRIORITIES, PriorityBadge, QUALITY_DESCRIPTIONS,
} from "@/components/shared/performance";

export default function WorkDetail() {
  const { id } = useParams();
  const loc = useLocation();
  const { me } = useAuth();
  const isMyRoute = loc.pathname.startsWith("/my/");
  const backTo = isMyRoute ? "/my/insights/work" : "/admin/results/work";
  const key = ["work-item", id];
  const q = useQuery({ queryKey: key, queryFn: () => get<any>(`/work-items/${id}`) });

  if (q.isLoading) return <Loading />;
  if (q.error) return <div><BackLink to={backTo} /><ErrorBox error={q.error} /></div>;
  const w = q.data;
  const isAssignee = me?.user.id === w.assignee_id;
  const closed = ["verified", "cancelled"].includes(w.status);
  const locked = closed || w.status === "awaiting_verification";

  return (
    <div>
      <BackLink to={backTo} />
      <PageHeader
        title={w.title}
        description={<span className="flex flex-wrap items-center gap-2">
          <StatusBadge status={w.status} /><PriorityBadge priority={w.priority} />
          {w.overdue && <Badge tone="red">Overdue</Badge>}
          <span>Assigned to {w.assignee ?? "—"}{w.assigned_by_name ? ` by ${w.assigned_by_name}` : ""} on {fmtDate(w.assigned_date)}</span>
        </span>}
        actions={<>
          {w.can_manage && !closed && <ManagerActions w={w} />}
          {w.can_verify && w.status === "awaiting_verification" && <VerifyActions w={w} />}
        </>}
      />

      {w.blocker && w.status === "blocked" && (
        <div className="mb-4 flex gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" /><div><span className="font-medium">Blocked: </span>{w.blocker}</div>
        </div>
      )}
      {w.status === "in_progress" && w.review_comment && !w.verified_at && (
        <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          <span className="font-medium">Returned by reviewer: </span>{w.review_comment}
        </div>
      )}

      <Measures w={w} />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <CardHeader title="Details" />
            <div className="space-y-4 p-5">
              <KeyValue items={[
                ["Project", w.project], ["Work category", w.work_category], ["Related skill", w.skill], ["Department", w.department],
                ["Difficulty", DIFFICULTY[w.difficulty] ?? w.difficulty], ["Due date", fmtDate(w.due_date)],
              ]} />
              <TextBlock label="Description" text={w.description} />
              <TextBlock label="Expected outcome" text={w.expected_outcome} />
              <TextBlock label="Acceptance criteria" text={w.acceptance_criteria} />
            </div>
          </Card>

          {isAssignee && !locked && <ProgressForm w={w} />}
          {isAssignee && w.status === "awaiting_verification" && (
            <Card className="px-5 py-4 text-sm text-slate-600">Submitted for verification on {fmtDateTime(w.completed_at)}. Your manager will verify the work and rate its quality.</Card>
          )}

          <Card>
            <CardHeader title="Update timeline" description="Every status and progress change, newest first" />
            {!w.updates?.length ? <EmptyState icon={<MessageSquare />} title="No updates yet" description="Progress updates and status changes will appear here." /> : (
              <ol className="divide-y divide-slate-100">
                {w.updates.map((u: any) => (
                  <li key={u.id} className="px-5 py-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-800">{u.author ?? "—"}</span>
                      {u.old_status !== u.new_status && u.new_status && (
                        <span className="flex items-center gap-1 text-xs"><StatusBadge status={u.old_status} /> → <StatusBadge status={u.new_status} /></span>
                      )}
                      {u.progress != null && <span className="text-xs text-slate-500">{u.progress}%</span>}
                      <span className="ml-auto text-xs text-slate-400">{fmtDateTime(u.at)}</span>
                    </div>
                    {u.comment && <p className="mt-1 whitespace-pre-wrap text-slate-600">{u.comment}</p>}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <EvidenceCard w={w} canAdd={!closed} />
          <Card>
            <CardHeader title="Reviews" description="Verification decisions by the manager" />
            {!w.reviews?.length ? <EmptyState icon={<Star />} title="Not reviewed yet" /> : (
              <ul className="divide-y divide-slate-100">
                {w.reviews.map((r: any) => (
                  <li key={r.id} className="px-5 py-3 text-sm">
                    <div className="flex items-center gap-2">
                      <StatusBadge status={r.decision} />
                      {r.quality_rating && <span className="text-xs text-slate-600">Quality {r.quality_rating}/5</span>}
                      {r.on_time != null && <Badge tone={r.on_time ? "green" : "amber"}>{r.on_time ? "On time" : "Late"}</Badge>}
                    </div>
                    <div className="mt-1 text-xs text-slate-500">{r.reviewer ?? "—"} · {fmtDateTime(r.at)}</div>
                    {r.comment && <p className="mt-1 whitespace-pre-wrap text-slate-600">{r.comment}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function BackLink({ to }: { to: string }) {
  return (
    <Link to={to} className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800">
      <ArrowLeft className="h-4 w-4" /> Back to work
    </Link>
  );
}

function TextBlock({ label, text }: { label: string; text?: string | null }) {
  return (
    <div>
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <p className={cn("mt-0.5 whitespace-pre-wrap text-sm", text ? "text-slate-800" : "text-slate-400")}>{text || "—"}</p>
    </div>
  );
}

/** Completion, timeliness and quality are measured separately. */
function Measures({ w }: { w: any }) {
  const completedOn = w.completed_at ? new Date(w.completed_at) : null;
  let timeliness: { text: string; tone: string } = { text: "Not completed yet", tone: "text-slate-500" };
  if (completedOn && w.due_date) {
    const onTime = completedOn.toISOString().slice(0, 10) <= w.due_date;
    timeliness = onTime ? { text: "Completed on time", tone: "text-emerald-700" } : { text: "Completed after due date", tone: "text-amber-700" };
  } else if (completedOn) timeliness = { text: "Completed (no due date)", tone: "text-slate-700" };
  else if (w.overdue) timeliness = { text: "Overdue", tone: "text-red-700" };

  return (
    <div className="mb-4">
      <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
        <Card className="px-4 py-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500"><Gauge className="h-3.5 w-3.5" />Completion</div>
          <div className="mt-1 flex items-center gap-2"><ProgressBar value={w.progress ?? 0} tone={w.status === "blocked" ? "red" : "accent"} /><span className="text-sm font-semibold tabular-nums">{w.progress ?? 0}%</span></div>
          <div className="mt-1 text-xs text-slate-500">{w.status === "verified" ? `Verified ${fmtDate(w.verified_at)}` : titleCase(w.status)}</div>
        </Card>
        <Card className="px-4 py-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500"><Clock className="h-3.5 w-3.5" />Timeliness</div>
          <div className={cn("mt-1 text-sm font-semibold", timeliness.tone)}>{timeliness.text}</div>
          <div className="mt-1 text-xs text-slate-500">Due {fmtDate(w.due_date)}{completedOn ? ` · submitted ${fmtDate(w.completed_at)}` : ""}</div>
        </Card>
        <Card className="px-4 py-3">
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500"><Star className="h-3.5 w-3.5" />Quality</div>
          <div className="mt-1 text-sm font-semibold">{w.quality_rating ? `${w.quality_rating}/5` : <span className="text-slate-400">Not rated</span>}</div>
          <div className="mt-1 text-xs text-slate-500">{w.quality_rating ? QUALITY_DESCRIPTIONS[w.quality_rating].split(" — ")[0] : "Rated by the manager at verification"}</div>
        </Card>
      </div>
      <p className="mt-2 text-xs text-slate-500">Completion, timeliness and quality are measured separately. A task counts as done only once a manager verifies it; finishing late or with rework affects timeliness and quality, not each other.</p>
    </div>
  );
}

function ProgressForm({ w }: { w: any }) {
  const key = ["work-item", String(w.id)];
  const [status, setStatus] = useState<string>(EMPLOYEE_WORK_STATUSES.includes(w.status) ? w.status : "in_progress");
  const [progress, setProgress] = useState<number>(w.progress ?? 0);
  const [blocker, setBlocker] = useState<string>(w.blocker ?? "");
  const [comment, setComment] = useState("");
  const [err, setErr] = useState("");
  const [submitOpen, setSubmitOpen] = useState(false);
  const [submitComment, setSubmitComment] = useState("");

  const update = useAction((b: any) => post(`/work-items/${w.id}/progress`, b), {
    success: "Progress updated", invalidate: [key, ["work-items"], ["my-work"]], onSuccess: () => setComment(""),
  });
  const submit = useAction((b: any) => post(`/work-items/${w.id}/submit`, b), {
    success: "Submitted for verification", invalidate: [key, ["work-items"], ["my-work"]], onSuccess: () => setSubmitOpen(false),
  });

  const save = () => {
    if (status === "blocked" && !blocker.trim()) return setErr("Describe what is blocking you");
    setErr("");
    update.mutate({ status, progress, blocker: status === "blocked" ? blocker.trim() : undefined, comment: comment.trim() || undefined });
  };

  return (
    <Card>
      <CardHeader title="Update progress" description="You can set the status to not started, in progress, blocked or on hold. Use Submit for verification when the work is done."
        actions={<Button variant="accent" size="sm" onClick={() => setSubmitOpen(true)}><CheckCircle2 className="h-3.5 w-3.5" />Submit for verification</Button>} />
      <div className="grid grid-cols-1 gap-4 p-5 md:grid-cols-2">
        <Field label="Status">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            {EMPLOYEE_WORK_STATUSES.map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Field>
        <Field label={`Progress: ${progress}%`}>
          <input type="range" min={0} max={100} step={5} value={progress} onChange={(e) => setProgress(Number(e.target.value))}
            className="mt-2 w-full accent-accent-500" aria-label="Progress percent" />
        </Field>
        {status === "blocked" && (
          <Field label="Blocker *" error={err} className="md:col-span-2" hint="Your manager is notified when a task becomes blocked">
            <Textarea value={blocker} onChange={(e) => setBlocker(e.target.value)} placeholder="What is blocking progress and what do you need?" />
          </Field>
        )}
        <Field label="Comment" className="md:col-span-2"><Textarea value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Optional note about this update" /></Field>
        <div className="md:col-span-2 flex justify-end"><Button loading={update.isPending} onClick={save}>Save update</Button></div>
      </div>
      <Dialog open={submitOpen} onOpenChange={setSubmitOpen} title="Submit for verification"
        description="Progress is set to 100% and the task is locked until your manager verifies or returns it."
        footer={<>
          <Button variant="secondary" onClick={() => setSubmitOpen(false)}>Cancel</Button>
          <Button loading={submit.isPending} onClick={() => submit.mutate({ comment: submitComment.trim() || null })}>Submit</Button>
        </>}>
        <Field label="Note for the reviewer" hint="Summarise what was delivered. Add evidence links before submitting.">
          <Textarea value={submitComment} onChange={(e) => setSubmitComment(e.target.value)} />
        </Field>
      </Dialog>
    </Card>
  );
}

function EvidenceCard({ w, canAdd }: { w: any; canAdd: boolean }) {
  const key = ["work-item", String(w.id)];
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const add = useAction((b: any) => post(`/work-items/${w.id}/evidence`, b), {
    success: "Evidence added", invalidate: [key], onSuccess: () => { setUrl(""); setNote(""); },
  });
  const submit = () => {
    if (!isHttpUrl(url)) return setErr("Enter a full http(s) link");
    setErr("");
    add.mutate({ url: url.trim(), note: note.trim() || null });
  };
  return (
    <Card>
      <CardHeader title="Evidence links" description="Pull requests, documents, tickets…" />
      {!w.evidence?.length ? <div className="px-5 py-4 text-sm text-slate-400">No evidence linked yet.</div> : (
        <ul className="divide-y divide-slate-100">
          {w.evidence.map((e: any) => (
            <li key={e.id} className="px-5 py-2.5 text-sm">
              <EvidenceLink url={e.url} />
              {e.note && <p className="text-xs text-slate-600">{e.note}</p>}
              <div className="text-[11px] text-slate-400">{e.added_by_name} · {fmtDateTime(e.at)}</div>
            </li>
          ))}
        </ul>
      )}
      {canAdd && (
        <div className="space-y-2 border-t border-slate-100 p-4">
          <Field label="Link" error={err}><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" /></Field>
          <Field label="Note"><Input value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <div className="flex justify-end"><Button size="sm" variant="secondary" loading={add.isPending} onClick={submit}>Add evidence</Button></div>
        </div>
      )}
    </Card>
  );
}

function VerifyActions({ w }: { w: any }) {
  const key = ["work-item", String(w.id)];
  const [mode, setMode] = useState<"verify" | "reject" | null>(null);
  const [quality, setQuality] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [err, setErr] = useState("");
  const review = useAction((b: any) => post(`/work-items/${w.id}/review`, b), {
    success: (r: any) => (r.status === "verified" ? "Work verified" : "Work returned to the employee"),
    invalidate: [key, ["work-items"]], onSuccess: () => setMode(null),
  });
  const open = (m: "verify" | "reject") => { setMode(m); setErr(""); setComment(""); setQuality(null); };
  const confirm = () => {
    if (mode === "verify" && !quality) return setErr("Rate the quality from 1 to 5");
    if (mode === "reject" && !comment.trim()) return setErr("Explain what is missing");
    setErr("");
    review.mutate({ decision: mode === "verify" ? "verified" : "rejected", quality_rating: mode === "verify" ? quality : null, comment: comment.trim() || null });
  };
  return (
    <>
      <Button variant="secondary" onClick={() => open("reject")}>Reject</Button>
      <Button variant="accent" onClick={() => open("verify")}><CheckCircle2 className="h-4 w-4" />Verify</Button>
      <Dialog open={mode !== null} onOpenChange={(o) => !o && setMode(null)}
        title={mode === "verify" ? "Verify completed work" : "Reject and return to employee"}
        description={mode === "verify"
          ? "Verification is final. Quality is recorded separately from completion and timeliness; if a skill is linked, this becomes skill evidence."
          : "The task returns to In progress so the employee can address your comments."}
        footer={<>
          <Button variant="secondary" onClick={() => setMode(null)}>Cancel</Button>
          <Button variant={mode === "reject" ? "danger" : "primary"} loading={review.isPending} onClick={confirm}>
            {mode === "verify" ? "Confirm verification" : "Reject"}
          </Button>
        </>}>
        <div className="space-y-4">
          {mode === "verify" && (
            <Field label="Quality rating *" error={err && !quality ? err : undefined}>
              <div className="space-y-1.5">
                {[5, 4, 3, 2, 1].map((n) => (
                  <label key={n} className={cn("flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm",
                    quality === n ? "border-accent-500 bg-accent-50" : "border-slate-200 hover:bg-slate-50")}>
                    <input type="radio" name="quality" className="mt-0.5" checked={quality === n} onChange={() => setQuality(n)} />
                    <span><span className="font-semibold">{n} · {QUALITY_DESCRIPTIONS[n].split(" — ")[0]}</span><span className="block text-xs text-slate-600">{QUALITY_DESCRIPTIONS[n].split(" — ")[1]}</span></span>
                  </label>
                ))}
              </div>
            </Field>
          )}
          <Field label={mode === "reject" ? "What is missing? *" : "Comment"} error={mode === "reject" ? err : undefined}>
            <Textarea value={comment} onChange={(e) => setComment(e.target.value)} />
          </Field>
        </div>
      </Dialog>
    </>
  );
}

function ManagerActions({ w }: { w: any }) {
  const key = ["work-item", String(w.id)];
  const [editOpen, setEditOpen] = useState(false);
  const edit = useAction((b: any) => put(`/work-items/${w.id}`, b), {
    success: "Task updated", invalidate: [key, ["work-items"]], onSuccess: () => setEditOpen(false),
  });
  return (
    <>
      <Button variant="secondary" onClick={() => setEditOpen(true)}>Edit</Button>
      {w.status === "on_hold" ? (
        <Button variant="secondary" loading={edit.isPending} onClick={() => edit.mutate({ status: "in_progress" })}>Resume</Button>
      ) : w.status !== "awaiting_verification" && (
        <ConfirmButton size="md" title="Put task on hold" message="The task is paused. The employee can resume it, or you can resume it later."
          onConfirm={() => edit.mutateAsync({ status: "on_hold" })}>Put on hold</ConfirmButton>
      )}
      <ConfirmButton size="md" variant="danger" title="Cancel task" confirmLabel="Cancel task"
        message="Cancelled tasks are excluded from the employee's work score. This cannot be undone from the UI."
        onConfirm={() => edit.mutateAsync({ status: "cancelled" })}>Cancel task</ConfirmButton>
      {editOpen && <EditDialog w={w} onClose={() => setEditOpen(false)} onSave={(b) => edit.mutate(b)} saving={edit.isPending} />}
    </>
  );
}

function EditDialog({ w, onClose, onSave, saving }: { w: any; onClose: () => void; onSave: (b: any) => void; saving: boolean }) {
  const skills = useSkills();
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => get<any[]>("/projects") });
  const [f, setF] = useState({
    title: w.title ?? "", description: w.description ?? "", project_id: w.project_id ?? "", work_category: w.work_category ?? "",
    skill_id: w.skill_id ?? "", priority: w.priority, difficulty: String(w.difficulty ?? 2), due_date: w.due_date ?? "",
    expected_outcome: w.expected_outcome ?? "", acceptance_criteria: w.acceptance_criteria ?? "",
  });
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = () => {
    if (!f.title.trim()) return setErr("Title is required");
    onSave({
      title: f.title.trim(), description: f.description || null, project_id: f.project_id ? Number(f.project_id) : null,
      work_category: f.work_category.trim() || null, skill_id: f.skill_id ? Number(f.skill_id) : null, priority: f.priority,
      difficulty: Number(f.difficulty), due_date: f.due_date || null, expected_outcome: f.expected_outcome || null,
      acceptance_criteria: f.acceptance_criteria || null,
    });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Edit task" wide
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={saving} onClick={save}>Save changes</Button></>}>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Field label="Title *" error={err} className="md:col-span-2"><Input value={f.title} onChange={set("title")} maxLength={200} /></Field>
        <Field label="Description" className="md:col-span-2"><Textarea value={f.description} onChange={set("description")} /></Field>
        <Field label="Project">
          <Select value={f.project_id} onChange={set("project_id")}>
            <option value="">None</option>
            {projects.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </Field>
        <Field label="Work category"><Input value={f.work_category} onChange={set("work_category")} /></Field>
        <Field label="Related skill">
          <Select value={f.skill_id} onChange={set("skill_id")}>
            <option value="">None</option>
            {skills.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </Field>
        <Field label="Priority">
          <Select value={f.priority} onChange={set("priority")}>{PRIORITIES.map((p) => <option key={p} value={p}>{titleCase(p)}</option>)}</Select>
        </Field>
        <Field label="Difficulty">
          <Select value={f.difficulty} onChange={set("difficulty")}><option value="1">Easy</option><option value="2">Normal</option><option value="3">Hard</option></Select>
        </Field>
        <Field label="Due date"><Input type="date" value={f.due_date} onChange={set("due_date")} /></Field>
        <Field label="Expected outcome" className="md:col-span-2"><Textarea value={f.expected_outcome} onChange={set("expected_outcome")} /></Field>
        <Field label="Acceptance criteria" className="md:col-span-2"><Textarea value={f.acceptance_criteria} onChange={set("acceptance_criteria")} /></Field>
      </div>
    </Dialog>
  );
}

