/**
 * Automation Center (spec §11). Every background job with its state, manual "run now" (queued for the worker, which
 * is the single runner), pause/resume, retries for failed items, run history and the operations attention summary.
 * Backend: GET /system/automation, GET /system/automation/history, POST /system/automation/jobs/{name}/run|enabled|retry,
 * GET /system/attention.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Activity, AlertTriangle, Cpu, History as HistoryIcon, PauseCircle, Play, RotateCcw, SearchX } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, DataPagination, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatCard, StatGrid, StatusBadge,
  TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { FlowSettings } from "./FlowSettings";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { fmtDateTime } from "@/utils";
import { useListParams } from "@/hooks/useListParams";
import { clearFilters, hasFilters, type Page } from "@/features/organization/listing";

type Job = {
  name: string; label: string; description: string; trigger: string; group: string; enabled: boolean; interval_seconds: number;
  last_run_at: string | null; last_status: string | null; last_processed: number | null; last_error: string | null;
  last_success_at: string | null; next_expected_run: string | null; overdue: boolean; runs_24h: number; failures_24h: number;
  processed_24h: number; recent_failures: any[]; pending_request: { requested_at: string; requested_by_name?: string } | null;
  retry: { supported: boolean; label: string | null; pending: number | null };
};

/** Jobs in the order the work happens; anything new lands under "Other". */
const FLOW: [string, string[]][] = [
  ["New employees and messages", ["read_resumes", "create_accounts", "send_emails"]],
  ["Examinations", ["prepare_assessments", "run_schedules", "build_campaigns", "publish_instances", "exam_notices", "close_instances", "expire_attempts", "sweep_device_grace"]],
  ["Results and performance", ["evaluate_submitted", "refresh_reviews", "learning_snapshots", "task_and_review_reminders"]],
  ["Questions and learning", ["generate_module_questions", "process_materials", "module_exam_supply"]],
];
function byFlow(jobs: Job[]): [string, Job[]][] {
  const known = FLOW.flatMap(([, n]) => n);
  return [...FLOW.map(([t, names]) => [t, names.flatMap((n) => jobs.filter((j) => j.name === n))] as [string, Job[]]), ["Other", jobs.filter((j) => !known.includes(j.name))] as [string, Job[]]].filter(([, l]) => l.length);
}
const firstLine = (e?: string | null) => (e ?? "").split("\n")[0];

function Attention() {
  const q = useQuery({ queryKey: ["system-attention"], queryFn: () => get<any>("/system/attention"), refetchInterval: 30_000 });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  const items: [string, number, string | null][] = [
    ["Failed e-mails", d.email.failed, null],
    ["E-mails queued over 15 min", d.email.queued_over_15min, null],
    ["Unique-paper shortages", d.allocation_shortages.length, null],
    ["Attempts awaiting evaluation", d.evaluation_pending, null],
    ["Open review items", d.review_queue_open, "/admin/results/review"],
    ["Draft questions to approve", d.draft_questions, "/admin/bank/questions"],
    ["Modules awaiting approval", d.modules_pending, null],
    ["Open performance disputes", d.disputes_open, null],
  ];
  return (
    <Card>
      <CardHeader title="Needs attention" description="Live operational backlog. Refreshes every 30 seconds." />
      <ul className="grid grid-cols-1 divide-y divide-slate-100 sm:grid-cols-2 sm:divide-y-0">
        {items.map(([label, n, to]) => (
          <li key={label} className="flex items-center justify-between gap-3 px-5 py-2.5 text-sm transition-colors hover:bg-slate-50/70">
            <span className="text-slate-700">{to && n ? <Link className="hover:text-accent-700" to={to}>{label}</Link> : label}</span>
            <span className={n ? "figure min-w-[1.75rem] rounded-full bg-amber-50 px-2 py-0.5 text-center text-xs font-semibold text-amber-700" : "figure min-w-[1.75rem] text-center text-xs text-slate-400"}>{n}</span>
          </li>
        ))}
      </ul>
      {d.allocation_shortages.length > 0 && (
        <div className="border-t border-slate-100 px-5 py-3 text-xs text-slate-600">
          {d.allocation_shortages.map((s: any) => (
            <div key={s.instance_id}><Link className="text-accent-700 hover:underline" to={`/admin/instances/${s.instance_id}`}>{s.assessment}</Link> · opens {fmtDateTime(s.opens_at)} · {s.missing_papers} paper(s) missing</div>
          ))}
        </div>
      )}
    </Card>
  );
}

