/** Who was given sign-in details and whether each message left: failed ones are sent again, lost ones replaced. */
import { useState } from "react";
import { AccessPolicyDialog } from "./AccessPolicyDialog";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BellRing, KeyRound, Mail, RefreshCw } from "lucide-react";
import { Badge, Button, Card, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, TBody, Td, Th, THead, Table } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { fmtDateTime } from "@/utils";
import { AccessBadge, CredentialList } from "./Credentials";
import { PROGRESS_LABELS, RECRUITMENT_KEYS as INV, canReissue, canRevoke, type Application, type Credential, type RecruitmentExam } from "./model";

const FILTERS = [["any", "Everyone invited"], ["sent", "Sent"], ["queued", "Waiting to be sent"], ["failed", "Failed"], ["not_set_up", "Not e-mailed"], ["used", "Signed in"], ["expired", "Expired"], ["revoked", "Revoked"]] as const;

export default function Invitations() {
  const { can } = useAuth();
  const manage = can("recruitment.manage");
  const [exam, setExam] = useState("");
  const [access, setAccess] = useState("any");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [issued, setIssued] = useState<Credential | null>(null);
  const exams = useQuery({ queryKey: ["recruitment", "assessments"], queryFn: () => get<RecruitmentExam[]>("/recruitment/assessments") });
  const list = useQuery({ queryKey: ["recruitment", "invitations", exam, access, q, page, pageSize], placeholderData: keepPreviousData, refetchInterval: 30_000,
    queryFn: () => get<{ items: Application[]; total: number }>(`/recruitment/applications${qs({ page, page_size: pageSize, access, instance_id: exam || undefined, q: q.trim() || undefined })}`) });
  const chosen = exams.data?.find((x) => String(x.instance_id) === exam);
  const retry = useAction((id: number) => post<{ retried: number }>(`/instances/${id}/retry-emails`), { invalidate: INV,
    success: (r: { retried: number }) => (r.retried ? `Sending ${r.retried} again` : "No failed e-mails to send again") });
  const remind = useAction((id: number) => post<{ reminded: number; already: number }>(`/recruitment/assessments/${id}/remind`), { invalidate: INV,
    success: (r: { reminded: number; already: number }) => r.reminded ? `Reminding ${r.reminded} ${r.reminded === 1 ? "candidate" : "candidates"}` : r.already ? "They were already reminded within the hour" : "Everyone has started or finished" });
  const reissue = useAction((id: number) => post<Credential>(`/recruitment/applications/${id}/credentials`), { invalidate: INV, onSuccess: (r: Credential) => setIssued(r) });
  const revoke = useAction((id: number) => post(`/recruitment/applications/${id}/credentials/revoke`), { invalidate: INV, success: "The sign-in no longer works" });
  const [picked, setPicked] = useState<number[]>([]);
  const revokeMany = useAction((ids: number[]) => post<{ revoked: number; skipped: number }>("/recruitment/credentials/revoke", { application_ids: ids }), { invalidate: INV, onSuccess: () => setPicked([]),
    success: (r: { revoked: number; skipped: number }) => `${r.revoked} ${r.revoked === 1 ? "sign-in no longer works" : "sign-ins no longer work"}${r.skipped ? `. ${r.skipped} had none to revoke` : ""}` });
  const onPage = manage ? (list.data?.items ?? []).filter(canRevoke).map((a) => a.id) : [];
  const allOnPage = onPage.length > 0 && onPage.every((x) => picked.includes(x));
  const [policy, setPolicy] = useState(false);
  const first = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };
  return (
    <div>
      <PageHeader title="Invitations" description="Each candidate's own sign-in details. Sent means the mail server accepted the message; it does not prove that it was read."
        actions={manage && <Button variant="secondary" onClick={() => setPolicy(true)}><KeyRound className="h-4 w-4" /> How candidates sign in</Button>} />
      <Card>
        <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-3">
          <Input value={q} onChange={(e) => first(setQ)(e.target.value)} placeholder="Search a name or e-mail" aria-label="Search invitations" />
          <Select value={exam} onChange={(e) => first(setExam)(e.target.value)} aria-label="Assessment"><option value="">Every assessment</option>
            {exams.data?.map((x) => <option key={x.instance_id} value={x.instance_id}>{x.name} · {x.job}</option>)}</Select>
          <Select value={access} onChange={(e) => first(setAccess)(e.target.value)} aria-label="Delivery">{FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
        </div>
        {manage && chosen && chosen.state !== "closed" && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-3 py-2">
            <span className="flex-1 text-xs text-slate-500">{chosen.name}: closes {fmtDateTime(chosen.closes_at)}</span>
            {!!chosen.access.failed && <Button size="sm" variant="secondary" loading={retry.isPending} onClick={() => retry.mutate(chosen.instance_id)}><RefreshCw className="h-3.5 w-3.5" /> Retry failed e-mails</Button>}
            {!!chosen.progress.pending && <ConfirmButton title="Remind candidates" confirmLabel="Send reminders"
              message={`E-mail the ${chosen.progress.pending} ${chosen.progress.pending === 1 ? "candidate" : "candidates"} of “${chosen.name}” who have not started. The reminder never repeats the one-time password.`}
              onConfirm={() => remind.mutateAsync(chosen.instance_id).catch(() => undefined)}><BellRing className="h-3.5 w-3.5" /> Remind who has not started</ConfirmButton>}
          </div>
        )}
        {picked.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-3 py-2">
            <span className="flex-1 text-xs text-slate-600" role="status">{picked.length} selected</span>
            <Button size="sm" variant="ghost" onClick={() => setPicked([])}>Clear</Button>
            <ConfirmButton size="md" variant="danger" title={`Revoke the assessment for ${picked.length} ${picked.length === 1 ? "candidate" : "candidates"}?`} confirmLabel="Revoke"
              message="Their sign-ins stop working at once, and so do the pages they have open. Saved answers stay. You can give new sign-ins later."
              onConfirm={() => revokeMany.mutateAsync(picked).catch(() => undefined)}>Revoke {picked.length} selected</ConfirmButton>
          </div>
        )}
        {list.isLoading ? <Loading /> : list.error ? <div className="p-4"><ErrorBox error={list.error} onRetry={() => list.refetch()} /></div> : !list.data?.items.length ? (
          <EmptyState icon={<Mail />} title="No invitations" description={exam || q || access !== "any" ? "Change the search or the filters." : "Create an assessment from a job and its candidates are listed here."} />
        ) : (
          <Table><THead>{manage && <Th className="w-px"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label="Select everyone on this page" disabled={!onPage.length} checked={allOnPage}
            onChange={() => setPicked(allOnPage ? picked.filter((x) => !onPage.includes(x)) : [...new Set([...picked, ...onPage])])} /></Th>}<Th>Candidate</Th><Th>Job</Th><Th>Sign-in details</Th><Th>Assessment</Th><Th /></THead>
            <TBody>{list.data.items.map((a) => (
              <tr key={a.id}>{manage && <Td>{canRevoke(a) && <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label={`Select ${a.candidate}`} checked={picked.includes(a.id)}
                onChange={(e) => setPicked(e.target.checked ? [...picked, a.id] : picked.filter((x) => x !== a.id))} />}</Td>}<Td><div className="font-medium text-slate-900">{a.candidate}</div><div className="text-xs text-slate-500">{a.email}</div></Td><Td>{a.job}</Td>
                <Td><AccessBadge status={a.access_status} /><AccessTimes a={a} /></Td>
                <Td><Badge tone={a.assessment_status === "evaluated" ? "green" : a.assessment_status === "missed" ? "red" : "slate"}>{PROGRESS_LABELS[a.assessment_status ?? ""] ?? "Not started"}</Badge></Td>
                <Td className="text-right"><span className="inline-flex flex-wrap justify-end gap-1.5">{manage && canReissue(a) && <Reissue a={a} onConfirm={() => reissue.mutateAsync(a.id).catch(() => undefined)} />}
                  {manage && canRevoke(a) && <ConfirmButton size="sm" variant="ghost" title={`Revoke the sign-in of ${a.candidate}?`} confirmLabel="Revoke" message="It stops working at once, and so does the page they have open. Saved answers stay. You can give a new sign-in later."
                    onConfirm={() => revoke.mutateAsync(a.id).catch(() => undefined)}>Revoke</ConfirmButton>}</span></Td></tr>))}</TBody></Table>
        )}
        {(list.data?.total ?? 0) > 0 && <DataPagination page={page} pageSize={pageSize} total={list.data?.total ?? 0} onPage={setPage} onPageSize={(n) => { setPageSize(n); setPage(1); }} noun="invitations" />}
      </Card>
      <InlineError error={retry.error ?? remind.error ?? reissue.error ?? revoke.error ?? revokeMany.error} />
      {policy && <AccessPolicyDialog onClose={() => setPolicy(false)} />}
      <IssuedDialog issued={issued} onClose={() => setIssued(null)} />
    </div>
  );
}

