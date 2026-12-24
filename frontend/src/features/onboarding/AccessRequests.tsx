/**
 * Access requests: employees who asked to be let in with their code and work e-mail. Opening one marks it as under
 * review, so two people do not work on the same request. Approving creates the sign-in details and e-mails them.
 * Backend: /registrations*. The list is already limited to the departments the caller is responsible for.
 */
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, BadgeCheck, Inbox, Search, SearchX } from "lucide-react";
import { Badge, Button, Card, Checkbox, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, Select, Table, TBody, Td, Textarea, Th, THead } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import type { Page } from "@/features/organization/listing";
import { skillLine } from "@/features/expertise/topics";
import { TempPasswordReveal } from "@/features/employees/TempPassword";
import { cn, fmtDateTime } from "@/utils";

export type AccessStage = "pending" | "under_review" | "more_info" | "approved" | "activated" | "rejected";
export type AccessRequest = {
  id: number; user_id: number; full_name: string; email: string; employee_code: string | null; stage: AccessStage; created_at: string; decision_note: string | null;
  requested_department: string | null; department_id: number | null; designation_id: number | null; designation: string | null; known_employee: boolean; code_belongs_to: string | null;
  /** From the enrollment: the skills they declared, whether HR's records already list them, and a title that is not in the list yet. */
  skills?: { name: string; level: number | null; years: number | null; note: string | null }[]; on_roster?: boolean | null; requested_designation_name?: string | null;
};
type Decision = { ok: boolean; emailed?: boolean; temp_password?: string | null };
export type AccessCounts = Record<AccessStage | "open" | "all", number>;
export const ACCESS_KEYS = [["registrations"], ["employees"], ["employee-options"], ["dashboard-home"], ["onboarding"]];

const STAGE: Record<AccessStage, { label: string; tone: "amber" | "blue" | "green" | "red" | "slate" }> = {
  pending: { label: "Submitted", tone: "amber" }, under_review: { label: "Under review", tone: "blue" }, more_info: { label: "More information required", tone: "slate" },
  approved: { label: "Approved", tone: "blue" }, activated: { label: "Active", tone: "green" }, rejected: { label: "Rejected", tone: "red" },
};
const TABS: { key: "open" | "all" | AccessStage; label: string }[] = [
  { key: "open", label: "To decide" }, { key: "approved", label: "Approved" }, { key: "activated", label: "Activated" }, { key: "rejected", label: "Rejected" }, { key: "all", label: "All" }];
const isOpen = (r: AccessRequest) => ["pending", "under_review", "more_info"].includes(r.stage);

export const useAccessCounts = (enabled = true) =>
  useQuery({ queryKey: ["registrations", "counts"], queryFn: () => get<AccessCounts>("/registrations/counts"), refetchInterval: 60_000, enabled });

/** What HR's own records say about the request, in one line. */
export function recordCheck(r: Pick<AccessRequest, "known_employee" | "code_belongs_to" | "employee_code">): { ok: boolean; text: string } {
  if (r.code_belongs_to) return { ok: false, text: `This code belongs to ${r.code_belongs_to}` };
  if (r.known_employee) return { ok: true, text: "Matches an employee you added" };
  return { ok: false, text: r.employee_code ? "Not in your employee records yet" : "No employee code given" };
}

