import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Badge, Button, Card, CardHeader, Checkbox, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, ProgressBar,
  StatusBadge, Textarea,
} from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { fmtDate, fmtDateTime, titleCase } from "@/utils";
import { EvidenceLink, isHttpUrl, num } from "@/components/shared/performance";
import { Building2, CalendarDays, Target } from "lucide-react";

export default function MyGoals() {
  const { me } = useAuth();
  const goals = useQuery({ queryKey: ["my-goals"], queryFn: () => get<any[]>("/goals?mine=true") });
  const [updating, setUpdating] = useState<any | null>(null);
  const [history, setHistory] = useState<any | null>(null);
  const all = goals.data ?? [];
  const mine = all.filter((g) => g.user_id === me?.user.id);
  const dept = all.filter((g) => !g.user_id);

  return (
    <div>
      <PageHeader title="My goals" description="Report progress on your goals with evidence. Your manager verifies the final achievement, which is what counts in your monthly review." />
      {goals.isLoading ? <Loading /> : goals.error ? <ErrorBox error={goals.error} /> : (
        <div className="space-y-6">
          <section>
            <h2 className="mb-2.5 text-sm font-semibold text-slate-900">My goals {!!mine.length && <span className="figure ml-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">{mine.length}</span>}</h2>
            {!mine.length ? <Card><EmptyState icon={<Target />} title="No personal goals" description="Goals your manager sets for you will appear here." /></Card> : (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {mine.map((g) => <GoalCard key={g.id} g={g} onUpdate={() => setUpdating(g)} onHistory={() => setHistory(g)} />)}
              </div>
            )}
          </section>
          <section>
            <h2 className="mb-2.5 text-sm font-semibold text-slate-900">Department goals <span className="font-normal text-slate-500">(read-only)</span></h2>
            {!dept.length ? <Card><EmptyState icon={<Building2 />} title="No department goals" /></Card> : (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {dept.map((g) => <GoalCard key={g.id} g={g} onHistory={() => setHistory(g)} />)}
              </div>
            )}
          </section>
        </div>
      )}
      {updating && <ProgressDialog g={updating} onClose={() => setUpdating(null)} />}
      {history && <HistoryDialog g={history} onClose={() => setHistory(null)} />}
    </div>
  );
}

function GoalCard({ g, onUpdate, onHistory }: { g: any; onUpdate?: () => void; onHistory: () => void }) {
  const open = !["verified", "cancelled", "missed"].includes(g.status);
  return (
    <Card hover className="transition duration-300 hover:-translate-y-0.5">
      <CardHeader title={<span className="inline-flex items-center gap-2"><Target aria-hidden className="h-4 w-4 text-accent-600" />{g.title}</span>}
        description={<span className="flex flex-wrap items-center gap-1.5"><StatusBadge status={g.status} /><Badge>{titleCase(g.goal_type)}</Badge>{g.skill && <span>Skill: {g.skill}</span>}{!g.user_id && g.department && <span>{g.department}</span>}</span>}
        actions={<>
          <Button size="sm" variant="ghost" onClick={onHistory}>History</Button>
          {onUpdate && open && <Button size="sm" variant="secondary" onClick={onUpdate}>Update progress</Button>}
        </>} />
      <div className="space-y-3 p-5">
        <div>
          <div className="mb-1.5 flex items-end justify-between gap-2">
            <span className="text-xs text-slate-500"><span className="figure text-sm font-semibold text-slate-900">{num(g.current_value)}</span> / {num(g.target_value)} {g.unit ?? ""}</span>
            <span className="figure text-lg font-semibold leading-none text-slate-900">{num(g.progress_pct)}%</span>
          </div>
          <ProgressBar value={g.progress_pct} />
        </div>
        {g.measurement && <p className="text-xs text-slate-600"><span className="font-medium">Measured by: </span>{g.measurement}</p>}
        <div className="flex flex-wrap gap-x-4 text-xs text-slate-500">
          <span className="inline-flex items-center gap-1"><CalendarDays aria-hidden className="h-3.5 w-3.5" />{fmtDate(g.start_date)} – {fmtDate(g.due_date)}</span>
          {g.verified_achievement != null && <span className="font-medium text-emerald-700">Verified achievement {num(g.verified_achievement)}%</span>}
        </div>
        {g.status === "submitted" && <p className="text-xs text-amber-700">Submitted — waiting for your manager to verify.</p>}
      </div>
    </Card>
  );
}

function ProgressDialog({ g, onClose }: { g: any; onClose: () => void }) {
  const [value, setValue] = useState(String(g.current_value ?? ""));
  const [comment, setComment] = useState("");
  const [url, setUrl] = useState("");
  const [submit, setSubmit] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = useAction((b: any) => post(`/goals/${g.id}/updates`, b), {
    success: submit ? "Progress submitted for verification" : "Progress updated", invalidate: [["my-goals"], ["dashboard-me"]], onSuccess: onClose,
  });
  const go = () => {
    const e: Record<string, string> = {};
    const n = Number(value);
    if (value === "" || isNaN(n) || n < 0) e.value = "Enter a value of 0 or more";
    if (url.trim() && !isHttpUrl(url)) e.url = "Use a full http(s) link";
    if (!comment.trim() && Number(value) === g.current_value && !url.trim()) e.comment = "Add a comment or evidence with this update";
    setErrors(e);
    if (!Object.keys(e).length) save.mutate({ value: n, comment: comment.trim() || null, evidence_url: url.trim() || null, submit });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Update progress: ${g.title}`}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={go}>{submit ? "Submit for verification" : "Save update"}</Button></>}>
      <div className="space-y-4">
        <Field label={`Current value${g.unit ? ` (${g.unit})` : ""} — target ${num(g.target_value)}`} error={errors.value}>
          <Input type="number" min={0} step="any" value={value} onChange={(e) => setValue(e.target.value)} />
        </Field>
        <Field label="Comment" error={errors.comment}><Textarea value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        <Field label="Evidence link" error={errors.url}><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" /></Field>
        <Checkbox label="Submit for verification (I have finished working on this goal)" checked={submit} onChange={setSubmit} />
      </div>
    </Dialog>
  );
}

function HistoryDialog({ g, onClose }: { g: any; onClose: () => void }) {
  const q = useQuery({ queryKey: ["goal", g.id], queryFn: () => get<any>(`/goals/${g.id}`) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Progress history: ${g.title}`}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !q.data.updates?.length ? <p className="text-sm text-slate-400">No updates yet.</p> : (
        <ol className="divide-y divide-slate-100">
          {q.data.updates.map((u: any) => (
            <li key={u.id} className="py-2 text-sm">
              <div className="flex items-center gap-2">
                <span className="font-medium">{u.author ?? "—"}</span>
                {u.value != null && <Badge tone="blue">{num(u.value)} {g.unit ?? ""}</Badge>}
                <span className="ml-auto text-xs text-slate-400">{fmtDateTime(u.at)}</span>
              </div>
              {u.comment && <p className="mt-0.5 whitespace-pre-wrap text-slate-600">{u.comment}</p>}
              {u.evidence_url && <div className="text-xs"><EvidenceLink url={u.evidence_url} /></div>}
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  );
}
