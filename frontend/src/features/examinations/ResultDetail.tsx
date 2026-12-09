import { useQuery } from "@tanstack/react-query";
import { Check, CheckCircle2, CircleDashed, Flag, Hourglass, MinusCircle, X, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, CardHeader, CountUp, Dialog, ErrorBox, Field, KeyValue, Loading, PageHeader, Select, StatCard, StatGrid, StatusBadge, Textarea } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAction, useSkills } from "@/hooks/useApi";
import { cn, fmtDateTime, titleCase } from "@/utils";

type Detail = {
  attempt_id: number; assessment: string; mode: string; status: string; started_at: string; deadline_at: string; submitted_at: string | null;
  submit_reason: string | null; result_visible: boolean; display_status: string;
  score?: number; raw_score?: number; credited_score?: number; original_score?: number;
  scoring_rules?: { negative_marking: boolean; multi_select_mode: string; lines: string[] }; max_score?: number; percentage?: number; passed?: boolean; pass_percentage?: number;
  correct_count?: number; wrong_count?: number; unanswered_count?: number; review_status?: string;
  per_skill?: Record<string, { earned: number; max: number; percentage: number | null }>;
  skill_breakdown?: Area[]; module_breakdown?: Area[];
  strong_areas?: string[]; weak_areas?: string[]; previous?: { percent: number | null; at: string | null } | null;
  recommended_topics?: { module_id: number; module: string; topic: string }[];
  questions?: { id: number; position: number; qtype: string; title: string; scenario: string | null; marks: number; earned: number | null; outcome: string | null;
    selected: number[]; options: { id: number; text: string; is_correct?: boolean }[]; explanation: string | null;
    flag?: { status: string; category: string } | null }[];
};
type Area = { skill_id?: number | null; module_id?: number | null; name: string; earned: number; max: number; questions: number; percentage: number | null };

const FLAG_CATEGORIES: [string, string][] = [
  ["wrong_answer", "The marked answer is wrong"], ["unclear", "The question is unclear or ambiguous"],
  ["outdated", "The content is out of date"], ["typo", "Typo or formatting problem"], ["other", "Something else"],
];

/** Animated score ring: emerald for a pass, rose otherwise, with the pass mark as a tick on the track. */
function ScoreRing({ pct, passed, passMark }: { pct: number; passed: boolean; passMark?: number }) {
  const v = Math.max(0, Math.min(100, pct));
  const r = 58, C = 2 * Math.PI * r;
  const c = passed ? "#10b981" : "#f43f5e";
  const mark = passMark != null ? (Math.max(0, Math.min(100, passMark)) / 100) * 360 - 90 : null;
  return (
    <div className="relative grid h-[148px] w-[148px] shrink-0 place-items-center">
      <svg viewBox="0 0 140 140" className="absolute inset-0 h-full w-full" role="img" aria-label={`Score ${v.toFixed(1)} percent${passMark != null ? `, pass mark ${passMark} percent` : ""}`}>
        <circle cx="70" cy="70" r={r} fill="none" stroke="var(--line)" strokeWidth="12" />
        <circle cx="70" cy="70" r={r} fill="none" stroke={c} strokeWidth="12" strokeLinecap="round" transform="rotate(-90 70 70)"
          strokeDasharray={`${(v / 100) * C} ${C}`} style={{ animation: "donut-in 1.2s cubic-bezier(.16,1,.3,1) .15s both", ["--C" as any]: C }} />
        {mark != null && (
          <line x1="70" y1="5" x2="70" y2="19" stroke="var(--ink)" strokeOpacity={0.55} strokeWidth="2" strokeLinecap="round" transform={`rotate(${mark + 90} 70 70)`} />
        )}
      </svg>
      <div className="text-center">
        <div className="figure text-[28px] font-semibold leading-none text-slate-900"><CountUp value={v} decimals={1} suffix="%" /></div>
        <div className="mt-1 text-[11px] font-medium text-slate-500">Score</div>
      </div>
    </div>
  );
}