export function AccessRequests() {
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const tab = TABS.find((t) => t.key === lp.get("status")) ?? TABS[0];
  const counts = useAccessCounts();
  const q = useQuery({
    queryKey: ["registrations", "list", lp.query], placeholderData: keepPreviousData, refetchInterval: 30_000,
    queryFn: () => get<Page<AccessRequest>>(`/registrations${qs({ status: tab.key, q: lp.get("q"), page: lp.page, page_size: lp.pageSize })}`),
  });
  const [open, setOpen] = useState<AccessRequest | null>(null);
  const rows = q.data?.items ?? [];
  return (
    <Card>
      <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-100 px-3 pt-2" role="group" aria-label="Request status">
        {TABS.map((t) => (
          <button key={t.key} type="button" aria-pressed={t === tab} onClick={() => lp.set({ status: t.key === "open" ? "" : t.key })}
            className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors", t === tab ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800")}>
            {t.label}{counts.data && <span className="ml-1.5 tabular-nums text-slate-500">{counts.data[t.key]}</span>}
          </button>
        ))}
      </div>
      <div className="border-b border-slate-100 px-4 py-3">
        <div className="relative max-w-md">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
          <Input className="pl-8" placeholder="Search name, e-mail or employee code" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search access requests" />
        </div>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
        <EmptyState icon={lp.get("q") ? <SearchX /> : <Inbox />} title={lp.get("q") ? "No request matches" : tab.key === "open" ? "No requests to decide" : "Nothing here yet"}
          description={lp.get("q") ? undefined : "Employees enroll from the sign-in page and wait here for your decision."}
          action={lp.get("q") ? <Button variant="secondary" onClick={() => setSearch("")}>Clear search</Button> : undefined} />
      ) : (
        <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          <Table>
            <THead><Th>Person</Th><Th>Employee code</Th><Th>Role</Th><Th>Employee record</Th><Th>Status</Th><Th>Asked</Th><Th /></THead>
            <TBody>
              {rows.map((r) => {
                const c = recordCheck(r);
                return (
                  <tr key={r.id}>
                    <Td className="max-w-[16rem]"><span className="block truncate font-medium text-slate-900">{r.full_name}</span><span className="block truncate text-xs text-slate-500">{r.email}</span></Td>
                    <Td className="tabular-nums">{r.employee_code ?? "—"}</Td>
                    <Td className="max-w-[14rem]"><span className="block truncate">{r.designation ?? r.requested_designation_name ?? "—"}</span><span className="block truncate text-xs text-slate-500">{r.requested_department}{r.skills?.length ? `${r.requested_department ? " · " : ""}${r.skills.length} ${r.skills.length === 1 ? "skill" : "skills"}` : ""}</span></Td>
                    <Td className="text-xs">{isOpen(r) ? <span className={cn("flex items-center gap-1.5", c.ok ? "text-emerald-700" : r.code_belongs_to ? "text-red-700" : "text-slate-600")}>
                      {c.ok ? <BadgeCheck aria-hidden className="h-3.5 w-3.5 shrink-0" /> : r.code_belongs_to ? <AlertTriangle aria-hidden className="h-3.5 w-3.5 shrink-0" /> : null}{c.text}</span> : "—"}</Td>
                    <Td><Badge tone={STAGE[r.stage].tone}>{STAGE[r.stage].label}</Badge></Td>
                    <Td className="whitespace-nowrap text-xs">{fmtDateTime(r.created_at)}</Td>
                    <Td className="text-right">{isOpen(r) && <Button size="sm" variant="secondary" aria-label={`Review the request of ${r.full_name}`} onClick={() => setOpen(r)}>Review</Button>}</Td>
                  </tr>
                );
              })}
            </TBody>
          </Table>
        </div>
      )}
      {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="requests" />}
      <ReviewDialog key={open?.id ?? 0} req={open} onClose={() => setOpen(null)} />
    </Card>
  );
}

