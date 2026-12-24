/**
 * People & Onboarding: from a resume to an employee who can sign in. One list, filtered by what has to happen next.
 * Backend: /onboarding/*. Accounts are created only by approving someone.
 */
import { useEffect, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCheck, FileUp, ListPlus, Search, SearchX, Send, UserPlus, UsersRound } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Badge, Button, Card, ConfirmButton, DataPagination, EmptyState, ErrorBox, Input, Loading, PageHeader, Select, Table, TBody, Td, Th, THead } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, type Page } from "@/features/organization/listing";
import { cn } from "@/utils";
import { AddPersonDialog, BulkEditDialog, ImportDialog, ONBOARDING, UploadDialog } from "./dialogs";
import { AccessRequests, useAccessCounts } from "./AccessRequests";
import { GROUPS, isBusy, isEditable, nextStep, QUIET, stageTone, type Counts, type OnboardingRecord } from "./model";

type Listing = Page<OnboardingRecord> & { counts: Counts; can_send_email: boolean };
type Refused = { id: number; name: string | null; reason: string };
const FILTERS = ["q", "department_id", "missing"];

/** Two lists on one page: people HR brings in, and employees who asked for access themselves. */
export default function PeopleOnboarding() {
  const { can } = useAuth();
  const lp = useListParams();
  const records = can("onboarding.manage") || can("onboarding.approve");
  const requests = can("registrations.approve");
  const counts = useAccessCounts(requests);
  const view = requests && (!records || lp.get("view") === "requests") ? "requests" : "records";
  const nav = useNavigate();
  const views = records && requests ? (
    <div className="seg" role="group" aria-label="What to show">
      {([["records", "Onboarding"], ["requests", "Access requests"]] as const).map(([k, label]) => (
        <button key={k} type="button" aria-pressed={view === k} className={cn("seg-btn", view === k && "seg-on")} onClick={() => nav(k === "requests" ? "?view=requests" : "?")}>
          {label}{k === "requests" && !!counts.data?.open && <span className="ml-1.5 rounded-full bg-amber-100 px-1.5 text-xs font-semibold tabular-nums text-amber-800">{counts.data.open}</span>}
        </button>
      ))}
    </div>
  ) : null;
  if (view === "requests") {
    return (
      <div className="space-y-4">
        <PageHeader title="People & Onboarding" description="Employees who asked for access. Approve one and TALVO sends the sign-in details." />
        {views}
        <AccessRequests />
      </div>
    );
  }
  return <Records views={views} />;
}

