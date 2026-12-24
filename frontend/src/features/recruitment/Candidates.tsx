/**
 * Candidates: every application with its stage, searched and filtered on the server. Opening one shows the moves it
 * has made (who, when, why) and the reviewers' comments. Moving a candidate is a person's decision, recorded with
 * their name; nothing here shortlists, hires or rejects by itself.
 */
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import {
  Badge, Button, Card, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, TBody, Td, Textarea, Th, THead, Table,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { Timeline } from "@/components/shared/Timeline";
import { InlineError } from "@/components/shared/organization";
import { fmtDate, fmtDateTime, pct } from "@/utils";
import { AccessBadge } from "./Credentials";
import { HirePanel } from "./HireDialog";
import { AccessTimes, IssuedDialog, Reissue } from "./Invitations";
import { Interviews, Scorecard } from "./Scorecard";
import { MatchDetail } from "./JobResumes";
import { RECRUITMENT_KEYS as INV, STAGES, canReissue, canRevoke, STAGE_LABELS, stageTone, type Application, type ApplicationDetail, type Credential, type Job } from "./model";


export default function Candidates() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job_id") ?? "";
  const [stage, setStage] = useState(() => new URLSearchParams(window.location.search).get("stage") ?? "");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  // ?application=<id> opens one application directly (links from the pipeline).
  const [open, setOpen] = useState<number | null>(Number(params.get("application")) || null);
  const closeDetail = () => { setOpen(null); if (params.has("application")) setParams(jobId ? { job_id: jobId } : {}, { replace: true }); };
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const list = useQuery({
    queryKey: ["recruitment", "applications", jobId, stage, q, page, pageSize], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: Application[]; total: number }>(`/recruitment/applications${qs({
      page, page_size: pageSize, job_id: jobId || undefined, stage: stage || undefined, q: q.trim() || undefined })}`),
  });
  const move = useAction(({ id, to }: { id: number; to: string }) => post(`/recruitment/applications/${id}/stage`, { stage: to }), {
    success: "Candidate moved", invalidate: INV });
  const reset = () => setPage(1);
  const [issued, setIssued] = useState<Credential | null>(null);
  const reissue = useAction((id: number) => post<Credential>(`/recruitment/applications/${id}/credentials`), {
    invalidate: INV, onSuccess: (r: Credential) => setIssued(r) });
  return (
    <div>
      <PageHeader title="Candidates" description="External applicants and where each application stands. Candidates are not employees and never appear in employee lists or counts." />
      <Card>
        <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-4">
          <Input className="md:col-span-2" value={q} onChange={(e) => { setQ(e.target.value); reset(); }} placeholder="Search a name or e-mail" aria-label="Search candidates" />
          <Select value={jobId} onChange={(e) => { setParams(e.target.value ? { job_id: e.target.value } : {}, { replace: true }); reset(); }} aria-label="Job opening">
            <option value="">Any job opening</option>{jobs.data?.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
          </Select>
          <Select value={stage} onChange={(e) => { setStage(e.target.value); reset(); }} aria-label="Stage">
            <option value="">Any stage</option>{STAGES.map((s) => <option key={s} value={s}>{STAGE_LABELS[s]}</option>)}
          </Select>
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} onRetry={() => list.refetch()} /></div> : !list.data?.items.length ? (
          <EmptyState icon={<Users />} title="No candidates" description={q || stage || jobId ? "Change the search or the filters." : "Open a job and add the people who applied."} />
        ) : (
          <Table>
            <THead><Th>Candidate</Th><Th>Job</Th><Th>Stage</Th><Th>Sign-in</Th><Th>Applied</Th><Th className="text-right">Next step</Th></THead>
            <TBody>
              {list.data.items.map((a) => (
                <tr key={a.id}>
                  <Td><button type="button" className="text-left" onClick={() => setOpen(a.id)}>
                    <div className="font-medium text-slate-900 hover:text-accent-700">{a.candidate}</div><div className="text-xs text-slate-500">{a.email}{a.phone ? ` · ${a.phone}` : ""}</div></button></Td>
                  <Td>{a.job}</Td>
                  <Td><Badge tone={stageTone(a.stage)}>{STAGE_LABELS[a.stage] ?? a.stage}</Badge></Td>
                  <Td><AccessBadge status={a.access_status} /><AccessTimes a={a} /></Td>
                  <Td className="whitespace-nowrap text-xs">{fmtDate(a.applied_at)}</Td>
                  <Td className="text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      {manage && a.next_stages.length > 0 && (
                        <Select className="w-36" value="" aria-label={`Move ${a.candidate}`} disabled={move.isPending}
                          onChange={(e) => e.target.value && move.mutate({ id: a.id, to: e.target.value })}>
                          <option value="">Move to…</option>{a.next_stages.map((s) => <option key={s} value={s}>{STAGE_LABELS[s] ?? s}</option>)}
                        </Select>
                      )}
                    </div>
                  </Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        {(list.data?.total ?? 0) > 0 && <DataPagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage}
          onPageSize={(n) => { setPageSize(n); setPage(1); }} noun="candidates" />}
      </Card>
      <InlineError error={move.error} />
      <InlineError error={reissue.error} />
      <ApplicationDialog id={open} onClose={closeDetail} hires={can("employees.manage")} onReissue={manage ? (id) => reissue.mutateAsync(id).then(() => undefined, () => undefined) : undefined} />
      <IssuedDialog issued={issued} onClose={() => setIssued(null)} />
    </div>
  );
}

