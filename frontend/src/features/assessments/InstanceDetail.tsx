import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, BellRing, CalendarClock, Target, CheckCircle2, Gauge, PlayCircle, UserPlus, Users, XCircle } from "lucide-react";
import { useState } from "react";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { Link, useParams } from "react-router-dom";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, KeyValue, Loading, PageHeader, StatCard, StatGrid,
  Select, StatusBadge, TBody, Td, Textarea, Th, THead, Table,
} from "@/components/ui";
import { download, get, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { fmtDateTime, getOrgTimezone, localInputToIso, pct, titleCase } from "@/utils";
import { ModeBadge, MultiPicker, SUBMIT_REASONS, ServerClockNote } from "@/components/shared/assessment";
import { LifecycleBadge } from "@/features/assessments/lifecycle";

/** ISO instant → "YYYY-MM-DDTHH:MM" wall-clock in the org time zone (for datetime-local inputs). */
function isoToLocalInput(iso: string) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: getOrgTimezone(), hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).formatToParts(new Date(iso));
  const g = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${g("year")}-${g("month")}-${g("day")}T${g("hour")}:${g("minute")}`;
}

/** Move a "YYYY-MM-DDTHH:MM" wall-clock value by whole days (time of day unchanged). */
function shiftLocal(v: string, days: number) {
  const [d, t] = v.split("T");
  const [y, m, dd] = d.split("-").map(Number);
  const x = new Date(Date.UTC(y, m - 1, dd + days));
  return `${x.getUTCFullYear()}-${String(x.getUTCMonth() + 1).padStart(2, "0")}-${String(x.getUTCDate()).padStart(2, "0")}T${t}`;
}

export default function InstanceDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const canManage = can("assessments.manage");
  const canReview = can("assessments.manage");  // release results / grant retakes: management only
  const inst = useQuery({ queryKey: ["instance", id], queryFn: () => get<any>(`/instances/${id}`) });
  const assessment = useQuery({
    queryKey: ["assessment", String(inst.data?.assessment_id)], queryFn: () => get<any>(`/assessments/${inst.data.assessment_id}`), enabled: !!inst.data,
  });
  const emps = useEmployeeOptions();
  const [addOpen, setAddOpen] = useState(false);
  const [addIds, setAddIds] = useState<number[]>([]);
  const [picked, setPicked] = useState<number[]>([]);  // assignments ticked to be revoked, on any page
  const [resched, setResched] = useState<{ opens: string; closes: string; publish: string; err?: string } | null>(null);
  const [retake, setRetake] = useState<{ asg: any; extra: string; reason: string; err?: string } | null>(null);

  const inv = [["instance", id], ["instances"]];
  // Candidates: searched, filtered and paged on the server (one examination can have hundreds of people).
  const depts = useDepartments();
  const desigs = useDesignations();
  const [find, setFind] = useState({ q: "", status: "", department_id: "", designation_id: "", sort: "employee" });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const setFilter = (patch: Partial<typeof find>) => { setFind((x) => ({ ...x, ...patch })); setPage(1); };
  const people = useQuery({
    queryKey: ["instance", id, "assignments", find, page, pageSize], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: any[]; total: number }>(`/instances/${id}/assignments${qs({
      page, page_size: pageSize, q: find.q.trim() || undefined, status: find.status || undefined,
      department_id: find.department_id || undefined, designation_id: find.designation_id || undefined, sort: find.sort })}`),
  });
  const remind = useAction(() => post<{ reminded: number; already_reminded: number }>(`/instances/${id}/remind`), {
    success: (r: any) => r.reminded ? `Reminder sent to ${r.reminded} ${r.reminded === 1 ? "person" : "people"}`
      : r.already_reminded ? "Everyone was already reminded in the last hour" : "Nobody is waiting to sit this examination",
    invalidate: [["notifications"]],
  });
  const retryMails = useAction(() => post<{ retried: number }>(`/instances/${id}/retry-emails`), {
    success: (r: { retried: number }) => (r.retried ? `Sending ${r.retried} again` : "No failed e-mails to send again"), invalidate: [["instance", id]] });
  const exporting = useAction(() => download(`/instances/${id}/export`, `talvo-examination-${id}.csv`), { success: "Downloaded" });
  const assign = useAction((ids: number[]) => post(`/instances/${id}/assign`, { user_ids: ids }), {
    success: (r: any) => `${r.assigned} employee(s) added`, invalidate: inv, onSuccess: () => { setAddOpen(false); setAddIds([]); },
  });
  const revoke = useAction((b: { assignment_ids: number[] } | { everyone: true }) => post<{ revoked: number; skipped: number }>(`/instances/${id}/revoke`, b), {
    success: (r: { revoked: number; skipped: number }) => `Revoked for ${r.revoked} ${r.revoked === 1 ? "person" : "people"}${r.skipped ? `. ${r.skipped} had already started and keep it` : ""}`,
    invalidate: inv, onSuccess: () => setPicked([]),
  });
  const reschedule = useAction((b: { opens_at: string; closes_at: string; publish_at?: string }) => post(`/instances/${id}/reschedule`, b), {
    success: "Session rescheduled", invalidate: inv, onSuccess: () => setResched(null),
  });
  const publishNow = useAction(() => post(`/instances/${id}/publish-now`, {}), {
    success: "Published; assignees have been notified", invalidate: inv,
  });
  const cancel = useAction(() => post(`/instances/${id}/cancel`), { success: (r: any) => (r?.was_published ?? inst.data?.is_published) ? "Session cancelled; the people assigned were told" : "Session cancelled. It was never published, so nobody had been told about it", invalidate: inv });
  const startNow = useAction(() => post(`/instances/${id}/start-now`), { success: "Exam is open now; assignees have been notified", invalidate: inv });
  const release = useAction(() => post(`/instances/${id}/release-results`), { success: "Results released to employees", invalidate: inv });
  const grant = useAction((b: { asgId: number; extra_attempts: number; reason: string }) =>
    post(`/assignments/${b.asgId}/grant-retake`, { extra_attempts: b.extra_attempts, reason: b.reason }), {
    success: "Retake granted; the employee has been notified", invalidate: inv, onSuccess: () => setRetake(null),
  });

  if (inst.isLoading) return <Loading />;
  if (inst.error) return <ErrorBox error={inst.error} />;
  const i = inst.data;
  const now = Date.now();
  const closed = i.status !== "scheduled" || new Date(i.closes_at).getTime() <= now;
  const hasAttempts = (i.assignments ?? []).some((a: any) => a.attempts.length);
  const version = assessment.data?.versions?.find((v: any) => v.version === i.version);
  const policy: string | undefined = version?.settings?.result_policy;
  const counts = i.status_counts ?? {};
  const assigned = i.assigned || 0;
  const completed = counts.completed ?? 0;
  const finishedOrMissed = completed + (counts.missed ?? 0);
  const revocable = canManage && !closed && !i.recruitment;
  const canTake = (a: any) => revocable && a.status === "assigned" && !a.attempts.length;
  const onPage: number[] = (people.data?.items ?? []).filter(canTake).map((a: any) => a.assignment_id);
  const allOnPage = onPage.length > 0 && onPage.every((x) => picked.includes(x));
  const told = i.is_published ? "They are told that they no longer need to take it. " : "Nobody has been told about it yet, so nobody is notified. ";
  const waiting = (counts.assigned ?? 0) + (counts.in_progress ?? 0);

  function submitResched() {
    if (!resched) return;
    if (!resched.opens || !resched.closes) return setResched({ ...resched, err: "Both times are required" });
    const o = localInputToIso(resched.opens), c = localInputToIso(resched.closes);
    if (new Date(c) <= new Date(o)) return setResched({ ...resched, err: "Closing time must be after opening time" });
    if (new Date(c).getTime() <= Date.now()) return setResched({ ...resched, err: "Closing time must be in the future" });
    const p = !i.is_published && resched.publish ? localInputToIso(resched.publish) : undefined;
    if (p && new Date(p) > new Date(o)) return setResched({ ...resched, err: "Publication must be on or before the opening time" });
    reschedule.mutate({ opens_at: o, closes_at: c, ...(p ? { publish_at: p } : {}) });
  }

  function submitRetake() {
    if (!retake) return;
    const n = Number(retake.extra);
    if (!(Number.isInteger(n) && n >= 1 && n <= 5)) return setRetake({ ...retake, err: "Grant 1 to 5 extra attempts" });
    if (retake.reason.trim().length < 3) return setRetake({ ...retake, err: "A reason is required (min. 3 characters)" });
    grant.mutate({ asgId: retake.asg.assignment_id, extra_attempts: n, reason: retake.reason.trim() });
  }

  return (
    <div>
      <Link to="/admin/calendar" className="mb-3 inline-flex items-center gap-1 text-xs text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> Calendar</Link>
      <PageHeader title={i.assessment_name}
        description={<span className="flex flex-wrap items-center gap-2">
          <LifecycleBadge state={i.lifecycle} />
          <ModeBadge mode={i.mode} /> <span>Version {i.version}</span>
          <span>· {fmtDateTime(i.opens_at)} – {fmtDateTime(i.closes_at)}</span>
        </span>}
        actions={<>
          <Button variant="secondary" asChild><Link to={`/admin/assessments/${i.assessment_id}`}>Assessment</Link></Button>
          {canManage && !closed && <Button variant="secondary" onClick={() => setAddOpen(true)}><UserPlus className="h-4 w-4" /> Add people</Button>}
          {canManage && i.status === "scheduled" && !hasAttempts && new Date(i.opens_at).getTime() > now && (
            <ConfirmButton size="md" variant="primary" title="Start this exam now" confirmLabel="Start now"
              message={<>The session opens immediately instead of {fmtDateTime(i.opens_at)}, stays open for the same length of time, and every assignee is notified now.</>}
              onConfirm={() => startNow.mutateAsync(undefined)}><PlayCircle className="h-4 w-4" /> Start now</ConfirmButton>
          )}
          {canManage && i.status === "scheduled" && !hasAttempts && new Date(i.closes_at).getTime() > now && (
            <Button variant="secondary" onClick={() => setResched({ opens: isoToLocalInput(i.opens_at), closes: isoToLocalInput(i.closes_at), publish: i.publish_at ? isoToLocalInput(i.publish_at) : "" })}><CalendarClock className="h-4 w-4" /> Change date &amp; time</Button>
          )}
          {canManage && i.status === "scheduled" && i.is_published && !closed && waiting > 0 && (
            <ConfirmButton size="md" variant="secondary" title="Send a reminder" confirmLabel="Send reminder"
              message={`${waiting} ${waiting === 1 ? "person has" : "people have"} not finished this examination. Each gets one notice in the portal and one e-mail. Pressing this again within the hour tells nobody twice.`}
              onConfirm={() => remind.mutateAsync(undefined)}><BellRing className="h-4 w-4" /> Remind</ConfirmButton>
          )}
          {canManage && i.status === "scheduled" && !i.is_published && !closed && (
            <ConfirmButton size="md" variant="secondary" title="Publish now" confirmLabel="Publish now"
              message="Assignees can see this session immediately and are notified by e-mail and in-app. Publication cannot be undone."
              onConfirm={() => publishNow.mutateAsync(undefined)}>Publish now</ConfirmButton>
          )}
          {canReview && !i.results_released_at && (policy === "manual" || !policy) && i.status !== "cancelled" && (
            <ConfirmButton size="md" variant="primary" title="Release results" confirmLabel="Release"
              message="Every evaluated result in this session becomes visible to its employee, who is notified. This cannot be undone."
              onConfirm={() => release.mutateAsync(undefined)}>Release results</ConfirmButton>
          )}
          {canManage && i.status === "scheduled" && !hasAttempts && (
            <ConfirmButton size="md" variant="danger" title="Cancel session" confirmLabel="Cancel session"
              message={i.is_published ? "Everyone assigned is told that this session is cancelled. This cannot be undone; sessions with started attempts cannot be cancelled."
                : "This session has not been published, so nobody has been told about it and nobody will be notified. This cannot be undone."}
              onConfirm={() => cancel.mutateAsync(undefined)}>Cancel session</ConfirmButton>
          )}
        </>} />

      <StatGrid className="mb-4 md:grid-cols-3 xl:grid-cols-6">
        <StatCard icon={<Users />} label="People" value={assigned} hint={counts.assigned ? `${counts.assigned} not started` : undefined} />
        <StatCard icon={<CheckCircle2 />} label="Completed" value={completed} tone="good" />
        <StatCard icon={<PlayCircle />} label="In progress" value={counts.in_progress ?? 0} />
        <StatCard icon={<AlertTriangle />} label="Missed" value={counts.missed ?? 0} tone={counts.missed ? "bad" : "default"} />
        <StatCard icon={<Gauge />} label="Participation" value={finishedOrMissed ? pct((completed / finishedOrMissed) * 100) : "—"} hint="Completed ÷ (completed + missed)" />
        <StatCard icon={<Target />} label="Average score" value={i.average_percent == null ? "—" : pct(i.average_percent)}
          hint={i.evaluated ? `${i.evaluated} evaluated ${i.evaluated === 1 ? "attempt" : "attempts"}` : "Nothing evaluated yet"} />
      </StatGrid>

      <Card className="mb-4">
        <CardHeader title="Session" />
        <div className="p-5">
          <KeyValue items={[
            ["State", <LifecycleBadge key="s" state={i.lifecycle} />],
            ["Visible to employees from", <span key="p">{fmtDateTime(i.publish_at)}{i.is_published ? (i.published_at ? ` · published ${fmtDateTime(i.published_at)}` : " · published") : " · not yet published (employees cannot see it and have not been notified)"}</span>],
            ["Window opens", fmtDateTime(i.opens_at)],
            ["Window closes", fmtDateTime(i.closes_at)],
            ["Duration", `${i.duration_minutes} min (deadline = start + duration, or window close if earlier)`],
            ["Mode", i.mode === "proctored" ? "Proctored — camera, microphone and consent required" : "Normal — no camera or microphone"],
            ["Result publication", policy ? titleCase(policy) : "—"],
            ["E-mails", <span key="m" className="inline-flex flex-wrap items-center gap-2">
              {Object.keys(i.emails ?? {}).length ? ["sent", "queued", "failed", "cancelled"].filter((k) => i.emails[k]).map((k) => <Badge key={k} tone={k === "sent" ? "green" : k === "failed" ? "red" : "slate"}>{i.emails[k]} {k}</Badge>) : "None"}
              {canManage && !!i.emails?.failed && <Button size="sm" variant="secondary" loading={retryMails.isPending} onClick={() => retryMails.mutate(undefined)}>Retry failed e-mails</Button>}
            </span>],
            ["Results released", i.results_released_at ? fmtDateTime(i.results_released_at) : policy === "manual" ? "Not yet — release manually" : "—"],
          ]} />
          <div className="mt-4"><ServerClockNote /></div>
        </div>
      </Card>

      <Card>
        <CardHeader title="Assignees and attempts" actions={<Button size="sm" variant="secondary" loading={exporting.isPending} onClick={() => exporting.mutate(undefined)}>Export CSV</Button>} description="Retakes always create a new attempt; earlier attempts and their results are never modified." />
        <div className="grid grid-cols-1 gap-2 border-b border-slate-100 p-3 md:grid-cols-5">
          <Input className="md:col-span-2" value={find.q} onChange={(e) => setFilter({ q: e.target.value })} placeholder="Search a person" aria-label="Search candidates" />
          <Select value={find.status} onChange={(e) => setFilter({ status: e.target.value })} aria-label="Status">
            <option value="">Any status</option><option value="assigned">Not started</option><option value="in_progress">In progress</option>
            <option value="completed">Completed</option><option value="missed">Missed</option><option value="cancelled">Cancelled or revoked</option>
          </Select>
          <Select value={find.department_id} onChange={(e) => setFilter({ department_id: e.target.value })} aria-label="Department">
            <option value="">Any department</option>{depts.data?.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
          <Select value={find.designation_id} onChange={(e) => setFilter({ designation_id: e.target.value })} aria-label="Designation">
            <option value="">Any designation</option>{desigs.data?.map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </Select>
        </div>
        {revocable && !!counts.assigned && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-3 py-2">
            <span className="flex-1 text-xs text-slate-600" role="status">{picked.length ? `${picked.length} selected` : "Tick people to take this examination back from them."}</span>
            {picked.length > 0 && <Button size="sm" variant="ghost" onClick={() => setPicked([])}>Clear</Button>}
            {picked.length > 0 && <ConfirmButton size="md" variant="danger" title={`Revoke this examination for ${picked.length} ${picked.length === 1 ? "person" : "people"}?`} confirmLabel="Revoke"
              message={`${told}Anyone who starts before you confirm keeps it. You can give it back with “Add people”.`}
              onConfirm={() => revoke.mutateAsync({ assignment_ids: picked }).catch(() => undefined)}>Revoke {picked.length} selected</ConfirmButton>}
            {!picked.length && <ConfirmButton size="sm" variant="danger" title="Revoke this examination for everyone who has not started?" confirmLabel="Revoke for all of them"
              message={`${counts.assigned} ${counts.assigned === 1 ? "person has" : "people have"} not started. ${told}People who started or finished keep their attempts and results.`}
              onConfirm={() => revoke.mutateAsync({ everyone: true }).catch(() => undefined)}>Revoke for all who have not started</ConfirmButton>}
          </div>
        )}
        {people.isLoading ? <Loading /> : people.error ? <div className="p-4"><ErrorBox error={people.error} onRetry={() => people.refetch()} /></div> : !people.data?.items.length ? (
          <EmptyState icon={<Users />} title={assigned ? "Nobody matches" : "No one assigned"}
            description={assigned ? "Change the search or the filters." : "Assignees come from the assessment targets. You can also add people to this session directly."} />
        ) : (
          <Table>
            <THead>{revocable && <Th className="w-px"><input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label="Select everyone on this page who has not started" disabled={!onPage.length} checked={allOnPage}
              onChange={() => setPicked(allOnPage ? picked.filter((x) => !onPage.includes(x)) : [...new Set([...picked, ...onPage])])} /></Th>}<Th>Employee</Th><Th>Department</Th><Th>Status</Th><Th>Attempt</Th><Th>Started</Th><Th>Submitted</Th><Th>Reason</Th><Th>Score</Th><Th>Result</Th><Th>Review</Th><Th /></THead>
            <TBody>
              {people.data.items.map((a: any) => {
                const rows = a.attempts.length ? a.attempts : [null];
                return rows.map((t: any, k: number) => (
                  <tr key={`${a.assignment_id}-${k}`} className={k > 0 ? "border-t-0" : ""}>
                    {k === 0 && <>
                      {revocable && <Td rowSpan={rows.length}>{canTake(a) && <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" aria-label={`Select ${a.full_name}`} checked={picked.includes(a.assignment_id)}
                        onChange={(e) => setPicked(e.target.checked ? [...picked, a.assignment_id] : picked.filter((x) => x !== a.assignment_id))} />}</Td>}
                      <Td rowSpan={rows.length} className="font-medium text-slate-800">
                        <div className="flex items-center gap-2.5">
                          <PersonAvatar name={a.full_name} seed={a.user_id} size="sm" />
                          <div>{a.full_name}{a.extra_attempts > 0 && <div className="text-xs font-normal text-slate-500">+{a.extra_attempts} retake(s) granted</div>}</div>
                        </div>
                      </Td>
                      <Td rowSpan={rows.length} className="text-xs"><div className="text-slate-800">{a.department ?? "—"}</div><div className="text-slate-500">{a.designation ?? ""}</div></Td>
                      <Td rowSpan={rows.length}><StatusBadge status={a.revoked ? "revoked" : a.status} /></Td>
                    </>}
                    {t ? <>
                      <Td><Link to={`/admin/attempts/${t.id}`} className="text-accent-700 hover:underline">#{t.attempt_number}</Link> <StatusBadge status={t.status} /></Td>
                      <Td className="whitespace-nowrap text-xs">{fmtDateTime(t.started_at)}</Td>
                      <Td className="whitespace-nowrap text-xs">{fmtDateTime(t.submitted_at)}</Td>
                      <Td className="text-xs">{t.submit_reason ? (SUBMIT_REASONS[t.submit_reason] ?? titleCase(t.submit_reason)) : "—"}</Td>
                      <Td className="figure font-medium text-slate-900">{pct(t.percentage)}</Td>
                      <Td>{t.passed == null ? "—" : t.passed
                        ? <Badge tone="green" className="gap-1"><CheckCircle2 aria-hidden className="h-3 w-3" />Pass</Badge>
                        : <Badge tone="red" className="gap-1"><XCircle aria-hidden className="h-3 w-3" />Fail</Badge>}</Td>
                      <Td>{t.review_status && t.review_status !== "none" ? <StatusBadge status={t.review_status} /> : <span className="text-xs text-slate-400">—</span>}</Td>
                    </> : <Td colSpan={7} className="text-xs text-slate-400">No attempt yet</Td>}
                    {k === 0 && (
                      <Td rowSpan={rows.length} className="text-right">
                        {canReview && !closed && a.status !== "cancelled" && (
                          <Button size="sm" variant="secondary" onClick={() => setRetake({ asg: a, extra: "1", reason: "" })}>Grant retake</Button>
                        )}
                      </Td>
                    )}
                  </tr>
                ));
              })}
            </TBody>
          </Table>
        )}
        {(people.data?.total ?? 0) > 0 && (
          <DataPagination page={page} pageSize={pageSize} total={people.data?.total ?? 0} onPage={setPage}
            onPageSize={(n) => { setPageSize(n); setPage(1); }} noun="candidates" />
        )}
      </Card>

      <Dialog open={addOpen} onOpenChange={setAddOpen} title="Add people to this session" description="They are notified immediately and receive the configured reminders."
        footer={<>
          <Button variant="secondary" onClick={() => setAddOpen(false)}>Cancel</Button>
          <Button loading={assign.isPending} disabled={!addIds.length} onClick={() => assign.mutate(addIds)}>Add {addIds.length || ""}</Button>
        </>}>
        <MultiPicker loading={emps.isLoading} error={emps.error} items={(emps.data ?? []).filter((e) => !(i.assignments ?? []).some((a: any) => a.user_id === e.id && !a.revoked))} value={addIds} onChange={setAddIds}
          getLabel={(e) => e.full_name} getSub={(e) => e.email} placeholder="Search employees…" />
      </Dialog>

      <Dialog open={!!resched} onOpenChange={(o) => !o && setResched(null)} title="Change date & time"
        description={`Times are in the organisation time zone (${getOrgTimezone()}). ${i.is_published ? "Assignees are notified." : "Nobody is notified before publication."}`}
        footer={<>
          <Button variant="secondary" onClick={() => setResched(null)}>Cancel</Button>
          <Button loading={reschedule.isPending} onClick={submitResched}>Save new time</Button>
        </>}>
        {resched && (
          <div className="space-y-4">
            <div>
              <div className="label">Move the whole session</div>
              <div className="flex flex-wrap gap-1.5">
                {([["−1 week", -7], ["−1 day", -1], ["+1 day", 1], ["+1 week", 7]] as const).map(([l, d]) => (
                  <Button key={l} size="sm" variant="secondary" onClick={() => setResched({
                    ...resched, err: undefined, opens: shiftLocal(resched.opens, d), closes: shiftLocal(resched.closes, d),
                    publish: resched.publish ? shiftLocal(resched.publish, d) : "",
                  })}>{l}</Button>
                ))}
              </div>
            </div>
            <Field label="Opens at"><Input type="datetime-local" value={resched.opens} onChange={(e) => setResched({ ...resched, opens: e.target.value, err: undefined })} /></Field>
            {!i.is_published && (
              <Field label="Publish at" hint="When employees can see the session and are notified. Must be on or before opening.">
                <Input type="datetime-local" value={resched.publish} onChange={(e) => setResched({ ...resched, publish: e.target.value, err: undefined })} />
              </Field>
            )}
            <Field label="Closes at" error={resched.err}><Input type="datetime-local" value={resched.closes} onChange={(e) => setResched({ ...resched, closes: e.target.value, err: undefined })} /></Field>
            <p className="text-xs text-slate-500">Only possible before any attempt has started. The server validates against its own clock.</p>
          </div>
        )}
      </Dialog>

      <Dialog open={!!retake} onOpenChange={(o) => !o && setRetake(null)} title={`Grant retake — ${retake?.asg.full_name ?? ""}`}
        description="Allows additional attempts within this session window. Each retake creates a new attempt; the original attempt and its result are kept unchanged."
        footer={<>
          <Button variant="secondary" onClick={() => setRetake(null)}>Cancel</Button>
          <Button loading={grant.isPending} onClick={submitRetake}>Grant retake</Button>
        </>}>
        {retake && (
          <div className="space-y-4">
            <Field label="Extra attempts"><Input type="number" min={1} max={5} className="w-28" value={retake.extra} onChange={(e) => setRetake({ ...retake, extra: e.target.value, err: undefined })} /></Field>
            <Field label="Reason (shared with the employee and audited)" error={retake.err}>
              <Textarea value={retake.reason} onChange={(e) => setRetake({ ...retake, reason: e.target.value, err: undefined })} placeholder="e.g. Network outage during the first attempt" />
            </Field>
          </div>
        )}
      </Dialog>
    </div>
  );
}
