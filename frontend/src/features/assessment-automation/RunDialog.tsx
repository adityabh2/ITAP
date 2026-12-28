/** What TALVO recommends for one examination: who, which skills, what is in the way. Nothing is sent before approval. */
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, RefreshCw, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, ConfirmButton, Dialog, ErrorBox, KeyValue, Loading } from "@/components/ui";
import { CampaignProgress } from "@/components/shared/CampaignProgress";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { get, post } from "@/services/api-client";
import { fmtDateTime } from "@/utils";
import { RUN, type RunDetail } from "./model";

export function RunDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["assessment-automation", "run", id], queryFn: () => get<RunDetail>(`/assessment-automation/runs/${id}`), refetchInterval: (s) => (s.state.data?.status === "approved" ? 3000 : false) });
  const act = useAction(({ path, body }: { path: string; body?: unknown }) => post<any>(`/assessment-automation/runs/${id}/${path}`, body), {
    invalidate: [["assessment-automation"], ["assessments"]],
    success: (r) => (r?.created !== undefined ? r.notice ?? `${r.created} draft questions written. Approve them in the Question Bank, then check again.` : undefined),
  });
  const r = q.data;
  const open = !!r && ["needs_approval", "short"].includes(r.status);
  const base = { disabled: act.isPending };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} wide title={r?.rule ?? "Prepared examination"} description={r && <Badge tone={RUN[r.status].tone}>{RUN[r.status].label}</Badge>}
      footer={open && r ? <>
        <ConfirmButton size="md" variant="ghost" title="Skip this examination?" confirmLabel="Skip" message="It is not published. The rule keeps working for the next one." onConfirm={() => act.mutateAsync({ path: "dismiss" }).then(onClose)}>Skip this one</ConfirmButton>
        <Button variant="secondary" {...base} onClick={() => act.mutate({ path: "check" })}><RefreshCw className="h-4 w-4" /> Check again</Button>
        <ConfirmButton size="md" variant="primary" disabled={r.status !== "needs_approval" || act.isPending} title={`Publish for ${r.included} ${r.included === 1 ? "person" : "people"}?`} confirmLabel="Approve and publish"
          message={`They are told now, and can start on ${fmtDateTime(r.opens_at)}.`} onConfirm={() => act.mutateAsync({ path: "approve" })}>Approve and publish</ConfirmButton>
      </> : <><Button variant={r?.status === "failed" ? "secondary" : "primary"} onClick={onClose}>Close</Button>{r?.status === "failed" && <Button loading={act.isPending} onClick={() => act.mutate({ path: "approve" })}><RefreshCw className="h-4 w-4" /> Try again</Button>}</>}>
      {q.isLoading ? <Loading /> : q.error || !r ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          {r.message && <div role="alert" className="flex flex-wrap items-start gap-2.5 rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800"><AlertTriangle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" /><span className="min-w-0 flex-1">{r.message}</span>
            {r.status === "short" && can("questions.manage") && <Button size="sm" variant="secondary" {...base} onClick={() => act.mutate({ path: "draft-questions" })}><Sparkles className="h-3.5 w-3.5" /> Draft the missing questions</Button>}</div>}
          <KeyValue items={[["Opens", fmtDateTime(r.opens_at)], ["Closes", fmtDateTime(r.closes_at)], ["Paper", `${r.questions ?? "—"} questions in ${r.duration_minutes ?? "—"} minutes`], ["Mode", r.mode === "proctored" ? "Proctored" : "Normal"]]} />
          {r.campaign_id && <CampaignProgress id={r.campaign_id} />}
          {r.assessment_id && <Button asChild size="sm" variant="secondary"><Link to={`/admin/assessments/${r.assessment_id}`}>Open the examination</Link></Button>}
          <div>
            <h3 className="mb-1.5 text-sm font-semibold text-slate-900">{r.personal ? "Skills across these people" : "Skills"}</h3>
            <div className="flex flex-wrap gap-1.5">{r.skills.length ? r.skills.map((s) => <Badge key={s} tone="slate">{s}</Badge>) : <span className="text-sm text-slate-500">None yet</span>}</div>
          </div>
          <div>
            <h3 className="mb-1.5 text-sm font-semibold text-slate-900">{r.included} of {r.people} included</h3>
            <ul className="max-h-72 divide-y divide-slate-100 overflow-y-auto rounded-control border border-slate-200">
              {r.list.map((p) => (
                <li key={p.user_id}><label className="flex items-start gap-3 px-3 py-2">
                  <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-accent-500" checked={p.included} disabled={!open || act.isPending} aria-label={`Include ${p.name}`}
                    onChange={(e) => act.mutate({ path: "people", body: { user_ids: [p.user_id], included: e.target.checked } })} />
                  <span className="min-w-0"><span className="block text-sm font-medium text-slate-900">{p.name}</span><span className="block text-xs text-slate-500">{[p.designation, p.department].filter(Boolean).join(", ")}</span>
                    <span className={p.ready ? "block text-xs text-slate-600" : "block text-xs text-amber-700"}>{p.ready ? p.topics.join(", ") : "No skills to be asked about yet. Complete the profile or leave them out."}</span></span>
                </label></li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </Dialog>
  );
}