function ApplicationDialog({ id, onClose, hires, onReissue }: { id: number | null; onClose: () => void; hires: boolean; onReissue?: (id: number) => Promise<void> }) {
  const q = useQuery({ queryKey: ["recruitment", "application", id], queryFn: () => get<ApplicationDetail>(`/recruitment/applications/${id}`), enabled: id != null });
  const [comment, setComment] = useState("");
  const [rec, setRec] = useState("");
  const review = useAction((b: any) => post(`/recruitment/applications/${id}/reviews`, b), {
    success: "Review saved", invalidate: INV, onSuccess: () => { setComment(""); setRec(""); } });
  const revoke = useAction(() => post(`/recruitment/applications/${id}/credentials/revoke`), { invalidate: INV, success: "The sign-in no longer works" });
  const d = q.data;
  return (
    <Dialog open={id != null} onOpenChange={(o) => !o && onClose()} title={d ? d.candidate : "Candidate"} description={d ? `${d.email} · ${d.job}` : undefined} wide
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : d && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={stageTone(d.stage)}>{STAGE_LABELS[d.stage] ?? d.stage}</Badge>
            {d.experience && <span className="meta-chip">{d.experience}</span>}
            {d.phone && <span className="meta-chip">{d.phone}</span>}
            {d.access_status && <span className="flex items-center gap-1.5 text-xs text-slate-500">Sign-in <AccessBadge status={d.access_status} /></span>}
            {onReissue && canReissue(d) && <Reissue a={d} onConfirm={() => onReissue(d.id)} />}
            {onReissue && canRevoke(d) && <ConfirmButton size="sm" variant="ghost" title={`Revoke the sign-in of ${d.candidate}?`} confirmLabel="Revoke" message="It stops working at once, and so does the page they have open. Saved answers stay." onConfirm={() => revoke.mutateAsync(undefined).catch(() => undefined)}>Revoke</ConfirmButton>}
          </div>
          <InlineError error={revoke.error} />
          <HirePanel d={d} allowed={hires} />
          {d.result && (
            <div>
              <div className="label">Assessment result</div>
              <div className="rounded-xl border border-slate-200 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="figure text-2xl text-slate-900">{pct(d.result.percentage)}</span>
                  <span className="text-xs text-slate-500">{d.result.score} of {d.result.max_score} marks · {d.result.correct} correct, {d.result.wrong} wrong, {d.result.unanswered} unanswered</span>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {d.result.skills.map((s) => <span key={s.skill} className="meta-chip">{s.skill} <b>{s.percent == null ? "—" : pct(s.percent)}</b></span>)}
                </div>
              </div>
            </div>
          )}
          {d.resume?.match && (
            <div>
              <div className="label">Resume match with this job{d.resume.match.percent != null ? `: ${d.resume.match.percent}%` : ""}</div>
              <div className="rounded-xl border border-slate-200 p-3"><MatchDetail match={d.resume.match} /></div>
            </div>
          )}
          <Scorecard d={d} />
          <Interviews d={d} />
          <div>
            <div className="label">Pipeline history</div>
            <div className="rounded-xl border border-slate-200">
              <Timeline label="Pipeline history" items={[...d.history].reverse().map((h, i) => ({
                id: i, title: `${h.from_stage ? `${STAGE_LABELS[h.from_stage] ?? h.from_stage} → ` : ""}${STAGE_LABELS[h.to_stage] ?? h.to_stage}`,
                detail: <>{h.actor ?? "System"}{h.note ? ` · ${h.note}` : ""}</>, time: fmtDateTime(h.at),
                tone: h.to_stage === "rejected" ? "red" as const : h.to_stage === "hired" || h.to_stage === "shortlisted" ? "teal" as const : "indigo" as const }))} />
            </div>
          </div>
          <div>
            <div className="label">Reviews</div>
            {d.reviews.length ? (
              <ul className="space-y-2">
                {d.reviews.map((r) => (
                  <li key={r.id} className="rounded-xl border border-slate-200 p-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><b className="text-slate-800">{r.reviewer ?? "Reviewer"}</b>
                      {r.recommendation && <Badge tone={r.recommendation === "hire" ? "green" : r.recommendation === "reject" ? "red" : "amber"}>{r.recommendation}</Badge>}
                      <span>{fmtDateTime(r.at)}</span></div>
                    {r.comment && <p className="mt-1 whitespace-pre-line text-slate-700">{r.comment}</p>}
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-500">No reviews yet.</p>}
            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-4">
              <Field label="Your comment" className="sm:col-span-3"><Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
              <Field label="Recommendation"><Select value={rec} onChange={(e) => setRec(e.target.value)}>
                <option value="">None</option><option value="hire">Hire</option><option value="hold">Hold</option><option value="reject">Reject</option></Select></Field>
            </div>
            <div className="mt-2 flex justify-end"><Button size="sm" disabled={!comment.trim() && !rec} loading={review.isPending}
              onClick={() => review.mutate({ comment: comment.trim() || null, recommendation: rec || null })}>Save review</Button></div>
            <InlineError error={review.error} />
          </div>
        </div>
      )}
    </Dialog>
  );
}
