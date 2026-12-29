/**
 * Candidates: every application with its stage, searched and filtered on the server. The row on top counts the people
 * at each step and filters the table. Opening one shows, in a panel beside the list, the moves it
 * has made (who, when, why) and the reviewers' comments. Moving a candidate is a person's decision, recorded with
 * their name; nothing here shortlists, hires or rejects by itself.
 */
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Badge, Button, Card, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { useDebouncedValue } from "@/hooks/useDebounce";
import { Timeline } from "@/components/shared/Timeline";
import { InlineError } from "@/components/shared/organization";
import { fmtDate, fmtDateTime, pct } from "@/utils";
import { AccessBadge } from "./Credentials";
import { HirePanel } from "./HireDialog";
import { AccessTimes, IssuedDialog, Reissue } from "./Invitations";
import { Remarks } from "./Remarks";
import { Interviews, Scorecard } from "./Scorecard";
import { MatchDetail } from "./JobResumes";
import { Journey, StageSteps } from "./StageSteps";
import { RECRUITMENT_KEYS as INV, STAGE_CHOICES, canReissue, canRevoke, STAGE_LABELS, initials, inOrder, pipelineCounts, stageTone, type Application, type ApplicationDetail, type Credential, type Job } from "./model";


export default function Candidates() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job_id") ?? "";
  const [stage, setStage] = useState(() => new URLSearchParams(window.location.search).get("stage") ?? "");
  const [typed, setTyped] = useState("");
  const q = useDebouncedValue(typed.trim(), 250);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  // ?application=<id> opens one application directly (links from the pipeline).
  const [open, setOpen] = useState<number | null>(Number(params.get("application")) || null);
  const closeDetail = () => { setOpen(null); if (params.has("application")) setParams(jobId ? { job_id: jobId } : {}, { replace: true }); };
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", "all"], queryFn: () => get<Job[]>("/recruitment/jobs?status=all") });
  const list = useQuery({
    queryKey: ["recruitment", "applications", jobId, stage, q, page, pageSize], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: Application[]; total: number }>(`/recruitment/applications${qs({
      page, page_size: pageSize, job_id: jobId || undefined, stage: stage || undefined, q: q || undefined })}`),
  });
  const counts = pipelineCounts((jobs.data ?? []).filter((j) => !jobId || String(j.id) === jobId));
  const items = list.data?.items ?? [];
  const filtered = !!(typed.trim() || stage || jobId);
  const clear = () => { setTyped(""); setStage(""); setParams({}, { replace: true }); reset(); };
  const move = useAction(({ id, to }: { id: number; to: string }) => post(`/recruitment/applications/${id}/stage`, { stage: to }), {
    success: "Candidate moved", invalidate: INV });
  const reset = () => setPage(1);
  const [issued, setIssued] = useState<Credential | null>(null);
  const reissue = useAction((id: number) => post<Credential>(`/recruitment/applications/${id}/credentials`), {
    invalidate: INV, onSuccess: (r: Credential) => setIssued(r) });
  return (
    <div>
      <PageHeader title="Candidates" description="External applicants and where each application stands. Candidates are not employees and never appear in employee lists or counts." />
      <Card className="overflow-hidden">
        {jobs.error ? <div className="p-4"><ErrorBox error={jobs.error} onRetry={() => jobs.refetch()} /></div> : <StageSteps counts={counts} stage={stage} onChange={(s) => { setStage(s); reset(); }} />}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 p-3">
          <Input className="w-full lg:w-80" value={typed} onChange={(e) => { setTyped(e.target.value); reset(); }} placeholder="Search a name or e-mail" aria-label="Search candidates" />
          <Select className="w-full sm:w-52" value={jobId} onChange={(e) => { setParams(e.target.value ? { job_id: e.target.value } : {}, { replace: true }); reset(); }} aria-label="Job opening">
            <option value="">Any job opening</option>{jobs.data?.map((j) => <option key={j.id} value={j.id}>{j.title}{j.status === "archived" ? " (archived)" : ""}</option>)}
          </Select>
          <Select className="w-full sm:w-44" value={stage} onChange={(e) => { setStage(e.target.value); reset(); }} aria-label="Stage">
            <option value="">Any stage</option>{STAGE_CHOICES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </Select>
          {filtered && <Button variant="ghost" onClick={clear}>Clear filters</Button>}
        </div>
        <div className="people" data-waiting={list.isPlaceholderData || undefined}>
        {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} onRetry={() => list.refetch()} /></div> : !items.length ? (
          <EmptyState icon={<Users />} title={filtered ? "Nobody matches" : "No candidates yet"} description={filtered ? "Change the search or the filters." : "Open a job and add the people who applied."}
            action={filtered ? <Button variant="secondary" onClick={clear}>Clear filters</Button> : <Button asChild><Link to="/admin/recruitment/jobs">Open jobs</Link></Button>} />
        ) : (
          <Table>
            <THead><Th>Candidate</Th><Th className="hidden md:table-cell">Job</Th><Th className="hidden sm:table-cell">Stage</Th><Th className="hidden xl:table-cell">Sign-in</Th><Th className="hidden lg:table-cell">Applied</Th>{manage && <Th className="text-right">Next step</Th>}</THead>
            <TBody>
              {items.map((a) => (
                <tr key={a.id}>
                  <Td><button type="button" className="group flex w-full items-center gap-3 text-left" onClick={() => setOpen(a.id)}>
                    <span aria-hidden className="person-face">{initials(a.candidate)}</span>
                    <span className="min-w-0">
                      <span className="block font-medium text-slate-900 group-hover:text-accent-700">{a.candidate}</span>
                      <span className="block break-all text-xs text-slate-500">{a.email}</span>
                      <span className="mt-0.5 block text-xs text-slate-500 md:hidden">{a.job}<span className="sm:hidden">, {STAGE_LABELS[a.stage] ?? a.stage}</span></span>
                    </span></button></Td>
                  <Td className="hidden md:table-cell">{a.job}</Td>
                  <Td className="hidden sm:table-cell"><Badge tone={stageTone(a.stage)}>{STAGE_LABELS[a.stage] ?? a.stage}</Badge></Td>
                  <Td className="hidden xl:table-cell"><AccessBadge status={a.access_status} /><AccessTimes a={a} /></Td>
                  <Td className="hidden whitespace-nowrap text-xs lg:table-cell">{fmtDate(a.applied_at)}</Td>
                  {manage && <Td className="text-right">{a.next_stages.length > 0 && (
                    <Select className="ml-auto w-32 sm:w-36" value="" aria-label={`Move ${a.candidate}`} disabled={move.isPending}
                      onChange={(e) => e.target.value && move.mutate({ id: a.id, to: e.target.value })}>
                      <option value="">Move to…</option>{inOrder(a.next_stages).map((s) => <option key={s} value={s}>{STAGE_LABELS[s] ?? s}</option>)}
                    </Select>)}</Td>}
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        {(list.data?.total ?? 0) > 0 && <DataPagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage}
          onPageSize={(n) => { setPageSize(n); setPage(1); }} noun="candidates" />}
        </div>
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
  const revoke = useAction(() => post(`/recruitment/applications/${id}/credentials/revoke`), { invalidate: INV, success: "The sign-in no longer works" });
  const d = q.data;
  return (
    <Dialog open={id != null} onOpenChange={(o) => !o && onClose()} title={d ? d.candidate : "Candidate"} description={d ? `${d.email} · ${d.job}` : undefined} side
      footer={<Button variant="secondary" onClick={onClose}>Close</Button>}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : d && (
        <div className="space-y-6">
          <Journey d={d} />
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
          {["submitted", "evaluated"].includes(d.assessment_status ?? "") && (
            <div>
              <div className="label">Remarks after the exam</div>
              <Remarks d={d} about="exam" name="Remarks after the exam" />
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
            <div className="label">Other remarks</div>
            <p className="mb-2 text-xs text-slate-500">About the application as a whole. Remarks after the exam and after each interview are written beside them, above.</p>
            <Remarks d={d} name="Other remarks" />
          </div>
        </div>
      )}
    </Dialog>
  );
}
