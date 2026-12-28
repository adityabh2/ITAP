/** Assessment automation: rules on one side, what TALVO prepared from them on the other. Backend: /assessment-automation/*. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Plus, Repeat, Users } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ConfirmButton, EmptyState, ErrorBox, Loading, PageHeader, Table, TBody, Td, Th, THead } from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { del, get, post } from "@/services/api-client";
import { cn, fmtDateTime } from "@/utils";
import { RUN, whenText, type Overview, type Rule, type Run } from "./model";
import { RuleDialog } from "./RuleDialog";
import { DateStrip } from "./UpcomingDates";
import { RunDialog } from "./RunDialog";

const VIEWS = [["prepared", "Prepared for you"], ["rules", "Rules"], ["history", "History"]] as const;

function Runs({ group, onOpen, onRules }: { group: "waiting" | "done"; onOpen: (id: number) => void; onRules: () => void }) {
  const q = useQuery({ queryKey: ["assessment-automation", "runs", group], queryFn: () => get<Run[]>(`/assessment-automation/runs?group=${group}`), refetchInterval: 15_000 });
  if (q.isLoading) return <Loading />;
  if (q.error) return <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div>;
  if (!q.data?.length) return <EmptyState icon={<CalendarClock />} title={group === "waiting" ? "Nothing is waiting for you" : "No examinations from rules yet"}
    description={group === "waiting" ? "When a rule is due, the examination appears here with its people and skills, ready to approve." : undefined} action={<Button variant="secondary" onClick={onRules}>See the rules</Button>} />;
  return (
    <Table>
      <THead><Th>Examination</Th><Th>Opens</Th><Th>People</Th><Th>Status</Th><Th /></THead>
      <TBody>{q.data.map((r) => (
        <tr key={r.id}>
          <Td className="max-w-md"><span className="font-medium text-slate-900">{r.rule}</span>{r.message && <span className="mt-0.5 block text-xs text-slate-600">{r.message}</span>}</Td>
          <Td className="whitespace-nowrap">{fmtDateTime(r.opens_at)}</Td><Td className="tabular-nums">{r.included}</Td>
          <Td><Badge tone={RUN[r.status].tone}>{RUN[r.status].label}</Badge>{r.decided_by && <span className="mt-0.5 block text-xs text-slate-500">by {r.decided_by}</span>}</Td>
          <Td className="text-right"><Button size="sm" variant={r.status === "needs_approval" ? "primary" : "secondary"} onClick={() => onOpen(r.id)}>{r.status === "needs_approval" ? "Review" : "Open"}</Button></Td>
        </tr>
      ))}</TBody>
    </Table>
  );
}

function Rules({ manage, onEdit }: { manage: boolean; onEdit: (r: Rule | "new") => void }) {
  const q = useQuery({ queryKey: ["assessment-automation", "rules"], queryFn: () => get<Rule[]>("/assessment-automation/rules") });
  const inv = { invalidate: [["assessment-automation"]] };
  const toggle = useAction((r: Rule) => post(`/assessment-automation/rules/${r.id}/active`, { is_active: !r.is_active }), inv);
  const skip = useAction(({ id, day, skipped }: { id: number; day: string; skipped: boolean }) => post(`/assessment-automation/rules/${id}/skip`, { day, skipped }), { ...inv, success: "Saved" });
  const remove = useAction((id: number) => del(`/assessment-automation/rules/${id}`), { ...inv, success: "Rule deleted" });
  if (q.isLoading) return <Loading />;
  if (q.error) return <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div>;
  if (!q.data?.length) return <EmptyState icon={<Repeat />} title="No rules yet" description="A rule prepares an examination every week, every two weeks, every month, or for each new employee." action={manage && <Button onClick={() => onEdit("new")}><Plus className="h-4 w-4" /> New rule</Button>} />;
  return (
    <ul className="divide-y divide-slate-100">
      {q.data.map((r) => (
        <li key={r.id} className="flex flex-wrap items-start gap-x-6 gap-y-3 px-5 py-4">
          <div className="min-w-[16rem] flex-1">
            <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-semibold text-slate-900">{r.name}</span>{!r.is_active && <Badge tone="slate">Paused</Badge>}{r.finished && <Badge tone="slate">Finished</Badge>}{!r.needs_approval && <Badge tone="blue">Publishes by itself</Badge>}</div>
            <p className="mt-0.5 text-sm text-slate-600">{whenText(r.trigger, r.config)}</p>
            <p className="mt-1.5 flex items-start gap-1.5 text-xs text-slate-500"><Users aria-hidden className="mt-px h-3.5 w-3.5 shrink-0" />{r.audience} ({r.people}). {r.skills.length ? r.skills.join(", ") : "Each person's own skills"}</p>
            {r.waiting_for_profile > 0 && <p className="mt-1 text-xs text-amber-700">{r.waiting_for_profile} new {r.waiting_for_profile === 1 ? "person has" : "people have"} no skills on their profile yet, so nothing is prepared for them.</p>}
            {!!r.upcoming?.length && r.is_active && <div className="mt-3"><DateStrip items={r.upcoming} busy={skip.isPending} onSkip={manage ? (o) => skip.mutate({ id: r.id, day: o.day, skipped: !o.skipped }) : undefined} />{manage && <p className="mt-1.5 text-xs text-slate-500">Click a date to skip it.</p>}</div>}
          </div>
          <div className="w-56 text-xs text-slate-600">{r.next_opens_at && <><div>Next: {fmtDateTime(r.next_opens_at)}</div><div className="text-slate-500">{r.next_prepared_at && new Date(r.next_prepared_at).getTime() > Date.now() ? `Will be prepared ${fmtDateTime(r.next_prepared_at)}` : "Is prepared within a few minutes"}</div></>}
            {r.last_run && <div className="mt-1 text-slate-500">Last: {RUN[r.last_run.status].label.toLowerCase()}</div>}</div>
          {manage && <div className="flex items-center gap-1">
            <Button size="sm" variant="secondary" onClick={() => onEdit(r)}>Edit</Button>
            <Button size="sm" variant="ghost" loading={toggle.isPending && toggle.variables?.id === r.id} onClick={() => toggle.mutate(r)}>{r.is_active ? "Pause" : "Resume"}</Button>
            <ConfirmButton variant="ghost" title={`Delete “${r.name}”?`} confirmLabel="Delete" message="Nothing more is prepared from this rule. Examinations already published stay as they are." onConfirm={() => remove.mutateAsync(r.id)}>Delete</ConfirmButton>
          </div>}
        </li>
      ))}
    </ul>
  );
}

export default function AssessmentAutomation() {
  const { can } = useAuth();
  const manage = can("assessments.manage");
  const [sp, setSp] = useSearchParams();
  const [editing, setEditing] = useState<Rule | "new" | null>(null);
  const o = useQuery({ queryKey: ["assessment-automation", "overview"], queryFn: () => get<Overview>("/assessment-automation/overview"), refetchInterval: 15_000 });
  const waiting = (o.data?.needs_approval ?? 0) + (o.data?.short ?? 0);
  const view = VIEWS.find(([k]) => k === sp.get("view"))?.[0] ?? (o.data && !o.data.rules ? "rules" : "prepared");
  const run = Number(sp.get("run")) || null;
  const go = (p: Record<string, string>) => setSp(p, { replace: true });
  const count: Record<string, number | undefined> = { prepared: waiting, rules: o.data?.rules };
  return (
    <div className="space-y-4">
      <PageHeader title="Assessment Automation" description="Rules prepare examinations on time. You decide what is published."
        actions={manage && <Button onClick={() => setEditing("new")}><Plus className="h-4 w-4" /> New rule</Button>} />
      <Card>
        <div className="flex gap-1 overflow-x-auto overflow-y-hidden border-b border-slate-100 px-3 pt-2" role="group" aria-label="View">
          {VIEWS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={view === k} onClick={() => go({ view: k })}
              className={cn("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors", view === k ? "border-accent-600 text-slate-900" : "border-transparent text-slate-500 hover:text-slate-800")}>
              {label}{count[k] !== undefined && <span className="ml-1.5 tabular-nums text-slate-500">{count[k]}</span>}</button>
          ))}
        </div>
        {view === "rules" ? <Rules manage={manage} onEdit={setEditing} /> : <Runs key={view} group={view === "prepared" ? "waiting" : "done"} onRules={() => go({ view: "rules" })} onOpen={(id) => go({ view, run: String(id) })} />}
      </Card>
      {editing && <RuleDialog rule={editing} onClose={() => setEditing(null)} />}
      {run && <RunDialog id={run} onClose={() => go({ view })} />}
    </div>
  );
}
