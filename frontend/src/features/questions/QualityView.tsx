/**
 * Question quality view (spec §8): stats, quality score, employee flags and the detection lists
 * (high failure rate, frequently flagged, invalid answer options, duplicates) with approve / block / archive.
 * Backend: GET /questions/quality, GET /questions/{id}/quality, POST /questions/{id}/quality-action.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Input, Loading, StatCard, StatGrid, StatusBadge,
  TBody, Td, Th, THead, Table,
} from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { fmtDateTime, pct, titleCase } from "@/utils";
import { DIFF_TONE, qtypeLabel } from "@/components/shared/assessment";
import { AlertTriangle, Ban, CheckCircle2, Copy, Flag, Gauge, Repeat, SkipForward, TrendingDown } from "lucide-react";

type Row = Record<string, any>;
type ListKey = "high_failure" | "frequently_flagged" | "invalid_options" | "duplicates" | "lowest_quality";

const LISTS: { key: ListKey; label: string; help: string }[] = [
  { key: "high_failure", label: "High failure rate", help: "Not answered fully correctly at or above the threshold, with at least the minimum number of evaluated servings." },
  { key: "frequently_flagged", label: "Frequently flagged", help: "Open employee flags at or above the threshold." },
  { key: "invalid_options", label: "Invalid answer options", help: "Structural problems: wrong number of correct options, duplicate option text, too few options." },
  { key: "duplicates", label: "Duplicates", help: "Identical text, or near-identical wording (word overlap ≥ 85%) within the same skill." },
  { key: "lowest_quality", label: "Lowest quality score", help: "The 50 questions with the lowest score." },
];

function scoreTone(v: number): "good" | "warn" | "bad" {
  return v >= 80 ? "good" : v >= 50 ? "warn" : "bad";
}

function Score({ value }: { value: number }) {
  const tone = scoreTone(value);
  return <Badge tone={tone === "good" ? "green" : tone === "warn" ? "amber" : "red"}>{value}</Badge>;
}

function Actions({ r, onDone, onEdit }: { r: Row; onDone: () => void; onEdit: (q: any) => void }) {
  const act = useAction(({ action }: { action: string }) => post(`/questions/${r.id}/quality-action`, { action }), {
    success: (x: any) => `Question #${r.id} ${x.status}${x.flags_resolved ? ` · ${x.flags_resolved} flag(s) resolved` : ""}`,
    invalidate: [["question-quality"], ["questions"]], onSuccess: onDone,
  });
  if (r.status === "superseded" || r.status === "archived") return <span className="text-xs text-slate-400">—</span>;
  return (
    <div className="flex justify-end gap-1 whitespace-nowrap">
      {r.status === "active" && <Button size="sm" variant="ghost" onClick={async () => onEdit(await get(`/questions/${r.id}`))}>Revise</Button>}
      {(r.status !== "active" || r.open_flags > 0) && !r.option_problems?.length && (
        <Button size="sm" variant="ghost" loading={act.isPending} onClick={() => act.mutate({ action: "approve" })}>Approve</Button>
      )}
      {r.status !== "blocked" && (
        <ConfirmButton variant="ghost" title="Block question" confirmLabel="Block"
          message="Blocked questions are never served or allocated in new papers. Past attempts are unaffected. Open flags are resolved."
          onConfirm={() => act.mutateAsync({ action: "block" })}>Block</ConfirmButton>
      )}
      <ConfirmButton variant="ghost" title="Archive question" confirmLabel="Archive"
        message="The question leaves circulation; it can be restored from the bank later. Open flags are resolved."
        onConfirm={() => act.mutateAsync({ action: "archive" })}>Archive</ConfirmButton>
    </div>
  );
}

function QuestionCell({ r, onOpen }: { r: Row; onOpen: (id: number) => void }) {
  return (
    <div className="min-w-0 max-w-md">
      <button type="button" className="line-clamp-2 text-left text-sm text-slate-900 hover:text-accent-700" onClick={() => onOpen(r.id)}>{r.title}</button>
      <div className="mt-0.5 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
        <span>#{r.id}</span><span>{qtypeLabel(r.qtype)}</span>{r.difficulty && <Badge tone={DIFF_TONE[r.difficulty]}>{r.difficulty}</Badge>}
        {r.status && r.status !== "active" && <StatusBadge status={r.status} />}
      </div>
    </div>
  );
}

function StatsCells({ r }: { r: Row }) {
  return <>
    <Td className="tabular-nums">{r.times_used ?? "—"}</Td>
    <Td className="tabular-nums">{pct(r.correct_pct)}</Td>
    <Td className="tabular-nums">{pct(r.incorrect_pct)}</Td>
    <Td className="tabular-nums">{pct(r.skipped_pct)}</Td>
    <Td className="tabular-nums">{r.open_flags ?? 0}</Td>
    <Td>{r.quality_score != null ? <Score value={r.quality_score} /> : "—"}{r.confidence === "low" && <div className="text-[10px] text-slate-400">little data</div>}</Td>
  </>;
}

function DetailDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["question-quality", "one", id], queryFn: () => get<any>(`/questions/${id}/quality`), enabled: id != null });
  const d = q.data;
  return (
    <Dialog open={id != null} onOpenChange={(o) => !o && onClose()} wide title={`Question #${id ?? ""}`}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : d && (
        <div className="space-y-4">
          <p className="text-sm text-slate-900">{d.title}</p>
          <StatGrid>
            <StatCard icon={<Repeat />} label="Times used" value={d.times_used} />
            <StatCard icon={<CheckCircle2 />} label="Correct" value={pct(d.correct_pct)} />
            <StatCard icon={<SkipForward />} label="Skipped" value={pct(d.skipped_pct)} />
            <StatCard icon={<Gauge />} label="Quality score" value={d.quality_score} tone={scoreTone(d.quality_score)} hint={d.confidence === "low" ? "Little data so far" : undefined} />
          </StatGrid>
          <p className="text-xs text-slate-500">Average answering time is not tracked per question.</p>
          {d.option_problems?.length > 0 && <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{d.option_problems.join(" · ")}</div>}
          <div>
            <div className="label">Employee flags ({d.flags.length})</div>
            {!d.flags.length ? <p className="text-sm text-slate-500">No flags.</p> : (
              <ul className="divide-y divide-slate-100 rounded-md border border-slate-200">
                {d.flags.map((f: any) => (
                  <li key={f.id} className="px-3 py-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2"><StatusBadge status={f.status} /><span className="font-medium">{titleCase(f.category)}</span>
                      <span className="text-xs text-slate-500">{f.employee} · {fmtDateTime(f.created_at)}</span></div>
                    <p className="mt-1 text-slate-700">{f.reason}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}

export function QualityView({ onEdit }: { onEdit: (q: any) => void }) {
  const [failure, setFailure] = useState("70");
  const [minAttempts, setMinAttempts] = useState("5");
  const [flags, setFlags] = useState("2");
  const [list, setList] = useState<ListKey>("high_failure");
  const [open, setOpen] = useState<number | null>(null);
  const params = { failure_threshold: Number(failure) || 70, min_attempts: Number(minAttempts) || 5, flag_threshold: Number(flags) || 2 };
  const q = useQuery({ queryKey: ["question-quality", params], queryFn: () => get<any>(`/questions/quality${qs(params)}`) });
  const refresh = () => q.refetch();

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data;
  const rows: Row[] = d[list] ?? [];
  const current = LISTS.find((l) => l.key === list)!;

  return (
    <div className="space-y-4">
      <StatGrid className="md:grid-cols-3 xl:grid-cols-6">
        <StatCard icon={<Gauge />} label="Average quality" value={d.summary.average_quality ?? "—"} />
        <StatCard icon={<TrendingDown />} label="High failure" value={d.summary.high_failure} tone={d.summary.high_failure ? "warn" : "default"} />
        <StatCard icon={<Flag />} label="Open flags" value={d.summary.open_flags} tone={d.summary.open_flags ? "warn" : "default"} />
        <StatCard icon={<AlertTriangle />} label="Invalid options" value={d.summary.invalid_options} tone={d.summary.invalid_options ? "bad" : "default"} />
        <StatCard icon={<Copy />} label="Duplicates" value={d.summary.duplicates} />
        <StatCard icon={<Ban />} label="Blocked" value={d.summary.blocked} />
      </StatGrid>
      <Card>
        <CardHeader title="Detection lists" description={current.help} />
        <div className="flex flex-wrap items-end gap-3 border-b border-slate-100 px-5 py-3">
          <div className="flex flex-wrap gap-1 rounded-md border border-slate-200 bg-white p-0.5" role="tablist">
            {LISTS.map((l) => {
              const n = l.key === "lowest_quality" ? null : d[l.key]?.length ?? 0;
              return (
                <button key={l.key} role="tab" aria-selected={list === l.key} onClick={() => setList(l.key)}
                  className={list === l.key ? "rounded bg-accent-600 px-3 py-1 text-xs font-medium text-white" : "rounded px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"}>
                  {l.label}{n != null && ` (${n})`}
                </button>
              );
            })}
          </div>
          <Field label="Failure ≥ %"><Input className="w-20" type="number" min={0} max={100} value={failure} onChange={(e) => setFailure(e.target.value)} /></Field>
          <Field label="Min. attempts"><Input className="w-20" type="number" min={1} value={minAttempts} onChange={(e) => setMinAttempts(e.target.value)} /></Field>
          <Field label="Flags ≥"><Input className="w-20" type="number" min={1} value={flags} onChange={(e) => setFlags(e.target.value)} /></Field>
        </div>
        {!rows.length ? <EmptyState icon={<CheckCircle2 />} title="Nothing to review" description="No question currently matches this check." /> : list === "duplicates" ? (
          <Table>
            <THead><Th>Question A</Th><Th>Question B</Th><Th>Match</Th><Th /></THead>
            <TBody>
              {rows.map((p, i) => (
                <tr key={i}>
                  <Td><QuestionCell r={p.a} onOpen={setOpen} /></Td>
                  <Td><QuestionCell r={p.b} onOpen={setOpen} /></Td>
                  <Td className="whitespace-nowrap text-xs">{p.kind === "exact" ? "Identical text" : `${Math.round(p.score * 100)}% similar`}</Td>
                  <Td><Actions r={p.b} onDone={refresh} onEdit={onEdit} /></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        ) : (
          <Table>
            <THead><Th>Question</Th><Th>Used</Th><Th>Correct</Th><Th>Incorrect</Th><Th>Skipped</Th><Th>Open flags</Th><Th>Quality</Th>
              {list === "invalid_options" && <Th>Problem</Th>}<Th /></THead>
            <TBody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <Td><QuestionCell r={r} onOpen={setOpen} /></Td>
                  <StatsCells r={r} />
                  {list === "invalid_options" && <Td className="text-xs text-red-700">{r.option_problems.join("; ")}</Td>}
                  <Td><Actions r={r} onDone={refresh} onEdit={onEdit} /></Td>
                </tr>
              ))}
            </TBody>
          </Table>
        )}
        <div className="border-t border-slate-100 px-5 py-2.5 text-xs text-slate-500">
          Quality score: 100, minus 40 × failure rate and 15 × skip rate (once a question has the minimum attempts), 10 per open flag (max 30), 30 for invalid options and 10 for a duplicate.
        </div>
      </Card>
      <DetailDialog id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
