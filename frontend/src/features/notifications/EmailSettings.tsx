import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { CheckCircle2, FileText, Mail, SearchX, XCircle } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, Checkbox, ConfirmButton, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select,
  StatusBadge, Table, TBody, Tabs, TabsContent, TabsList, TabsTrigger, Td, Textarea, Th, THead,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { fmtDateTime, titleCase } from "@/utils";
import { InlineError } from "@/components/shared/organization";

export default function Email() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "smtp";
  return (
    <div>
      <PageHeader title="E-mail" description="Outgoing mail server, message templates and the delivery queue." />
      <Tabs value={tab} onValueChange={(v) => setParams(v === "smtp" ? {} : { tab: v }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="smtp">SMTP</TabsTrigger>
          <TabsTrigger value="templates">Templates</TabsTrigger>
          <TabsTrigger value="queue">Queue & delivery</TabsTrigger>
        </TabsList>
        <TabsContent value="smtp"><SmtpTab /></TabsContent>
        <TabsContent value="templates"><TemplatesTab /></TabsContent>
        <TabsContent value="queue"><QueueTab /></TabsContent>
      </Tabs>
    </div>
  );
}

// ---------------------------------------------------------------- SMTP

type Result = { ok: boolean; error?: string } | null;

function ResultLine({ r }: { r: Result }) {
  if (!r) return null;
  return r.ok ? (
    <div className="mt-3 flex items-center gap-2 rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800"><CheckCircle2 className="h-4 w-4" /> Success</div>
  ) : (
    <div className="mt-3 flex items-start gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"><XCircle className="mt-0.5 h-4 w-4 shrink-0" /><span className="break-all">{r.error || "Failed"}</span></div>
  );
}

function SmtpTab() {
  const q = useQuery({ queryKey: ["email-settings"], queryFn: () => get("/email/settings") });
  const init = (s: any) => ({
    host: s?.host ?? "", port: String(s?.port ?? 587), username: s?.username ?? "", password: "",
    sender_email: s?.sender_email ?? "", sender_name: s?.sender_name ?? "TALVO", encryption: s?.encryption ?? "starttls",
    is_enabled: s ? !!s.is_enabled : true,
  });
  const [f, setF] = useState(() => init(null));
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [conn, setConn] = useState<Result>(null);
  const [sendRes, setSendRes] = useState<Result>(null);
  const [to, setTo] = useState("");
  useEffect(() => { if (q.isSuccess) setF(init(q.data)); }, [q.isSuccess, q.data]);
  const set = (p: Partial<ReturnType<typeof init>>) => setF((x) => ({ ...x, ...p }));
  const save = useAction((b: any) => put("/email/settings", b), { success: "SMTP settings saved", invalidate: [["email-settings"]] });
  const test = useAction(() => post<{ ok: boolean; error?: string }>("/email/test-connection"), { onSuccess: setConn });
  const send = useAction((b: any) => post<{ ok: boolean; error?: string }>("/email/test-send", b), { onSuccess: setSendRes });

  const submit = () => {
    const e: Record<string, string> = {};
    const port = Number(f.port);
    if (!f.host.trim()) e.host = "Host is required";
    if (!Number.isInteger(port) || port < 1 || port > 65535) e.port = "Port must be 1–65535";
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.sender_email.trim())) e.sender_email = "Enter a valid sender address";
    setErrs(e);
    if (Object.keys(e).length) return;
    save.mutate({
      host: f.host.trim(), port, username: f.username.trim() || null, password: f.password || null,
      sender_email: f.sender_email.trim(), sender_name: f.sender_name.trim() || "TALVO", encryption: f.encryption, is_enabled: f.is_enabled,
    }, { onSuccess: () => set({ password: "" }) });
  };

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const saved = !!q.data;
  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader title="Mail server" description={saved ? `Last updated ${fmtDateTime(q.data.updated_at)}` : "Not configured yet. Notifications stay queued until SMTP is configured."}
          actions={saved && <Badge tone={q.data.is_enabled ? "green" : "slate"}>{q.data.is_enabled ? "Enabled" : "Disabled"}</Badge>} />
        <div className="grid grid-cols-1 gap-4 p-5 sm:grid-cols-2">
          <Field label="Host *" error={errs.host}><Input value={f.host} onChange={(e) => set({ host: e.target.value })} placeholder="smtp.example.com" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Port *" error={errs.port}><Input type="number" value={f.port} onChange={(e) => set({ port: e.target.value })} /></Field>
            <Field label="Encryption">
              <Select value={f.encryption} onChange={(e) => set({ encryption: e.target.value })}>
                <option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">None</option>
              </Select>
            </Field>
          </div>
          <Field label="Username"><Input value={f.username} onChange={(e) => set({ username: e.target.value })} autoComplete="off" /></Field>
          <Field label="Password" hint={q.data?.has_password ? "A password is stored. Leave blank to keep it." : "Leave blank if the server does not need one."}>
            <Input type="password" value={f.password} onChange={(e) => set({ password: e.target.value })} autoComplete="new-password"
              placeholder={q.data?.has_password ? "••••••••" : ""} />
          </Field>
          <Field label="Sender e-mail *" error={errs.sender_email}><Input type="email" value={f.sender_email} onChange={(e) => set({ sender_email: e.target.value })} /></Field>
          <Field label="Sender name"><Input value={f.sender_name} onChange={(e) => set({ sender_name: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Checkbox label="Enable outgoing e-mail" checked={f.is_enabled} onChange={(v) => set({ is_enabled: v })} /></div>
        </div>
        <div className="flex justify-end border-t border-slate-100 px-5 py-3"><Button onClick={submit} loading={save.isPending}>Save settings</Button></div>
      </Card>
      <div className="space-y-5">
        <Card>
          <CardHeader title="Test connection" description="Connects and authenticates using the saved settings." />
          <div className="p-5">
            <Button variant="secondary" disabled={!saved} loading={test.isPending} onClick={() => { setConn(null); test.mutate(undefined); }}>Test connection</Button>
            {!saved && <p className="mt-2 text-xs text-slate-500">Save settings first.</p>}
            <ResultLine r={conn} />
          </div>
        </Card>
        <Card>
          <CardHeader title="Send test e-mail" description="Sends a short message immediately." />
          <div className="space-y-3 p-5">
            <Field label="Recipient"><Input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="you@example.com" /></Field>
            <Button variant="secondary" disabled={!saved || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to.trim())} loading={send.isPending}
              onClick={() => { setSendRes(null); send.mutate({ to: to.trim() }); }}>Send test e-mail</Button>
            <ResultLine r={sendRes} />
          </div>
        </Card>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- templates

function TemplatesTab() {
  const q = useQuery({ queryKey: ["email-templates"], queryFn: () => get<any[]>("/email/templates") });
  const [edit, setEdit] = useState<any | null>(null);
  return (
    <Card>
      <CardHeader title="Templates" description="Use {{variable}} placeholders. Only the variables listed for each template are allowed." />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.length ? (
        <EmptyState icon={<FileText />} title="No templates" />
      ) : (
        <Table>
          <THead><Th>Template</Th><Th>Subject</Th><Th>Variables</Th><Th>Updated</Th><Th /></THead>
          <TBody>
            {q.data.map((t) => (
              <tr key={t.id}>
                <Td><div className="font-medium text-slate-900">{t.name}</div><div className="font-mono text-[11px] text-slate-500">{t.code}</div></Td>
                <Td className="max-w-sm truncate">{t.subject}</Td>
                <Td><div className="flex max-w-xs flex-wrap gap-1">{(t.variables ?? []).map((v: string) => <code key={v} className="rounded bg-slate-100 px-1 text-[11px]">{v}</code>)}</div></Td>
                <Td className="whitespace-nowrap text-xs">{fmtDateTime(t.updated_at)}</Td>
                <Td><Button size="sm" variant="ghost" onClick={() => setEdit(t)}>Edit</Button></Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
      <TemplateDialog tpl={edit} onClose={() => setEdit(null)} />
    </Card>
  );
}

function TemplateDialog({ tpl, onClose }: { tpl: any | null; onClose: () => void }) {
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setSubject(tpl?.subject ?? ""); setBody(tpl?.body ?? ""); setErr(null); }, [tpl]);
  const save = useAction((b: any) => put(`/email/templates/${tpl?.id}`, b), { success: "Template saved", invalidate: [["email-templates"]], onSuccess: onClose });
  const allowed = [...new Set<string>([...(tpl?.variables ?? []), "name"])];
  const used = [...new Set([...(subject + body).matchAll(/{{\s*(\w+)\s*}}/g)].map((m) => m[1]))];
  const unknown = used.filter((v) => !allowed.includes(v));
  return (
    <Dialog open={!!tpl} onOpenChange={(o) => !o && onClose()} title={`Edit template · ${tpl?.name ?? ""}`} wide
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button loading={save.isPending} onClick={() => {
          if (!subject.trim() || !body.trim()) return setErr("Subject and body are required");
          setErr(null); save.mutate({ subject, body });
        }}>Save template</Button></>}>
      <div className="space-y-4">
        <div>
          <div className="label">Allowed variables</div>
          <div className="flex flex-wrap gap-1.5">
            {allowed.map((v) => (
              <button key={v} type="button" className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[11px] text-slate-700 hover:border-accent-500"
                onClick={() => setBody((b) => `${b}{{${v}}}`)} title="Append to body">{`{{${v}}}`}</button>
            ))}
          </div>
        </div>
        <Field label="Subject *"><Input value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>
        <Field label="Body *"><Textarea rows={12} className="font-mono text-xs" value={body} onChange={(e) => setBody(e.target.value)} /></Field>
        {unknown.length > 0 && <p className="text-xs text-amber-700">Not allowed in this template: {unknown.map((v) => `{{${v}}}`).join(", ")}</p>}
        {err && <InlineError error={err} />}
        <InlineError error={save.error} />
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------- queue

const JOB_STATUSES = ["queued", "sent", "failed", "cancelled"];
const JOB_FILTERS = ["status", "q", "template", "start", "end"];
const JOB_SORT = "-created";

function QueueTab() {
  const lp = useListParams();
  const [term, setTerm] = useSearchParam(lp);
  const [logsFor, setLogsFor] = useState<any | null>(null);
  const status = lp.get("status");
  const params = {
    status, q: lp.get("q"), template: lp.get("template"), start: lp.get("start"), end: lp.get("end"), sort: lp.get("sort"),
    page: lp.page, page_size: lp.pageSize,
  };
  const q = useQuery({
    queryKey: ["email-jobs", params],
    queryFn: () => get<Page<any> & { counts: Record<string, number> }>(`/email/jobs${qs(params)}`),
    placeholderData: keepPreviousData,
  });
  const templates = useQuery({ queryKey: ["email-templates"], queryFn: () => get<any[]>("/email/templates") });
  const retry = useAction((id: number) => post(`/email/jobs/${id}/retry`), { success: "Job re-queued", invalidate: [["email-jobs"]] });
  const counts: Record<string, number> = q.data?.counts ?? {};
  const filtered = hasFilters(lp, JOB_FILTERS);
  const clear = () => { setTerm(""); clearFilters(lp, JOB_FILTERS); };
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by status">
        <FilterChip active={!status} onClick={() => lp.set({ status: "" })} label="All" count={Object.values(counts).reduce((a, b) => a + b, 0)} />
        {JOB_STATUSES.map((s) => <FilterChip key={s} active={status === s} onClick={() => lp.set({ status: s })} label={titleCase(s)} count={counts[s] ?? 0} />)}
      </div>
      <Card>
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Recipient" className="lg:col-span-2"><Input type="search" placeholder="Search e-mail address" value={term} onChange={(e) => setTerm(e.target.value)} /></Field>
          <Field label="Template">
            <Select value={params.template} onChange={(e) => lp.set({ template: e.target.value })}>
              <option value="">All templates</option>
              {(templates.data ?? []).map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}
              {params.template && !(templates.data ?? []).some((t) => t.code === params.template) && <option value={params.template}>{params.template}</option>}
            </Select>
          </Field>
          <Field label="Created from"><Input type="date" value={params.start} max={params.end || undefined} onChange={(e) => lp.set({ start: e.target.value })} /></Field>
          <Field label="Created to"><Input type="date" value={params.end} min={params.start || undefined} onChange={(e) => lp.set({ end: e.target.value })} /></Field>
        </div>
        {filtered && (
          <div className="flex justify-end border-b border-slate-100 px-4 py-2">
            <Button size="sm" variant="ghost" onClick={clear}>Clear filters</Button>
          </div>
        )}
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.items?.length ? (
          filtered ? (
            <EmptyState icon={<SearchX />} title="No results match these filters" action={<Button size="sm" variant="secondary" onClick={clear}>Clear filters</Button>} />
          ) : (
            <EmptyState icon={<Mail />} title="The queue is empty" description="Notification e-mails appear here as they are scheduled." />
          )
        ) : (
          <div className={q.isPlaceholderData ? "opacity-60" : undefined}>
            <Table>
              <THead>
                <Th>ID</Th>
                <SortTh lp={lp} k="template" defaultSort={JOB_SORT}>Template</SortTh>
                <SortTh lp={lp} k="to" defaultSort={JOB_SORT}>Recipient</SortTh>
                <SortTh lp={lp} k="status" defaultSort={JOB_SORT}>Status</SortTh>
                <SortTh lp={lp} k="attempts" defaultSort={JOB_SORT} className="text-right">Attempts</SortTh>
                <SortTh lp={lp} k="created" defaultSort={JOB_SORT} defaultDesc>Created</SortTh>
                <SortTh lp={lp} k="send_after" defaultSort={JOB_SORT} defaultDesc>Send after</SortTh>
                <SortTh lp={lp} k="sent" defaultSort={JOB_SORT} defaultDesc>Sent</SortTh>
                <Th>Last error</Th>
                <Th><span className="sr-only">Actions</span></Th>
              </THead>
              <TBody>
                {q.data.items.map((j: any) => (
                  <tr key={j.id}>
                    <Td className="tabular-nums text-xs text-slate-500">#{j.id}</Td>
                    <Td className="font-mono text-xs">{j.template_code}</Td>
                    <Td>{j.to_email}</Td>
                    <Td><StatusBadge status={j.status} /></Td>
                    <Td className="text-right tabular-nums">{j.attempts}/{j.max_attempts}</Td>
                    <Td className="whitespace-nowrap text-xs">{fmtDateTime(j.created_at)}</Td>
                    <Td className="whitespace-nowrap text-xs">{fmtDateTime(j.send_after)}</Td>
                    <Td className="whitespace-nowrap text-xs">{fmtDateTime(j.sent_at)}</Td>
                    <Td className="max-w-xs truncate text-xs text-red-700" title={j.last_error ?? undefined}>{j.last_error ?? <span className="text-slate-400">—</span>}</Td>
                    <Td>
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="ghost" onClick={() => setLogsFor(j)}>Logs</Button>
                        {j.status === "failed" && (
                          <ConfirmButton title="Retry this e-mail?" confirmLabel="Retry" message={`Job #${j.id} to ${j.to_email} will be queued for up to three more attempts.`}
                            onConfirm={() => retry.mutateAsync(j.id)}>Retry</ConfirmButton>
                        )}
                      </div>
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </div>
        )}
        {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="e-mails" />}
      </Card>
      <LogsDialog job={logsFor} onClose={() => setLogsFor(null)} />
    </div>
  );
}

function FilterChip({ active, onClick, label, count }: { active: boolean; onClick: () => void; label: string; count: number }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active}
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium ${active ? "border-accent-600 bg-accent-600 text-white" : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"}`}>
      {label}<span className={`tabular-nums ${active ? "text-accent-100" : "text-slate-500"}`}>{count}</span>
    </button>
  );
}

function LogsDialog({ job, onClose }: { job: any | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["email-job-logs", job?.id], enabled: !!job, queryFn: () => get<any[]>(`/email/jobs/${job.id}/logs`) });
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Delivery log · job #${job?.id ?? ""}`} description={job ? `${job.template_code} → ${job.to_email}` : undefined} wide>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !q.data?.length ? (
        <EmptyState icon={<Mail />} title="No delivery attempts yet" />
      ) : (
        <Table>
          <THead><Th>Attempt</Th><Th>Time</Th><Th>Result</Th><Th>Error</Th></THead>
          <TBody>
            {q.data.map((l) => (
              <tr key={l.id}>
                <Td className="tabular-nums">{l.attempt_no}</Td>
                <Td className="whitespace-nowrap text-xs">{fmtDateTime(l.at, { timeStyle: "medium" })}</Td>
                <Td>{l.success ? <Badge tone="green">Delivered</Badge> : <Badge tone="red">Failed</Badge>}</Td>
                <Td className="break-all text-xs text-red-700">{l.error ?? ""}</Td>
              </tr>
            ))}
          </TBody>
        </Table>
      )}
    </Dialog>
  );
}
