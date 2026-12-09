/**
 * Paper allocation: every employee in a "unique papers" assessment session gets questions nobody
 * else in that session sees. The backend checks pool capacity, allocates all papers in one
 * transaction, verifies zero overlap and supports block-and-replace before a paper is started.
 */
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Copy, Eye, Layers, Lock, Repeat, Shuffle, Sparkles, Unlock, Users, XCircle } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BarList, Donut } from "@/components/charts";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Loading, PageHeader, Select, StatCard, StatGrid,
  StatusBadge, Table, TBody, Td, Th, THead,
} from "@/components/ui";
import { ApiError, del, get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { cn, fmtDateTime } from "@/utils";

type Capacity = {
  mode: string; employees: number; per_paper: number; attempts_reserved: number; required: number; eligible: number; ok: boolean;
  rows: { label: string; need: number; have: number }[]; max_employees: number; suggestions: string[];
};
type Report = {
  capacity: Capacity;
  verification: { ok: boolean; checks: { label: string; ok: boolean }[] } | null;
  papers: { user_id: number; name: string; department?: string | null; employee_code?: string | null; attempt_no: number; question_count: number; unique_count: number; allocated_at: string; replacements: number; started: boolean }[];
  replacements: { user_id: number; name: string; old_question_id: number; new_question_id: number; reason: string; at: string }[];
};

const REASONS = ["Duplicate question", "Similar question", "Incorrect answer", "Ambiguous wording", "Incorrect difficulty", "Outdated information", "Poor question quality", "Other"];

export default function Allocation() {
  const { can } = useAuth();
  const canManage = can("assessments.manage");
  const inst = useQuery({ queryKey: ["instances", "all"], queryFn: () => get<any[]>("/instances") });
  const [iid, setIid] = useState<string>("");

  // Unique-paper sessions first, upcoming before past.
  const options = useMemo(() => {
    const now = Date.now();
    return [...(inst.data ?? [])]
      .filter((i) => i.status !== "cancelled")
      .sort((a, b) => {
        const ua = a.paper_mode === "unique" ? 0 : 1, ub = b.paper_mode === "unique" ? 0 : 1;
        if (ua !== ub) return ua - ub;
        const fa = new Date(a.closes_at).getTime() >= now ? 0 : 1, fb = new Date(b.closes_at).getTime() >= now ? 0 : 1;
        if (fa !== fb) return fa - fb;
        return fa === 0 ? a.opens_at.localeCompare(b.opens_at) : b.opens_at.localeCompare(a.opens_at);
      });
  }, [inst.data]);
  useEffect(() => { if (!iid && options.length) setIid(String(options[0].id)); }, [options, iid]);
  const current = options.find((o) => String(o.id) === iid);

  return (
    <div>
      <PageHeader title="Paper allocation"
        description="Give every employee in a session a paper that shares no question with anyone else's. Capacity is checked first and nothing is ever reused silently." />
      <Card className="mb-5 px-4 py-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Assessment session" className="min-w-[280px] flex-1">
            <Select value={iid} onChange={(e) => setIid(e.target.value)}>
              {!options.length && <option value="">No sessions yet</option>}
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.paper_mode === "unique" ? "◆ " : ""}{o.assessment_name} · {fmtDateTime(o.opens_at)} · {o.assigned} assigned
                </option>
              ))}
            </Select>
          </Field>
          {current && (
            <div className="flex flex-wrap items-center gap-2 pb-1.5">
              <Badge tone={current.paper_mode === "unique" ? "navy" : "slate"}>{current.paper_mode === "unique" ? "Unique papers" : "Shared paper"}</Badge>
              <StatusBadge status={current.open_now ? "open" : current.status} />
              <Link to={`/admin/instances/${current.id}`} className="text-xs font-semibold text-accent-700 hover:underline">Open session</Link>
            </div>
          )}
        </div>
      </Card>
      {inst.isLoading ? <Loading /> : inst.error ? <ErrorBox error={inst.error} /> : !current ? (
        <Card><EmptyState icon={<Shuffle className="h-6 w-6" />} title="No assessment sessions yet"
          description="Create an assessment, set Paper mode to “Unique papers” in its settings, publish and schedule it. Sessions appear here." /></Card>
      ) : current.paper_mode !== "unique" ? (
        <Card><EmptyState icon={<Users className="h-6 w-6" />} title="This session uses one shared paper"
          description="Everyone gets questions from the same blueprint, so papers may overlap. To deal separate papers, edit the assessment, set Paper mode to “Unique papers” and publish a new version."
          action={<Button asChild variant="secondary"><Link to={`/admin/assessments/${current.assessment_id}`}>Edit assessment</Link></Button>} /></Card>
      ) : (
        <InstanceAllocation iid={current.id} canManage={canManage} />
      )}
      {can("questions.manage") && <QuestionHealth />}
    </div>
  );
}