/** When the sign-in was used or stops working, under its status. */
export function AccessTimes({ a }: { a: Application }) {
  const x = a.access;
  const text = !x ? null : x.used_at ? fmtDateTime(x.used_at) : x.status === "revoked" ? fmtDateTime(x.revoked_at) : x.expires_at ? `${x.status === "expired" ? "ended" : "until"} ${fmtDateTime(x.expires_at)}` : null;
  return <>{text && <span className="mt-1 block text-xs text-slate-500">{text}</span>}{x?.mail_error && <span className="mt-0.5 block max-w-[16rem] truncate text-xs text-red-700" title={x.mail_error}>{x.mail_error}</span>}</>;
}

export function Reissue({ a, onConfirm }: { a: Application; onConfirm: () => Promise<unknown> }) {
  return <ConfirmButton size="sm" title={`New sign-in for ${a.candidate}?`} confirmLabel="Give a new sign-in" message="A new one-time sign-in is made and e-mailed. The old one stops working at once. An examination already started continues where it was."
    onConfirm={onConfirm}>New sign-in</ConfirmButton>;
}

export function IssuedDialog({ issued, onClose }: { issued: Credential | null; onClose: () => void }) {
  return (
    <Dialog open={!!issued} onOpenChange={(o) => !o && onClose()} title={issued?.emailed ? "New sign-in on its way" : `Sign-in for ${issued?.candidate ?? ""}`} wide={!issued?.emailed}
      description={issued?.emailed ? undefined : "E-mail delivery is not set up, so pass this on yourself now. It cannot be shown again."}
      footer={<Button onClick={onClose}>Done</Button>}>
      {issued?.emailed ? <p className="text-sm text-slate-700">It goes to {issued.email} and works once, until {fmtDateTime(issued.expires_at ?? issued.closes_at)}. Only the candidate sees it. The earlier one has stopped working.</p>
        : issued && <CredentialList items={[issued]} />}
    </Dialog>
  );
}