export function ReviewDialog({ req, onClose }: { req: AccessRequest | null; onClose: () => void }) {
  const [f, setF] = useState({ code: req?.employee_code ?? "", dept: req?.department_id ? String(req.department_id) : "", desig: req?.designation_id ? String(req.designation_id) : "", mgr: "" });
  const wanted = req?.requested_designation_name ?? null;
  const [add, setAdd] = useState(false);
  const [mode, setMode] = useState<"approve" | "ask" | "reject">("approve");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string>();
  const depts = useDepartments();
  const desigs = useDesignations(f.dept ? Number(f.dept) : null);
  const people = useEmployeeOptions();
  const pick = useAction((id: number) => post(`/registrations/${id}/review`), { invalidate: [["registrations"]] });
  const { mutate: start } = pick;
  useEffect(() => { if (req?.stage === "pending") start(req.id); }, [req?.id, req?.stage, start]);
  const [passOn, setPassOn] = useState<Decision | null>(null);  // approved, but there is no mail server to tell them
  const send = useAction(({ path, body }: { path: string; body: unknown }) => post<Decision>(`/registrations/${req!.id}/${path}`, body), {
    success: (r) => (mode === "approve" ? (r.emailed === false ? "Approved" : "Approved. The sign-in details are on their way.") : mode === "ask" ? "Question sent" : "Request rejected"),
    invalidate: ACCESS_KEYS, onSuccess: (r) => (r.emailed === false ? setPassOn(r) : onClose()),
  });
  if (!req) return null;
  if (passOn) return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`${req.full_name} can sign in`} description="E-mail is not set up, so nothing was sent to them." footer={<Button onClick={onClose}>Done</Button>}>
      <div className="space-y-3 text-sm text-slate-700">
        <p>Username: <b className="select-all font-medium text-slate-900">{req.email}</b></p>
        {passOn.temp_password ? <><TempPasswordReveal password={passOn.temp_password} /><p>Pass both on yourself. They choose their own password when they first sign in.</p></>
          : <p>They sign in with the password they already chose. If they have none, an administrator can set a temporary one on their employee page.</p>}
      </div>
    </Dialog>
  );
  const c = recordCheck({ ...req, code_belongs_to: f.code.trim() === (req.employee_code ?? "") ? req.code_belongs_to : null });
  const go = () => {
    if (mode === "approve") {
      return send.mutate({ path: "approve", body: { employee_code: f.code.trim() || null, department_id: f.dept ? Number(f.dept) : null, designation_id: f.desig ? Number(f.desig) : null, add_designation: !!wanted && !f.desig && add, manager_id: f.mgr ? Number(f.mgr) : null } });
    }
    if (note.trim().length < 3) return setErr(mode === "ask" ? "Write what you need to know" : "Add a short reason");
    send.mutate({ path: mode, body: { note: note.trim() } });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={req.full_name} description={`${req.email} asked for access on ${fmtDateTime(req.created_at)}`}
      footer={mode === "approve" ? <>
        <Button variant="ghost" className="mr-auto" onClick={() => setMode("reject")}>Reject</Button>
        <Button variant="secondary" onClick={() => setMode("ask")}>Ask for more</Button>
        <Button loading={send.isPending} onClick={go}>Approve and give access</Button>
      </> : <>
        <Button variant="secondary" onClick={() => { setMode("approve"); setErr(undefined); }}>Back</Button>
        <Button variant={mode === "reject" ? "danger" : "primary"} loading={send.isPending} onClick={go}>{mode === "reject" ? "Reject request" : "Send question"}</Button>
      </>}>
      {mode === "approve" ? (
        <div className="space-y-4">
          <p className={cn("flex items-center gap-2 rounded-control border px-3 py-2 text-sm", c.ok ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800")}>
            {c.ok ? <BadgeCheck aria-hidden className="h-4 w-4 shrink-0" /> : <AlertTriangle aria-hidden className="h-4 w-4 shrink-0" />}{c.text}</p>
          {req.stage === "more_info" && req.decision_note && <p className="text-sm text-slate-600">You asked: “{req.decision_note}”</p>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Employee code"><Input value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} /></Field>
            <Field label="Department"><Select value={f.dept} onChange={(e) => setF({ ...f, dept: e.target.value, desig: "" })}><option value="">Not set</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
            <Field label="Designation"><Select value={f.desig} onChange={(e) => setF({ ...f, desig: e.target.value })}><option value="">Not set</option>{desigs.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
            <Field label="Manager"><Select value={f.mgr} onChange={(e) => setF({ ...f, mgr: e.target.value })}><option value="">Not set</option>{people.data?.map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}</Select></Field>
          </div>
          {wanted && !f.desig && <div className="rounded-control border border-slate-200 px-4 py-3"><p className="text-sm text-slate-700">They wrote <b className="font-medium text-slate-900">{wanted}</b>, which is not in your designations. Choose one above, or:</p>
            <Checkbox label={`Add “${wanted}” to the designations`} checked={add} onChange={setAdd} /></div>}
          {!!req.skills?.length && <div><div className="label">Skills they declared</div>
            <ul className="divide-y divide-slate-100 rounded-control border border-slate-200 text-sm">{req.skills.map((s) => { const line = skillLine(s); return <li key={s.name} className="px-3 py-2"><b className="font-medium text-slate-900">{s.name}</b>{line && <span className="text-slate-500"> · {line}</span>}{s.note && <span className="block text-xs text-slate-600">{s.note}</span>}</li>; })}</ul>
            <p className="mt-1.5 text-xs text-slate-500">Their own words. Examinations and reviewers verify them later.</p></div>}
          <p className="text-xs text-slate-500">They get a username and a temporary password, and choose their own password when they first sign in.</p>
        </div>
      ) : (
        <Field label={mode === "ask" ? "What do you need to know?" : "Reason"} error={err} hint={mode === "ask" ? "Goes to them by e-mail. They answer by sending the request again." : "Kept with the request. They cannot sign in."}>
          <Textarea autoFocus value={note} onChange={(e) => { setNote(e.target.value); setErr(undefined); }} />
        </Field>
      )}
    </Dialog>
  );
}