function Records({ views }: { views: ReactNode }) {
  const { can } = useAuth();
  const prepare = can("onboarding.manage");
  const approver = can("onboarding.approve");
  const lp = useListParams();
  const nav = useNavigate();
  const [search, setSearch] = useSearchParam(lp);
  const depts = useDepartments(true);
  const [open, setOpen] = useState<"upload" | "add" | "import" | null>(null);
  const [chosen, setChosen] = useState<number[]>([]);
  const [editing, setEditing] = useState<number[]>([]);
  const [refused, setRefused] = useState<Refused[]>([]);
  const group = GROUPS.find((g) => g.key === lp.get("group")) ?? GROUPS[GROUPS.length - 1];
  const q = useQuery({
    queryKey: ["onboarding", "records", lp.query], queryFn: () => get<Listing>(`/onboarding/records${qs(lp.query)}`), placeholderData: keepPreviousData,
    refetchInterval: (s) => ((s.state.data?.counts.processing || s.state.data?.counts.creating) ? 3000 : 30_000),
  });
  const rows = q.data?.items ?? [];
  const key = JSON.stringify(lp.query);
  useEffect(() => { setChosen([]); }, [key]);

  const picked = rows.filter((r) => chosen.includes(r.id));
  const toSubmit = picked.filter(isEditable);
  const toApprove = picked.filter((r) => r.status === "pending_approval");
  const done = () => { setChosen([]); setEditing([]); };
  const submit = useAction((ids: number[]) => post<{ submitted: number; refused: Refused[] }>("/onboarding/submit", { ids }), {
    success: (r) => `${r.submitted} sent for approval`, invalidate: ONBOARDING, onSuccess: (r) => { setRefused(r.refused); done(); },
  });
  const approve = useAction((ids: number[]) => post<{ approved: number; refused: Refused[]; failed: Refused[] }>("/onboarding/approve", { ids }), {
    success: (r) => `${r.approved} approved`, invalidate: [...ONBOARDING, ["employees"], ["employee-options"]], onSuccess: (r) => { setRefused(r.refused); done(); },
  });
  const selectable = rows.filter((r) => (prepare && isEditable(r)) || (approver && r.status === "pending_approval"));
  const filtered = hasFilters(lp, FILTERS);
  const clear = () => { setSearch(""); clearFilters(lp, FILTERS); };

  return (
    <div className="space-y-4">
      <PageHeader title="People & Onboarding" description="Upload resumes, review what was found, approve, and TALVO creates the account and sends the sign-in details."
        actions={prepare && <>
          <Button variant="secondary" onClick={() => setOpen("import")}><ListPlus className="h-4 w-4" /> Import list</Button>
          <Button variant="secondary" onClick={() => setOpen("add")}><UserPlus className="h-4 w-4" /> Add employee</Button>
          <Button onClick={() => setOpen("upload")}><FileUp className="h-4 w-4" /> Upload resumes</Button>
        </>} />
      {views}

      {q.data && !q.data.can_send_email && (
        <div role="alert" className="flex items-start gap-2.5 rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
          <AlertTriangle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
          <span>No mail server is set up, so sign-in details wait in the queue. {can("email.manage") ? <Link className="font-semibold underline underline-offset-2" to="/admin/notifications/email">Set up e-mail</Link> : "Ask your administrator to set it up."}</span>
        </div>
      )}
      {refused.length > 0 && (
        <div role="alert" className="rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
          <div className="flex justify-between gap-3"><span className="font-semibold">{refused.length} could not go through</span>
            <button type="button" className="text-xs font-semibold underline underline-offset-2" onClick={() => setRefused([])}>Hide</button></div>
          <ul className="mt-1 space-y-0.5">{refused.map((r) => <li key={r.id}><Link className="font-medium underline-offset-2 hover:underline" to={`/admin/onboarding/${r.id}`}>{r.name ?? "No name yet"}</Link>: {r.reason}</li>)}</ul>
        </div>
      )}

      <Card>
        <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-100 px-3 pt-2" role="group" aria-label="Onboarding stage">
          {GROUPS.filter((g) => !QUIET.includes(g.key) || g.key === group.key || !!q.data?.counts[g.key as "all"]).map((g) => {
            const on = group.key === g.key;
            const n = q.data?.counts[(g.key || "all") as "all"];
            return (
              <button key={g.key} type="button" aria-pressed={on} onClick={() => lp.set({ group: g.key })}
                className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors", on ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800")}>
                {g.label}{n !== undefined && <span className={cn("ml-1.5 tabular-nums", g.key === "failed" && n > 0 ? "font-semibold text-red-600" : "text-slate-500")}>{n}</span>}
              </button>
            );
          })}
        </div>
        {chosen.length > 0 ? (
          <div className="flex min-h-[3.75rem] flex-wrap items-center gap-2 border-b border-slate-100 bg-accent-50/60 px-4 py-2.5">
            <span className="mr-auto text-sm font-medium text-slate-900" role="status">{chosen.length} selected</span>
            <Button size="sm" variant="ghost" onClick={() => setChosen([])}>Clear</Button>
            {prepare && toSubmit.length > 0 && <>
              <Button size="sm" variant="secondary" onClick={() => setEditing(toSubmit.map((r) => r.id))}>Set details</Button>
              <Button size="sm" loading={submit.isPending} onClick={() => submit.mutate(toSubmit.map((r) => r.id))}><Send className="h-3.5 w-3.5" /> Send {toSubmit.length} for approval</Button>
            </>}
            {approver && toApprove.length > 0 && (
              <ConfirmButton variant="primary" title={`Approve ${toApprove.length} ${toApprove.length === 1 ? "person" : "people"}?`} confirmLabel="Approve"
                message="Each person gets an account and an e-mail with a temporary password, which they change when they first sign in."
                onConfirm={() => approve.mutateAsync(toApprove.map((r) => r.id))}><CheckCheck className="h-3.5 w-3.5" /> Approve {toApprove.length}</ConfirmButton>
            )}
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 px-4 py-3">
            <div className="relative min-w-[14rem] flex-1">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
              <Input className="pl-8" placeholder="Search name, e-mail or code" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search people" />
            </div>
            <Select className="w-48" aria-label="Department" value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
              <option value="">All departments</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
            <Select className="w-48" aria-label="Details" value={lp.get("missing")} onChange={(e) => lp.set({ missing: e.target.value })}>
              <option value="">Any details</option><option value="true">Missing details</option>
            </Select>
            {filtered && <Button variant="ghost" size="sm" onClick={clear}>Clear</Button>}
          </div>
        )}
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
          <EmptyState icon={filtered ? <SearchX /> : <UsersRound />} title={filtered ? "No one matches" : group.empty}
            action={filtered ? <Button variant="secondary" onClick={clear}>Clear filters</Button>
              : prepare && ["", "review"].includes(group.key) ? <Button onClick={() => setOpen("upload")}><FileUp className="h-4 w-4" /> Upload resumes</Button> : undefined} />
        ) : (
          <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
            <Table>
              <THead>
                <Th className="w-10">{selectable.length > 0 && <input type="checkbox" aria-label="Select everyone on this page" className="h-4 w-4 rounded border-slate-300 accent-accent-500"
                  checked={selectable.every((r) => chosen.includes(r.id))} onChange={(e) => setChosen(e.target.checked ? selectable.map((r) => r.id) : [])} />}</Th>
                <Th>Person</Th><Th>Department</Th><Th>Skills</Th><Th>Status</Th><Th>Next step</Th>
              </THead>
              <TBody>
                {rows.map((r) => (
                  <tr key={r.id} className="cursor-pointer" onClick={() => nav(`/admin/onboarding/${r.id}`)}>
                    <Td onClick={(e) => e.stopPropagation()}>{selectable.includes(r) && <input type="checkbox" aria-label={`Select ${r.full_name ?? r.email ?? "this record"}`} className="h-4 w-4 rounded border-slate-300 accent-accent-500"
                      checked={chosen.includes(r.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id))} />}</Td>
                    <Td className="max-w-[16rem]">
                      <Link to={`/admin/onboarding/${r.id}`} onClick={(e) => e.stopPropagation()} className="block truncate font-medium text-slate-900 hover:text-accent-700">{r.full_name ?? r.resume?.filename ?? "No name yet"}</Link>
                      <span className="block truncate text-xs text-slate-500">{r.email ?? "No e-mail yet"}</span>
                      <span className="mt-1 block sm:hidden"><Badge tone={stageTone(r.stage)}>{r.stage_label}</Badge></span>
                    </Td>
                    <Td><span className="block">{r.department ?? "—"}</span><span className="block text-xs text-slate-500">{r.designation}</span></Td>
                    <Td className="whitespace-nowrap text-xs text-slate-600">{r.skills.approved + r.skills.pending ? <>{r.skills.approved} approved{r.skills.pending > 0 && <span className="text-amber-700"> · {r.skills.pending} to check</span>}</> : r.resume ? "None found" : "No resume"}</Td>
                    <Td><Badge tone={stageTone(r.stage)} className={isBusy(r) ? "animate-pulse" : undefined}>{r.stage_label}</Badge></Td>
                    <Td className="max-w-[18rem] text-xs text-slate-600">{nextStep({ ...r, can_send_email: q.data?.can_send_email })}</Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </div>
        )}
        {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="people" />}
      </Card>
      <UploadDialog open={open === "upload"} onClose={() => setOpen(null)} onDone={() => q.refetch()} />
      <AddPersonDialog open={open === "add"} onClose={() => setOpen(null)} />
      <ImportDialog open={open === "import"} onClose={() => setOpen(null)} onDone={() => q.refetch()} />
      <BulkEditDialog key={editing.join()} ids={editing} onClose={() => setEditing([])} onDone={done} />
    </div>
  );
}