function InstanceAllocation({ iid, canManage }: { iid: number; canManage: boolean }) {
  const key = ["allocation", iid];
  const q = useQuery({ queryKey: key, queryFn: () => get<Report>(`/instances/${iid}/allocation`) });
  const [shortage, setShortage] = useState<Capacity | null>(null);
  const [view, setView] = useState<Report["papers"][number] | null>(null);
  const allocate = useAction(() => post<Report>(`/instances/${iid}/allocation`), {
    success: (r) => `${r.papers.length} papers allocated and verified`, invalidate: [key],
  });
  const release = useAction(() => del<Report>(`/instances/${iid}/allocation`), { success: "Unstarted papers released", invalidate: [key] });

  useEffect(() => {
    const e = allocate.error;
    if (e instanceof ApiError && e.status === 409 && (e.detail as any)?.capacity) setShortage((e.detail as any).capacity);
  }, [allocate.error]);

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data!;
  const c = r.capacity;
  const allocated = r.papers.reduce((s, p) => s + p.question_count, 0);
  const started = r.papers.filter((p) => p.started).length;
  const step = r.papers.length ? (r.verification?.ok ? 3 : 2) : c.ok ? 1 : 0;
  // Capacity only counts people still without a paper; once everyone has one, "needed" is 0.
  const allDealt = r.papers.length > 0 && c.required === 0;

  return (
    <div className="space-y-5">
      <Steps current={step} />
      {allDealt ? (
        <Banner tone="ok" title={`All ${r.papers.length} papers are dealt.`}>
          {allocated} questions are reserved across them, none shared. {c.eligible} eligible questions remain free for retakes and late joiners.
        </Banner>
      ) : c.ok ? (
        <Banner tone="ok" title="The question pool is large enough.">
          {c.required} unique questions needed ({c.employees} employees × {c.per_paper} per paper{c.attempts_reserved > 1 ? ` × ${c.attempts_reserved} attempts` : ""}), {c.eligible} eligible.
          The pool would support up to {c.max_employees} employees on this blueprint.
        </Banner>
      ) : (
        <Banner tone="bad" title="Cannot allocate: the pool is short.">
          Needs {c.required}, has {c.eligible} eligible. {c.rows.filter((x) => x.have < x.need).map((x) => `${x.label} short by ${x.need - x.have}`).join(" · ")}.
          {c.suggestions.length > 0 && <ul className="mt-1.5 list-disc pl-5">{c.suggestions.map((s) => <li key={s}>{s}</li>)}</ul>}
        </Banner>
      )}

      <StatGrid>
        <StatCard icon={<Users />} label="Employees assigned" value={c.employees} hint={`${c.per_paper} questions each`} />
        <StatCard icon={<Layers />} label={allDealt ? "Still to allocate" : "Unique questions required"} value={c.required} hint={allDealt ? "Everyone has a paper" : undefined} />
        <StatCard icon={<Sparkles />} label="Eligible in pool" value={c.eligible} tone={c.ok ? "good" : "bad"} />
        <StatCard icon={<Lock />} label="Reserved now" value={allocated} hint={`${r.papers.length} papers · ${started} started`} />
      </StatGrid>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader title={allDealt ? "Spare questions by blueprint rule" : "Capacity by blueprint rule"} description={allDealt ? "Unreserved eligible questions left for retakes and late joiners." : "Eligible questions against what this group needs. Blocked, draft, duplicate and recently seen questions are not counted."} />
          <div className="p-5">
            {c.rows.length === 0 && <p className="text-sm text-slate-500">Everyone in this session has a paper, so there is nothing left to plan. Retakes and late joiners are planned when they happen.</p>}
            <BarList items={c.rows.map((x) => ({
              label: x.label, value: x.have, hint: allDealt ? "free" : `/ ${x.need}`, tone: x.have < x.need ? "bad" : x.have < x.need * 1.2 ? "warn" : "good",
            }))} max={Math.max(1, ...c.rows.map((x) => Math.max(x.have, x.need)))} />
          </div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Pool usage" description="Where the eligible questions stand" />
          <div className="p-5">
            <Donut centerLabel="questions" data={[
              { label: "Reserved", value: allocated },
              { label: "Free and eligible", value: Math.max(0, c.eligible) },
            ]} />
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader title="Zero-overlap proof" description="Re-run by the server after every change" />
          <div className="p-5">
            {r.verification ? (
              <ul className="stagger space-y-2.5">
                {r.verification.checks.map((x) => (
                  <li key={x.label} className="flex items-start gap-2.5 text-sm">
                    {x.ok ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" /> : <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />}
                    <span className="text-slate-700">{x.label}</span>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-500">Allocate papers to run the proof.</p>}
            {canManage && (
              <div className="mt-5 flex flex-wrap gap-2">
                <Button onClick={() => { setShortage(null); allocate.mutate(undefined); }} loading={allocate.isPending} disabled={(!c.ok && !r.papers.length) || allDealt}>
                  <Shuffle className="h-4 w-4" /> {r.papers.length ? "Allocate missing papers" : "Generate unique papers"}
                </Button>
                {r.papers.some((p) => !p.started) && (
                  <ConfirmButton variant="secondary" size="md" title="Release unstarted papers?"
                    message="Questions reserved for employees who have not started yet go back to the pool. Started papers are kept."
                    confirmLabel="Release" onConfirm={() => release.mutateAsync(undefined)}>
                    <Unlock className="h-4 w-4" /> Release
                  </ConfirmButton>
                )}
              </div>
            )}
            <p className="mt-3 text-xs text-slate-500">Papers are also allocated automatically when the session's assignments are created, and on demand for retakes and late joiners.</p>
          </div>
        </Card>
        <Card className="lg:col-span-3">
          <CardHeader title="Employee papers" description="Answer keys are never shown here." />
          {r.papers.length ? (
            <Table>
              <THead><Th>Employee</Th><Th>Attempt</Th><Th className="text-right">Questions</Th><Th className="text-right">Unique</Th><Th>Status</Th><Th /></THead>
              <TBody>
                {r.papers.map((p) => (
                  <tr key={`${p.user_id}-${p.attempt_no}`}>
                    <Td>
                      <div className="font-medium text-slate-900">{p.name}</div>
                      <div className="text-xs text-slate-500">{[p.employee_code, p.department].filter(Boolean).join(" · ")}</div>
                    </Td>
                    <Td>#{p.attempt_no}</Td>
                    <Td className="text-right tabular-nums">{p.question_count}</Td>
                    <Td className={cn("text-right tabular-nums", p.unique_count !== p.question_count && "text-red-700")}>{p.unique_count}</Td>
                    <Td>
                      {p.started ? <Badge tone="blue">Started · locked</Badge> : <Badge tone="teal">Reserved</Badge>}
                      {p.replacements > 0 && <Badge tone="amber" className="ml-1">{p.replacements} swapped</Badge>}
                    </Td>
                    <Td className="text-right"><Button size="sm" variant="ghost" onClick={() => setView(p)}><Eye className="h-3.5 w-3.5" /> View</Button></Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          ) : <EmptyState title="No papers yet" description={c.ok ? "Generate unique papers to deal one to each employee." : "Fix the pool shortage first."} />}
        </Card>
      </div>

      {r.replacements.length > 0 && (
        <Card>
          <CardHeader title="Replacement history" />
          <ul className="divide-y divide-slate-100">
            {r.replacements.map((x, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2 px-5 py-2.5 text-sm">
                <Repeat className="h-4 w-4 text-amber-600" />
                <span className="font-medium text-slate-800">{x.name}</span>
                <span className="text-slate-500">Q-{x.old_question_id} → Q-{x.new_question_id}</span>
                <Badge tone="amber">{x.reason}</Badge>
                <span className="ml-auto text-xs text-slate-500">{fmtDateTime(x.at)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Dialog open={!!shortage} onOpenChange={(o) => !o && setShortage(null)} title="The question pool is too small"
        description="Nothing was allocated. Questions are never reused silently."
        footer={<Button variant="secondary" onClick={() => setShortage(null)}>Close</Button>}>
        {shortage && (
          <div className="space-y-3 text-sm">
            <p className="text-slate-700">Needs <b>{shortage.required}</b> unique questions, <b>{shortage.eligible}</b> are eligible.</p>
            <BarList items={shortage.rows.map((x) => ({ label: x.label, value: x.have, hint: `/ ${x.need}`, tone: x.have < x.need ? "bad" : "good" }))}
              max={Math.max(1, ...shortage.rows.map((x) => Math.max(x.have, x.need)))} />
            {shortage.suggestions.length > 0 && (
              <div className="rounded-xl bg-accent-50 p-3">
                <div className="mb-1 font-semibold text-slate-800">Ways to fix it</div>
                <ul className="list-disc space-y-0.5 pl-5 text-slate-700">{shortage.suggestions.map((s) => <li key={s}>{s}</li>)}</ul>
              </div>
            )}
          </div>
        )}
      </Dialog>
      {view && <PaperDialog iid={iid} paper={view} canManage={canManage} onClose={() => setView(null)} />}
    </div>
  );
}

function PaperDialog({ iid, paper, canManage, onClose }: { iid: number; paper: Report["papers"][number]; canManage: boolean; onClose: () => void }) {
  const key = ["allocation-paper", iid, paper.user_id, paper.attempt_no];
  const q = useQuery({ queryKey: key, queryFn: () => get<any[]>(`/instances/${iid}/allocation/papers/${paper.user_id}?attempt_no=${paper.attempt_no}`) });
  const [target, setTarget] = useState<any | null>(null);
  const [reason, setReason] = useState(REASONS[0]);
  const replace = useAction((v: { question_id: number; reason: string }) => post(`/instances/${iid}/allocation/replace`, v), {
    success: "Question blocked and a fresh one drawn into the paper", invalidate: [key, ["allocation", iid]], onSuccess: () => setTarget(null),
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} wide title={`${paper.name} · attempt ${paper.attempt_no}`}
      description={paper.started ? "This paper has been started, so it is locked. Blocking a question now only affects future papers." : "Block a faulty question to swap in an unused one from the same blueprint rule."}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <ol className="stagger space-y-2">
          {(q.data ?? []).map((x) => (
            <li key={x.question_id} className="flex items-start gap-3 rounded-xl border border-slate-100 p-3">
              <span className="font-display text-base font-extrabold text-slate-400">{x.position}</span>
              <div className="min-w-0 flex-1">
                <div className="text-sm text-slate-800">{x.text}</div>
                <div className="mt-1 flex flex-wrap gap-1.5 text-xs text-slate-500">
                  <span>Q-{x.question_id}</span>{x.skill && <span>· {x.skill}</span>}{x.category && <span>· {x.category}</span>}
                  {x.difficulty && <Badge tone={x.difficulty === "hard" ? "red" : x.difficulty === "medium" ? "amber" : "green"}>{x.difficulty}</Badge>}
                </div>
              </div>
              {canManage && !paper.started && (
                <Button size="sm" variant="secondary" onClick={() => setTarget(x)}>Block &amp; replace</Button>
              )}
            </li>
          ))}
        </ol>
      )}
      <Dialog open={!!target} onOpenChange={(o) => !o && setTarget(null)} title={`Block Q-${target?.question_id}?`}
        description="The question is blocked for all future use and an unused question with the same skill and difficulty takes its place. The paper is re-verified."
        footer={<>
          <Button variant="secondary" onClick={() => setTarget(null)}>Cancel</Button>
          <Button variant="danger" loading={replace.isPending} onClick={() => replace.mutate({ question_id: target.question_id, reason })}>Block and replace</Button>
        </>}>
        <Field label="Reason">
          <Select value={reason} onChange={(e) => setReason(e.target.value)}>{REASONS.map((r) => <option key={r}>{r}</option>)}</Select>
        </Field>
      </Dialog>
    </Dialog>
  );
}

function QuestionHealth() {
  const q = useQuery({ queryKey: ["question-duplicates"], queryFn: () => get<any>("/questions/duplicates") });
  const d = q.data;
  return (
    <Card className="mt-5">
      <CardHeader title="Question bank health" description="Exact copies are excluded from allocation automatically; near-identical pairs are listed for a human decision." />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : (
        <div className="grid grid-cols-1 gap-5 p-5 lg:grid-cols-2">
          <div>
            <h4 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-800"><Copy className="h-4 w-4 text-accent-600" /> Exact duplicates ({d.exact.reduce((s: number, g: any) => s + g.copies.length, 0)})</h4>
            {d.exact.length ? (
              <ul className="space-y-2">
                {d.exact.slice(0, 8).map((g: any) => (
                  <li key={g.kept.id} className="rounded-xl border border-slate-100 p-3 text-sm">
                    <div className="text-slate-800">{g.kept.text}</div>
                    <div className="mt-1 text-xs text-slate-500">Kept Q-{g.kept.id} · excluded {g.copies.map((c: any) => `Q-${c.id}`).join(", ")}</div>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-500">No exact duplicates.</p>}
          </div>
          <div>
            <h4 className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-800"><AlertTriangle className="h-4 w-4 text-amber-600" /> Similar wording ({d.similar.length})</h4>
            {d.similar.length ? (
              <ul className="space-y-2">
                {d.similar.slice(0, 8).map((s: any, i: number) => (
                  <li key={i} className="rounded-xl border border-slate-100 p-3 text-sm">
                    <div className="mb-1.5 flex items-center gap-2">
                      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-amber-500" style={{ width: `${s.score * 100}%` }} /></div>
                      <span className="text-xs font-semibold text-slate-700">{Math.round(s.score * 100)}% similar</span>
                    </div>
                    <div className="grid grid-cols-1 gap-2 text-xs text-slate-600 sm:grid-cols-2">
                      <div><b className="text-slate-800">Q-{s.a.id}</b> {s.a.text}</div>
                      <div><b className="text-slate-800">Q-{s.b.id}</b> {s.b.text}</div>
                    </div>
                  </li>
                ))}
              </ul>
            ) : <p className="text-sm text-slate-500">No near-identical questions.</p>}
            {d.similar.length > 0 && <p className="mt-2 text-xs text-slate-500">Archive or edit one of each pair in the Question bank tab.</p>}
          </div>
        </div>
      )}
    </Card>
  );
}

function Steps({ current }: { current: number }) {
  const labels = ["Configure", "Capacity checked", "Papers allocated", "Zero overlap verified"];
  return (
    <div className="stagger flex flex-wrap gap-2">
      {labels.map((l, i) => (
        <div key={l} className={cn("flex items-center gap-2 rounded-full border px-3 py-1.5 text-sm font-medium transition-all",
          i < current ? "border-transparent bg-white text-slate-800 shadow-card" : i === current ? "border-accent-400 bg-white text-slate-900 ring-4 ring-accent-500/10" : "border-slate-200 bg-white/50 text-slate-500")}>
          <span className={cn("grid h-5 w-5 place-items-center rounded-full text-[11px] font-bold", i < current ? "brand-gradient text-white" : "bg-slate-200 text-slate-600")}>
            {i < current ? "✓" : i + 1}
          </span>
          {l}
        </div>
      ))}
    </div>
  );
}

function Banner({ tone, title, children }: { tone: "ok" | "bad"; title: string; children: React.ReactNode }) {
  return (
    <div className={cn("flex gap-3 rounded-2xl border px-4 py-3 text-sm animate-fade-in",
      tone === "ok" ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-red-200 bg-red-50 text-red-800")}>
      {tone === "ok" ? <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" /> : <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />}
      <div><b className="font-semibold">{title}</b> {children}</div>
    </div>
  );
}