const HISTORY_FILTERS = ["job", "status", "trigger", "start", "end"];

function History({ jobs }: { jobs: Job[] }) {
  const lp = useListParams();
  const params = {
    job: lp.get("job"), status: lp.get("status"), trigger: lp.get("trigger"), start: lp.get("start"), end: lp.get("end"),
    page: lp.page, page_size: lp.pageSize,
  };
  const q = useQuery({
    queryKey: ["automation-history", params],
    queryFn: () => get<Page<any>>(`/system/automation/history${qs(params)}`),
    placeholderData: keepPreviousData,
  });
  const [open, setOpen] = useState<number | null>(null);
  const filtered = hasFilters(lp, HISTORY_FILTERS);
  const clear = () => clearFilters(lp, HISTORY_FILTERS);
  return (
    <Card>
      <CardHeader title="Run history" description="Runs that processed something, every failure, and every manual run." />
      <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-5 py-3 sm:grid-cols-3 lg:grid-cols-5">
        <Field label="Job">
          <Select value={params.job} onChange={(e) => lp.set({ job: e.target.value })}>
            <option value="">All jobs</option>{jobs.map((j) => <option key={j.name} value={j.name}>{j.label}</option>)}
          </Select>
        </Field>
        <Field label="Status">
          <Select value={params.status} onChange={(e) => lp.set({ status: e.target.value })}>
            <option value="">Any status</option><option value="ok">Succeeded</option><option value="failed">Failed</option>
          </Select>
        </Field>
        <Field label="Trigger">
          <Select value={params.trigger} onChange={(e) => lp.set({ trigger: e.target.value })}>
            <option value="">Any trigger</option><option value="schedule">Scheduled</option><option value="manual">Manual</option>
          </Select>
        </Field>
        <Field label="From"><Input type="date" value={params.start} max={params.end || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
        <Field label="To"><Input type="date" value={params.end} min={params.start || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
      </div>
      {filtered && (
        <div className="flex justify-end border-b border-slate-100 px-5 py-2">
          <Button size="sm" variant="ghost" onClick={clear}>Clear filters</Button>
        </div>
      )}
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items.length ? (
        filtered ? (
          <EmptyState icon={<SearchX />} title="No results match these filters" action={<Button size="sm" variant="secondary" onClick={clear}>Clear filters</Button>} />
        ) : (
          <EmptyState icon={<Activity />} title="No runs logged" description="Successful runs that found nothing to do are not logged." />
        )
      ) : (
        <div className={q.isPlaceholderData ? "opacity-60" : undefined}>
          <Table>
            <THead><Th>Started</Th><Th>Job</Th><Th>Trigger</Th><Th>Status</Th><Th>Processed</Th><Th>Duration</Th><Th>Error</Th></THead>
            <TBody>
              {q.data.items.map((r: any) => (
                <Fragment key={r.id}>
                  <tr>
                    <Td className="whitespace-nowrap text-xs">{fmtDateTime(r.started_at, { timeStyle: "medium" })}</Td>
                    <Td className="text-sm">{r.label}</Td>
                    <Td className="text-xs">{r.trigger === "manual" ? <>Manual{r.requested_by_name && <span className="text-slate-500"> · {r.requested_by_name}</span>}</> : "Scheduled"}</Td>
                    <Td><StatusBadge status={r.status === "ok" ? "completed" : "failed"} label={r.status === "ok" ? "ok" : "failed"} /></Td>
                    <Td className="tabular-nums">{r.processed}</Td>
                    <Td className="tabular-nums text-xs">{r.duration_ms != null ? `${r.duration_ms} ms` : "—"}</Td>
                    <Td className="max-w-sm text-xs text-red-700">
                      {r.error ? <button type="button" aria-expanded={open === r.id} className="text-left hover:underline" onClick={() => setOpen(open === r.id ? null : r.id)}>{firstLine(r.error)}</button> : "—"}
                    </Td>
                  </tr>
                  {open === r.id && <tr><Td colSpan={7}><pre className="max-h-64 overflow-auto rounded bg-slate-50 p-3 text-[11px] text-slate-700">{r.error}</pre></Td></tr>}
                </Fragment>
              ))}
            </TBody>
          </Table>
        </div>
      )}
      {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="runs" />}
    </Card>
  );
}

export default function AutomationCenter() {
  const { can } = useAuth();
  const canRun = can("settings.manage");
  const q = useQuery({ queryKey: ["automation"], queryFn: () => get<any>("/system/automation"), refetchInterval: 15_000 });
  const inv = [["automation"], ["automation-history"], ["system-attention"]];
  const run = useAction((name: string) => post(`/system/automation/jobs/${name}/run`), { success: (r: any) => r.message, invalidate: inv });
  const toggle = useAction(({ name, enabled }: { name: string; enabled: boolean }) => post(`/system/automation/jobs/${name}/enabled`, { enabled }), {
    success: (r: any) => (r.enabled ? "Schedule resumed" : "Schedule paused"), invalidate: inv,
  });
  const retry = useAction((name: string) => post(`/system/automation/jobs/${name}/retry`, {}), {
    success: (r: any) => r.still_short ? `${r.fixed.length} session(s) fixed, ${r.still_short.length} still short` : `${r.retried} item(s) retried; a run is queued`,
    invalidate: inv,
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  const jobs: Job[] = d.jobs;
  const failing = jobs.filter((j) => j.last_status === "failed").length;
  const paused = jobs.filter((j) => !j.enabled).length;
  const failures24 = jobs.reduce((n, j) => n + j.failures_24h, 0);

  return (
    <div className="space-y-4">
      <PageHeader title="Automation Control Centre" description="What TALVO does by itself, whether it worked, and what to retry." />
      <StatGrid>
        <StatCard icon={<Cpu />} label="Worker" value={d.worker.healthy ? "Running" : "Not running"} tone={d.worker.healthy ? "good" : "bad"}
          hint={d.worker.last_seen ? `Last seen ${fmtDateTime(d.worker.last_seen, { timeStyle: "medium" })}` : "No heartbeat recorded"} />
        <StatCard icon={<AlertTriangle />} label="Jobs failing now" value={failing} tone={failing ? "bad" : "good"} />
        <StatCard icon={<HistoryIcon />} label="Failures in 24 h" value={failures24} tone={failures24 ? "warn" : "default"} />
        <StatCard icon={<PauseCircle />} label="Paused jobs" value={paused} tone={paused ? "warn" : "default"} />
      </StatGrid>
      {!d.worker.healthy && (
        <div role="alert" className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700 animate-fade-in">
          <AlertTriangle aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
          The worker has not reported recently. Scheduled jobs, publication, reminders and manual runs wait until it is running again.
        </div>
      )}

      {canRun && <FlowSettings />}

      <Card>
        <CardHeader title="Tasks" description="What starts each task, when it last ran and what failed." />
        <Table>
          <THead><Th>Task</Th><Th>Starts when</Th><Th>Last run</Th><Th>Next run</Th><Th>24 h</Th><Th /></THead>
          <TBody>
            {byFlow(jobs).map(([title, list]) => <Fragment key={title}>
              <tr><td colSpan={6} className="bg-slate-50 px-5 py-2 text-xs font-semibold text-slate-600">{title}</td></tr>
              {list.map((j) => (
              <tr key={j.name} className="align-top">
                <Td className="max-w-xs">
                  <div className="flex items-center gap-2 font-medium text-slate-900">
                    <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${!j.enabled ? "bg-amber-500" : j.last_status === "failed" ? "bg-red-500" : j.last_run_at ? "bg-emerald-500" : "bg-slate-300"}`} />
                    {j.label}
                  </div>
                  <div className="pl-4 text-xs text-slate-500">{j.description}</div>
                  {j.last_status === "failed" && j.last_error && <div className="mt-1 text-xs text-red-700">{firstLine(j.last_error)}</div>}
                </Td>
                <Td className="max-w-[14rem] text-xs">
                  {j.enabled ? <Badge tone="green">On</Badge> : <Badge tone="amber">Paused</Badge>}
                  <div className="mt-1 text-slate-500">{j.trigger}</div>
                </Td>
                <Td className="whitespace-nowrap text-xs">
                  {j.last_run_at ? <>
                    <div>{fmtDateTime(j.last_run_at, { timeStyle: "medium" })}</div>
                    <div className="mt-0.5 flex items-center gap-1"><StatusBadge status={j.last_status === "failed" ? "failed" : "completed"} label={j.last_status ?? "ok"} />
                      {j.last_processed != null && <span className="text-slate-500">{j.last_processed} processed</span>}</div>
                  </> : <span className="text-slate-400">Never</span>}
                </Td>
                <Td className="whitespace-nowrap text-xs">
                  {j.pending_request ? <Badge tone="blue">Manual run queued</Badge> : j.next_expected_run ? fmtDateTime(j.next_expected_run, { timeStyle: "medium" }) : <span className="text-slate-400">{j.enabled ? "Waiting for worker" : "Paused"}</span>}
                </Td>
                <Td className="whitespace-nowrap text-xs tabular-nums">
                  <div>{j.runs_24h} logged run(s) · {j.processed_24h} processed</div>
                  {j.failures_24h > 0 && <div className="text-red-700">{j.failures_24h} failure(s)</div>}
                  {j.retry.supported && !!j.retry.pending && <div className="text-amber-700">{j.retry.pending} × {j.retry.label?.toLowerCase()}</div>}
                </Td>
                <Td className="whitespace-nowrap text-right">
                  {canRun && <>
                    <Button size="sm" variant="ghost" disabled={!!j.pending_request} loading={run.isPending && run.variables === j.name} onClick={() => run.mutate(j.name)}><Play className="h-3.5 w-3.5" /> Run now</Button>
                    {j.retry.supported && (
                      <ConfirmButton variant="ghost" title={`Retry: ${j.retry.label}`} confirmLabel="Retry"
                        message={j.name === "run_schedules" ? "Unique-paper allocation is attempted again now for every session that is short of papers." : "Failed items are queued again and a run of this job is queued for the worker."}
                        onConfirm={() => retry.mutateAsync(j.name)}><RotateCcw className="h-3.5 w-3.5" /> Retry</ConfirmButton>
                    )}
                    <ConfirmButton variant="ghost" title={j.enabled ? `Pause ${j.label}` : `Resume ${j.label}`} confirmLabel={j.enabled ? "Pause" : "Resume"}
                      message={j.enabled ? "The worker stops running this job on its schedule until resumed. Manual runs still work. Pausing publication, expiry or evaluation delays exams for employees." : "The job runs on its schedule again."}
                      onConfirm={() => toggle.mutateAsync({ name: j.name, enabled: !j.enabled })}>{j.enabled ? "Pause" : "Resume"}</ConfirmButton>
                  </>}
                </Td>
              </tr>
            ))}</Fragment>)}
          </TBody>
        </Table>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <div className="xl:col-span-2"><History jobs={jobs} /></div>
        <Attention />
      </div>
    </div>
  );
}
