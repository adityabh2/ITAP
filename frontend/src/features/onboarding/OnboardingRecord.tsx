/** One new employee: the details, what the resume says, and the one decision that is due. */
import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Check, Download, FileText, Link2, RotateCcw } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge, Button, Card, CardHeader, ConfirmButton, ErrorBox, Input, KeyValue, Loading, PageHeader } from "@/components/ui";
import { api, del, download, get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { bodyOf, draftOf, EMPTY, ONBOARDING, PersonFields, ReasonDialog, type Draft } from "./dialogs";
import { fileProblem, isBusy, isEditable, lineOf, nextStep, RESUME_TYPES, stageTone, stepIndex, STEPS, type OnboardingRecord as Rec, type ResumeData } from "./model";
import { SkillReview, type SkillChange } from "./SkillReview";

function Steps({ stage }: { stage: string }) {
  const at = stepIndex(stage);
  return (
    <ol className="flex min-w-[36rem] items-center px-5 py-4" aria-label="Onboarding progress">
      {STEPS.map((s, i) => (
        <li key={s} className={cn("flex items-center", i < STEPS.length - 1 && "flex-1")} aria-current={i === at ? "step" : undefined}>
          <span className={cn("grid h-6 w-6 shrink-0 place-items-center rounded-full text-[11px] font-semibold", i < at ? "bg-accent-600 text-white" : i === at ? "bg-accent-50 text-accent-700 ring-2 ring-accent-600" : "bg-slate-100 text-slate-500")}>
            {i < at ? <Check className="h-3.5 w-3.5" aria-label="done" /> : i + 1}</span>
          <span className={cn("ml-2 whitespace-nowrap text-xs", i === at ? "font-semibold text-slate-900" : "text-slate-500")}>{s}</span>
          {i < STEPS.length - 1 && <span aria-hidden className={cn("mx-3 h-px flex-1", i < at ? "bg-accent-600" : "bg-slate-200")} />}
        </li>
      ))}
    </ol>
  );
}

function Found({ data }: { data: ResumeData }) {
  const list = (title: string, rows?: unknown[]) => rows?.length ? (
    <div key={title}><h3 className="mb-1 text-xs font-semibold text-slate-500">{title}</h3><ul className="space-y-1 text-sm text-slate-700">{rows.map((r, i) => <li key={i}>{lineOf(r)}</li>)}</ul></div>
  ) : null;
  return (
    <div className="space-y-4 p-5">
      <KeyValue items={[["Experience", data.experience_years != null ? `${data.experience_years} years` : "Not stated"], ["Location", data.location || "Not stated"]]} />
      {!!data.jobs?.length && (
        <div><h3 className="mb-1.5 text-xs font-semibold text-slate-500">Previous work</h3>
          <ul className="space-y-3">{data.jobs.map((j, i) => (
            <li key={i} className="text-sm"><span className="font-medium text-slate-900">{[j.title, j.organisation].filter(Boolean).join(", ") || "Role"}</span>{j.period && <span className="block text-xs text-slate-500">{j.period}</span>}
              {!!j.responsibilities?.length && <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-600">{j.responsibilities.slice(0, 6).map((x, k) => <li key={k}>{x}</li>)}</ul>}</li>
          ))}</ul></div>
      )}
      {list("Projects", data.projects)}{list("Education", data.education)}{list("Certifications", data.certifications)}
    </div>
  );
}

export default function OnboardingRecord() {
  const { id } = useParams();
  const nav = useNavigate();
  const { can } = useAuth();
  const prepare = can("onboarding.manage");
  const approver = can("onboarding.approve");
  const q = useQuery({
    queryKey: ["onboarding", "record", id], queryFn: () => get<Rec>(`/onboarding/records/${id}`),
    refetchInterval: (s) => (s.state.data && (isBusy(s.state.data) || s.state.data.stage === "account_created") ? 3000 : false),
  });
  const r = q.data;
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [why, setWhy] = useState<"send-back" | "reject" | null>(null);
  const saved = r ? JSON.stringify(draftOf(r)) : "";
  useEffect(() => { if (saved) setDraft(JSON.parse(saved)); }, [saved]);
  const act = useAction(({ path, body, method }: { path: string; body?: unknown; method?: "put" | "del"; done?: string }) => (method === "put" ? put(path, body) : method === "del" ? del(path) : post(path, body)),
    { invalidate: [...ONBOARDING, ["employees"], ["employee-options"], ["skills"]] });
  const [fileError, setFileError] = useState<string | null>(null);
  const upload = useAction(async (form: FormData) => {
    const out = await api<{ files: { result: string; message: string | null }[] }>("/onboarding/resumes", { form });
    if (out.files[0].result !== "uploaded") throw new Error(out.files[0].message ?? "The resume was not accepted");
  }, { success: "Resume added", invalidate: ONBOARDING });
  if (q.isLoading) return <Loading />;
  if (q.error || !r) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;

  const base = `/onboarding/records/${r.id}`;
  const editable = prepare && isEditable(r);
  const skillsOpen = prepare && !!r.resume?.skills && !["rejected", "approved"].includes(r.status);
  const dirty = editable && JSON.stringify(draft) !== saved;
  const clear = (r.resume?.skills ?? []).filter((s) => s.status === "pending" && !s.needs_check).length;
  const unresolved = r.problems.find((p) => p.kind === "duplicate" && p.user_id);
  const save = () => act.mutateAsync({ path: base, method: "put", body: bodyOf(draft) });
  const submit = async () => {
    if (dirty) await save();
    const out: any = await act.mutateAsync({ path: "/onboarding/submit", body: { ids: [r.id] } });
    if (out.refused?.length) await q.refetch();
  };
  const replace = async (f: File | undefined) => {
    if (!f) return;
    const form = new FormData();
    form.append("files", f);
    form.append("record_id", String(r.id));
    await upload.mutateAsync(form);
  };

  let main: ReactNode = null;
  if (editable) main = <Button loading={act.isPending} disabled={!dirty && r.problems.length > 0} onClick={() => void submit().catch(() => undefined)}>Send for approval</Button>;
  else if (approver && r.stage === "pending_approval") main = <>
    <Button variant="ghost" onClick={() => setWhy("reject")}>Reject</Button><Button variant="secondary" onClick={() => setWhy("send-back")}>Send back</Button>
    <ConfirmButton size="md" variant="primary" title={`Approve ${r.full_name}?`} confirmLabel="Approve" message="An account is created and an e-mail with a temporary password is sent. They change it when they first sign in."
      onConfirm={() => act.mutateAsync({ path: "/onboarding/approve", body: { ids: [r.id] } })}>Approve</ConfirmButton></>;
  else if (approver && (r.stage === "account_failed" || r.stage === "approved")) main = <Button loading={act.isPending} onClick={() => act.mutate({ path: `${base}/create-account` })}>Create the account now</Button>;
  else if (approver && ["account_created", "invited", "invite_failed"].includes(r.stage)) main = (
    <ConfirmButton size="md" variant={r.stage === "invite_failed" ? "primary" : "secondary"} title="Send the sign-in details again?" confirmLabel="Send again" message="A new temporary password is sent to the same account. The earlier one stops working."
      onConfirm={() => act.mutateAsync({ path: `${base}/resend` })}><RotateCcw className="h-3.5 w-3.5" /> Send invitation again</ConfirmButton>);

  return (
    <div className="space-y-4">
      <Link to="/admin/onboarding" className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> People & Onboarding</Link>
      <PageHeader title={r.full_name ?? "New employee"} actions={<>
        {prepare && !r.user_id && !["approved", "account_created"].includes(r.status) && <ConfirmButton size="md" variant="ghost" title="Delete this record?" confirmLabel="Delete"
          message="The record and its resume are deleted for good. This cannot be undone." onConfirm={async () => { await act.mutateAsync({ path: base, method: "del" }); nav("/admin/onboarding"); }}>Delete</ConfirmButton>}
        {r.user_id && <Button asChild variant="secondary"><Link to={`/admin/employees/${r.user_id}`}>Open employee profile</Link></Button>}{main}</>}
        description={<span className="inline-flex flex-wrap items-center gap-2"><Badge tone={stageTone(r.stage)}>{r.stage_label}</Badge>{nextStep(r)}</span>} />
      {r.stage !== "rejected" && <Card className="overflow-x-auto"><Steps stage={r.stage} /></Card>}
      {r.note && <p className="rounded-control border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-700"><span className="font-semibold">{r.stage === "rejected" ? "Rejected" : "Sent back"}:</span> {r.note}</p>}
      {r.problems.length > 0 && (
        <div role="alert" className="flex flex-wrap items-start gap-2.5 rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
          <AlertTriangle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
          <ul className="min-w-0 flex-1 space-y-0.5">{r.problems.map((p, i) => <li key={i}>{p.message}{p.record_id && <> · <Link className="font-semibold underline underline-offset-2" to={`/admin/onboarding/${p.record_id}`}>Open it</Link></>}</li>)}</ul>
          {editable && unresolved && <ConfirmButton title="Attach to the existing employee?" confirmLabel="Attach" message="The resume and its skills are attached to the account that already exists. No new account is made."
            onConfirm={() => act.mutateAsync({ path: `${base}/link-existing` })}><Link2 className="h-3.5 w-3.5" /> It is the same person</ConfirmButton>}
        </div>
      )}

      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          {r.resume?.status === "ready" ? (
            <Card>
              <CardHeader title="Skills found in the resume" description="A mention is not proof of skill. Approved skills shape this person's examinations; removed ones never do."
                actions={skillsOpen && clear > 0 && <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ path: `${base}/skills/approve-clear` })}>Approve {clear} with evidence</Button>} />
              <SkillReview skills={r.resume.skills ?? []} editable={skillsOpen} busy={act.isPending} onChange={(sid: number, c: SkillChange) => act.mutate({ path: `${base}/skills/${sid}`, method: "put", body: c })}
                onAdd={(skill_id) => act.mutate({ path: `${base}/skills`, body: { skill_id } })} />
            </Card>
          ) : (
            <Card className="p-6 text-sm text-slate-600">
              {!r.resume ? "No resume yet. Attach one and TALVO finds the skills; without it, continue with the details alone." : r.resume.status === "failed"
                ? <><p className="font-semibold text-slate-900">The resume could not be read</p><p className="mt-1">{r.resume.error} The original is kept: download it and fill in the details by hand, read it again, or replace it.</p></>
                : <span className="animate-pulse">Reading the resume. This page updates by itself.</span>}
            </Card>
          )}
          {r.resume?.data && r.resume.status === "ready" && <Card><CardHeader title="Experience" /><Found data={r.resume.data} /></Card>}
        </div>
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader title="Details" actions={dirty && <Button size="sm" loading={act.isPending} onClick={() => void save().catch(() => undefined)}>Save</Button>} />
            <div className="p-5">{editable ? <PersonFields value={draft} onChange={setDraft} /> : <KeyValue items={[["Work e-mail", r.email], ["Employee code", r.employee_code], ["Department", r.department], ["Designation", r.designation],
              ["Manager", r.manager], ["Joining date", r.joining_date ? fmtDate(r.joining_date) : null], ["Phone", r.phone]]} />}</div>
          </Card>
          <Card>
            <CardHeader title="Resume" />
            <div className="space-y-3 p-5">
              {r.resume && <div className="flex items-start gap-3"><FileText aria-hidden className="mt-0.5 h-5 w-5 shrink-0 text-slate-400" /><div className="min-w-0"><div className="truncate text-sm font-medium text-slate-900">{r.resume.filename}</div>
                <div className="text-xs text-slate-500">Uploaded {fmtDateTime(r.resume.uploaded_at)}{r.resume.method === "ai" ? " · read with AI help" : ""}</div></div></div>}
              <div className="flex flex-wrap gap-2">
                {r.resume && <Button size="sm" variant="secondary" onClick={() => download(`${base}/resume`, r.resume!.filename)}><Download className="h-3.5 w-3.5" /> Download</Button>}
                {r.resume && prepare && !isBusy(r) && (editable || r.status === "account_created") && <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ path: `${base}/read-again` })}><RotateCcw className="h-3.5 w-3.5" /> Read again</Button>}
              </div>
              {(editable || (prepare && r.status === "account_created")) && <label className="block text-xs text-slate-500">{r.resume ? "Replace it" : "Attach a resume"}
                <Input type="file" accept={RESUME_TYPES} className="mt-1 h-auto py-1.5" disabled={upload.isPending} onChange={(e) => { const f = e.target.files?.[0]; const bad = f && fileProblem(f); if (bad) { setFileError(bad); return; } setFileError(null); void replace(f).catch(() => undefined); }} /></label>}
              {fileError && <p role="alert" className="text-xs text-red-600">{fileError}</p>}
            </div>
          </Card>
          <Card>
            <CardHeader title="History" />
            <div className="p-5"><KeyValue items={[["Added", `${fmtDateTime(r.created_at)}${r.created_by ? ` by ${r.created_by}` : ""}`], ["Sent for approval by", r.submitted_by], ["Approved", r.approved_at ? `${fmtDateTime(r.approved_at)} by ${r.approved_by}` : null],
              ["Account created", r.activated_at ? fmtDateTime(r.activated_at) : null], ["Invitation", r.invitation ? r.invitation.status === "sent" ? `Sent ${fmtDateTime(r.invitation.sent_at)}` : r.invitation.status === "failed" ? "Failed" : "Waiting to be sent" : null]]} /></div>
          </Card>
        </div>
      </div>
      <ReasonDialog kind={why} record={r} onClose={() => setWhy(null)} />
    </div>
  );
}