function Breakdown({ title, description, rows }: { title: string; description: string; rows: Area[] }) {
  return (
    <Card className="mb-6">
      <CardHeader title={title} description={description} />
      <div className="grid gap-3 p-5 sm:grid-cols-2 lg:grid-cols-3">
        {rows.map((r, i) => (
          <div key={i} className="rounded-lg border border-slate-200 p-3.5 transition duration-300 hover:-translate-y-0.5 hover:shadow-raised"
            style={{ animation: `rise .5s cubic-bezier(.16,1,.3,1) ${i * 0.05}s both` }}>
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-sm font-medium text-slate-900">{r.name}</span>
              <span className="figure text-sm font-semibold text-slate-900">{r.percentage == null ? "—" : `${r.percentage}%`}</span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-slate-100">
              <div className="h-full origin-left animate-grow-x rounded-full" style={{
                width: `${Math.max(0, Math.min(100, r.percentage ?? 0))}%`, animationDelay: `${i * 60 + 150}ms`,
                background: (r.percentage ?? 0) >= 75 ? "linear-gradient(90deg,#34d399,#10b981)" : (r.percentage ?? 0) >= 50 ? "linear-gradient(90deg,#7c98f0,#3157e0)" : "linear-gradient(90deg,#fbbf24,#f59e0b)",
              }} />
            </div>
            <div className="mt-1 text-xs text-slate-500">{r.earned}/{r.max} marks · {r.questions} question{r.questions === 1 ? "" : "s"}</div>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function ResultDetail() {
  const { attemptId } = useParams();
  const q = useQuery({ queryKey: ["my-result", attemptId], queryFn: () => get<Detail>(`/my/results/${attemptId}`) });
  // Celebrate a pass once per visit.
  const celebrated = useRef(false);
  useEffect(() => {
    if (q.data?.passed && !celebrated.current) { celebrated.current = true;  }
  }, [q.data?.passed]);
  const skills = useSkills();
  const [dispute, setDispute] = useState<{ id: number; title: string } | null>(null);
  const [reason, setReason] = useState("");
  const [flag, setFlag] = useState<{ id: number; title: string } | null>(null);
  const [flagCat, setFlagCat] = useState("wrong_answer");
  const [flagReason, setFlagReason] = useState("");
  const sendFlag = useAction((v: { attempt_question_id: number; category: string; reason: string }) => post(`/my/results/${attemptId}/flags`, v), {
    success: "Thank you. The question has been flagged for review.", invalidate: [["my-result", attemptId]],
    onSuccess: () => { setFlag(null); setFlagReason(""); setFlagCat("wrong_answer"); },
  });
  const raise = useAction((v: { attempt_question_id: number; reason: string }) => post(`/my/results/${attemptId}/disputes`, v), {
    success: "Dispute submitted for review", onSuccess: () => { setDispute(null); setReason(""); },
  });

  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const skillName = (id: string) => skills.data?.find((s) => String(s.id) === id)?.name ?? `Skill #${id}`;

  return (
    <>
      <PageHeader title={d.assessment} description={<>Attempt submitted {fmtDateTime(d.submitted_at, { timeStyle: "medium" })} · {titleCase(d.submit_reason)}</>} />
      {!d.result_visible ? (
        <Card className="p-6">
          <div className="flex items-center gap-3">
            <span aria-hidden className="grid h-10 w-10 place-items-center rounded-lg bg-amber-50 text-amber-700"><Hourglass className="h-[18px] w-[18px]" /></span>
            <StatusBadge status={d.status === "submitted" ? "submitted" : "pending"} label={d.display_status} />
          </div>
          <p className="mt-3 text-sm text-slate-600">
            {d.status === "submitted" ? "Your answers were submitted and are being evaluated." : "Your result will be visible when the assessment's results are released."}
          </p>
          <div className="mt-4"><KeyValue items={[["Started", fmtDateTime(d.started_at)], ["Deadline", fmtDateTime(d.deadline_at)], ["Submitted", fmtDateTime(d.submitted_at)], ["Mode", titleCase(d.mode)]]} /></div>
        </Card>
      ) : (
        <>
          <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            <Card className="relative overflow-hidden p-5">
              <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] origin-left animate-grow-x" style={{ background: d.passed ? "linear-gradient(90deg,#10b981,#047857)" : "linear-gradient(90deg,#f43f5e,#be123c)" }} />
              <div className="flex flex-wrap items-center gap-6">
                <ScoreRing pct={d.percentage ?? 0} passed={!!d.passed} passMark={d.pass_percentage} />
                <div className="min-w-0 space-y-2.5">
                  <span className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-semibold",
                    d.passed ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700")}>
                    {d.passed ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}{d.passed ? "Passed" : "Not passed"}
                  </span>
                  <div>
                    <div className="text-xs font-medium text-slate-500">{(d.raw_score ?? 0) < 0 ? "Credited score" : "Score"}</div>
                    <div className="figure text-xl font-semibold text-slate-900">{d.credited_score ?? d.score} <span className="text-base font-medium text-slate-400">/ {d.max_score}</span></div>
                  </div>
                  <div className="text-xs text-slate-500">Pass mark <span className="figure font-semibold text-slate-700">{d.pass_percentage}%</span></div>
                  {(d.raw_score ?? 0) < 0 ? <p className="text-xs text-slate-500">Raw score {d.raw_score} (negative marking); credited score never goes below 0</p>
                    : d.review_status === "adjusted" ? <p className="text-xs text-amber-700">Adjusted after review (originally {d.original_score})</p> : null}
                </div>
              </div>
            </Card>
            <StatGrid className="grid-cols-1 sm:grid-cols-3 md:grid-cols-3 lg:grid-cols-1">
              <StatCard icon={<CheckCircle2 />} label="Correct" value={d.correct_count} tone="good" />
              <StatCard icon={<MinusCircle />} label="Wrong / partial" value={d.wrong_count} tone={d.wrong_count ? "bad" : "default"} />
              <StatCard icon={<CircleDashed />} label="Unanswered" value={d.unanswered_count} tone={d.unanswered_count ? "warn" : "default"} />
            </StatGrid>
          </div>
          {d.scoring_rules && (
            <Card className="mb-6 p-4">
              <h3 className="text-sm font-semibold text-slate-900">How this was scored</h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-600">
                {d.scoring_rules.lines.map((l) => <li key={l}>{l}</li>)}
              </ul>
            </Card>
          )}
          {d.skill_breakdown && d.skill_breakdown.some((r) => r.skill_id) ? (
            <Breakdown title="By skill" description="Marks obtained ÷ maximum marks per skill. Assessment results are one source of skill evidence; they don't change your official level on their own."
              rows={d.skill_breakdown.filter((r) => r.skill_id)} />
          ) : d.per_skill && Object.keys(d.per_skill).length > 0 && (
            <Breakdown title="By skill" description="Marks obtained ÷ maximum marks per skill."
              rows={Object.entries(d.per_skill).map(([id, v]) => ({ name: skillName(id), earned: v.earned, max: v.max, percentage: v.percentage, questions: 0 }))} />
          )}
          {d.module_breakdown && d.module_breakdown.some((r) => r.module_id) && (
            <Breakdown title="By module" description="Marks obtained ÷ maximum marks for the questions from each module."
              rows={d.module_breakdown.filter((r) => r.module_id)} />
          )}
          <Insights d={d} />
          {d.questions && (
            <Card>
              <CardHeader title="Your answers" />
              <ol className="divide-y divide-slate-100">
                {d.questions.map((qq) => (
                  <li key={qq.id} className={cn("border-l-[3px] px-5 py-4", qq.outcome === "correct" ? "border-l-emerald-400" : qq.outcome === "partial" ? "border-l-amber-400" : qq.outcome === "unanswered" ? "border-l-slate-200" : "border-l-red-400")}>
                    <div className="flex items-start justify-between gap-4">
                      <div className="min-w-0">
                        <div className="text-xs font-medium text-slate-500">Question {qq.position + 1} · {qq.marks} mark{qq.marks === 1 ? "" : "s"}</div>
                        {qq.scenario && <div className="mt-1 rounded bg-slate-50 px-3 py-2 text-xs text-slate-600 whitespace-pre-wrap">{qq.scenario}</div>}
                        <div className="mt-1 text-sm font-medium text-slate-900 whitespace-pre-wrap">{qq.title}</div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <Badge tone={qq.outcome === "correct" ? "green" : qq.outcome === "partial" ? "amber" : qq.outcome === "unanswered" ? "slate" : "red"}>
                          {titleCase(qq.outcome)} {qq.earned != null && `(${qq.earned > 0 ? "+" : ""}${qq.earned})`}
                        </Badge>
                        <Button size="sm" variant="ghost" onClick={() => setDispute({ id: qq.id, title: qq.title })}>Dispute</Button>
                        {qq.flag ? <Badge tone="amber">Flagged</Badge> : (
                          <Button size="sm" variant="ghost" onClick={() => setFlag({ id: qq.id, title: qq.title })}><Flag className="h-3.5 w-3.5" /> Flag</Button>
                        )}
                      </div>
                    </div>
                    <ul className="mt-2 space-y-1">
                      {qq.options.map((o) => {
                        const picked = qq.selected.includes(o.id);
                        return (
                          <li key={o.id} className={cn("flex items-center gap-2 rounded-md px-2.5 py-1.5 text-sm",
                            o.is_correct ? "bg-emerald-50 text-emerald-700" : picked ? "bg-red-50 text-red-700" : "text-slate-600")}>
                            {o.is_correct ? <Check className="h-3.5 w-3.5" /> : picked ? <X className="h-3.5 w-3.5" /> : <span className="w-3.5" />}
                            <span>{o.text}</span>{picked && <span className="text-[11px] text-slate-500">(your answer)</span>}
                          </li>
                        );
                      })}
                    </ul>
                    {qq.explanation && <p className="mt-2 text-xs text-slate-500"><b>Explanation:</b> {qq.explanation}</p>}
                  </li>
                ))}
              </ol>
            </Card>
          )}
        </>
      )}
      <Dialog open={!!dispute} onOpenChange={() => setDispute(null)} title="Dispute this question"
        description="A reviewer will look at it. Your submitted answers are never changed; any correction is applied as an audited score review."
        footer={<>
          <Button variant="secondary" onClick={() => setDispute(null)}>Cancel</Button>
          <Button loading={raise.isPending} disabled={reason.trim().length < 5}
            onClick={() => dispute && raise.mutate({ attempt_question_id: dispute.id, reason })}>Submit dispute</Button>
        </>}>
        <p className="mb-3 text-sm text-slate-700">{dispute?.title}</p>
        <Field label="Why do you think it's wrong?"><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </Dialog>
      <Dialog open={!!flag} onOpenChange={() => setFlag(null)} title="Flag this question"
        description="Tell the question owners something is wrong with the question itself. This does not change your score; use Dispute for that."
        footer={<>
          <Button variant="secondary" onClick={() => setFlag(null)}>Cancel</Button>
          <Button loading={sendFlag.isPending} disabled={flagReason.trim().length < 5}
            onClick={() => flag && sendFlag.mutate({ attempt_question_id: flag.id, category: flagCat, reason: flagReason.trim() })}>Send flag</Button>
        </>}>
        <p className="mb-3 text-sm text-slate-700">{flag?.title}</p>
        <div className="space-y-3">
          <Field label="What is the problem?">
            <Select value={flagCat} onChange={(e) => setFlagCat(e.target.value)}>{FLAG_CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
          </Field>
          <Field label="Details (at least 5 characters)"><Textarea value={flagReason} onChange={(e) => setFlagReason(e.target.value)} /></Field>
        </div>
      </Dialog>
    </>
  );
}

/** What went well, what to work on, how it compares with the last attempt, and which module topics to read next. */
function Insights({ d }: { d: Detail }) {
  const strong = d.strong_areas ?? [], weak = d.weak_areas ?? [], topics = d.recommended_topics ?? [];
  const prev = d.previous?.percent;
  if (!strong.length && !weak.length && !topics.length && prev == null) return null;
  const delta = prev != null && d.percentage != null ? Math.round((d.percentage - prev) * 10) / 10 : null;
  return (
    <Card className="mb-6 p-5">
      <h3 className="text-sm font-semibold text-slate-900">What this result tells you</h3>
      <div className="mt-3 grid gap-4 sm:grid-cols-3">
        <div>
          <div className="label">Strong areas</div>
          {strong.length ? <div className="flex flex-wrap gap-1">{strong.map((s) => <Badge key={s} tone="green">{s}</Badge>)}</div>
            : <p className="text-xs text-slate-500">None at 75% or above yet.</p>}
        </div>
        <div>
          <div className="label">Work on</div>
          {weak.length ? <div className="flex flex-wrap gap-1">{weak.map((s) => <Badge key={s} tone="amber">{s}</Badge>)}</div>
            : <p className="text-xs text-slate-500">No skill below 50%.</p>}
        </div>
        <div>
          <div className="label">Previous attempt</div>
          {prev == null ? <p className="text-xs text-slate-500">This is your first attempt.</p> : (
            <p className="text-sm text-slate-700">{prev}% {d.previous?.at && <span className="text-xs text-slate-500">({fmtDateTime(d.previous.at)})</span>}
              {delta != null && <span className={cn("ml-1 text-xs font-semibold", delta > 0 ? "text-emerald-700" : delta < 0 ? "text-red-700" : "text-slate-500")}>
                {delta > 0 ? `+${delta}` : delta} points</span>}</p>
          )}
        </div>
      </div>
      {topics.length > 0 && (
        <div className="mt-4">
          <div className="label">Recommended topics to read</div>
          <ul className="space-y-1 text-sm">
            {topics.map((t) => (
              <li key={`${t.module_id}-${t.topic}`}><Link to={`/my/learning/${t.module_id}`} className="text-accent-700 hover:underline">{t.topic}</Link>
                <span className="text-xs text-slate-500"> · {t.module}</span></li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
