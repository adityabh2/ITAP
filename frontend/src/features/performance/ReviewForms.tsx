/** Self-review, manager review, approval and dispute pieces of the review detail page. */
import { useMemo, useState } from "react";
import { CheckCircle2, ListChecks, Star } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, Field, Input, LevelPips, Select, StatusBadge, Table,
  TBody, Td, Textarea, Th, THead,
} from "@/components/ui";
import { post, put } from "@/services/api-client";
import { useAction, useSkills } from "@/hooks/useApi";
import { fmtDateTime, PROFICIENCY, RATING_LABELS } from "@/utils";
import { COMPONENT_LABELS, num, RatingBadge, ScalePicker } from "@/components/shared/performance";

const COMPONENTS = ["skills", "work", "goals", "assessments", "learning"];
const reviewKey = (r: any) => ["perf-review", String(r.id)];

function useSkillNames(r: any) {
  const skills = useSkills();
  return useMemo(() => {
    const m: Record<string, string> = {};
    for (const s of skills.data ?? []) m[String(s.id)] = s.name;
    for (const s of r.skills ?? []) m[String(s.skill_id)] = s.skill;
    return m;
  }, [skills.data, r.skills]);
}

function TextView({ label, text }: { label: string; text?: string | null }) {
  return (
    <div>
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <p className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">{text || <span className="text-slate-400">—</span>}</p>
    </div>
  );
}

function SkillRatingsView({ ratings, names }: { ratings?: Record<string, number> | null; names: Record<string, string> }) {
  const entries = Object.entries(ratings ?? {});
  if (!entries.length) return <p className="text-sm text-slate-400">No skill ratings.</p>;
  return (
    <ul className="grid grid-cols-1 gap-x-6 gap-y-1.5 md:grid-cols-2">
      {entries.map(([sid, lvl]) => (
        <li key={sid} className="flex items-center justify-between gap-3 text-sm">
          <span className="text-slate-700">{names[sid] ?? `Skill #${sid}`}</span>
          <span className="flex items-center gap-2"><LevelPips value={lvl} /><span className="w-24 text-xs text-slate-500">{PROFICIENCY[lvl]}</span></span>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- self-review

export function SelfReviewForm({ r }: { r: any }) {
  const sr = r.self_review ?? {};
  const required = (r.skills ?? []).filter((s: any) => s.required_level);
  const [ratings, setRatings] = useState<Record<string, number>>(() => ({ ...(sr.skill_ratings ?? {}) }));
  const [achievements, setAchievements] = useState(sr.achievements ?? "");
  const [improvement, setImprovement] = useState(sr.improvement_areas ?? "");
  const [comments, setComments] = useState(sr.comments ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirmOpen, setConfirmOpen] = useState(false);
  const save = useAction((submit: boolean) => put(`/performance/reviews/${r.id}/self`, {
    skill_ratings: ratings, achievements: achievements || null, improvement_areas: improvement || null, comments: comments || null, submit,
  }), {
    success: "Self-review saved", invalidate: [reviewKey(r), ["my-performance"]], onSuccess: () => setConfirmOpen(false),
  });
  const trySubmit = () => {
    const e: Record<string, string> = {};
    const missing = required.filter((s: any) => !ratings[String(s.skill_id)]);
    if (missing.length) e.skills = `Rate every required skill (${missing.length} missing)`;
    if (!achievements.trim()) e.achievements = "Describe your key achievements";
    setErrors(e);
    if (!Object.keys(e).length) setConfirmOpen(true);
  };
  return (
    <Card>
      <CardHeader title="Self-review" description="Rate yourself honestly against each required skill and summarise the month. Your manager sees this once you submit." />
      <div className="space-y-5 p-5">
        <div>
          <div className="label">Required skills (1 Beginner – 5 Expert)</div>
          {errors.skills && <p className="mb-2 text-xs text-red-600">{errors.skills}</p>}
          {!required.length ? <p className="text-sm text-slate-400">No required skills are configured for your role.</p> : (
            <Table>
              <THead><Th>Skill</Th><Th>Required</Th><Th>Current official</Th><Th>Your rating</Th></THead>
              <TBody>
                {required.map((s: any) => {
                  const v = ratings[String(s.skill_id)];
                  return (
                    <tr key={s.skill_id}>
                      <Td className="font-medium text-slate-900">{s.skill}</Td>
                      <Td>{s.required_level} · {PROFICIENCY[s.required_level]}</Td>
                      <Td>{s.current_level ? `${s.current_level} · ${PROFICIENCY[s.current_level]}` : <span className="text-slate-400">Unrated</span>}</Td>
                      <Td>
                        <div className="flex items-center gap-2">
                          <ScalePicker value={v} labels={PROFICIENCY} onChange={(n) => setRatings((x) => ({ ...x, [String(s.skill_id)]: n }))} />
                          <span className="text-xs text-slate-500">{v ? PROFICIENCY[v] : ""}</span>
                        </div>
                      </Td>
                    </tr>
                  );
                })}
              </TBody>
            </Table>
          )}
        </div>
        <Field label="Key achievements *" error={errors.achievements}><Textarea value={achievements} onChange={(e) => setAchievements(e.target.value)} /></Field>
        <Field label="Areas to improve"><Textarea value={improvement} onChange={(e) => setImprovement(e.target.value)} /></Field>
        <Field label="Other comments"><Textarea value={comments} onChange={(e) => setComments(e.target.value)} /></Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" loading={save.isPending && !confirmOpen} onClick={() => save.mutate(false)}>Save draft</Button>
          <Button onClick={trySubmit}>Submit self-review</Button>
        </div>
      </div>
      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen} title="Submit self-review"
        footer={<><Button variant="secondary" onClick={() => setConfirmOpen(false)}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate(true)}>Submit</Button></>}>
        <p className="text-sm text-slate-600">Once submitted, the self-review cannot be changed and goes to your manager. Your self-ratings are recorded on your skill profile; they do not change your official proficiency level.</p>
      </Dialog>
    </Card>
  );
}

export function SelfReviewView({ r }: { r: any }) {
  const names = useSkillNames(r);
  const sr = r.self_review;
  if (!sr) {
    return <Card><EmptyState icon={<Star />} title={r.cycle?.self_review_enabled ? "Self-review not started" : "Self-review is not enabled for this cycle"}
      description={r.cycle?.self_review_enabled && r.status === "pending_self" ? "The employee has not saved a self-review yet." : undefined} /></Card>;
  }
  return (
    <Card>
      <CardHeader title="Self-review" description={sr.submitted_at ? `Submitted ${fmtDateTime(sr.submitted_at)}` : "Draft — not submitted yet"} />
      <div className="space-y-4 p-5">
        <div><div className="label">Self skill ratings</div><SkillRatingsView ratings={sr.skill_ratings} names={names} /></div>
        <TextView label="Key achievements" text={sr.achievements} />
        <TextView label="Areas to improve" text={sr.improvement_areas} />
        <TextView label="Other comments" text={sr.comments} />
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- manager review

export function ManagerReviewForm({ r }: { r: any }) {
  const mr = r.manager_review ?? {};
  const sysScore = (c: string): number | null => r.components?.[c]?.score ?? null;
  const [scores, setScores] = useState<Record<string, string>>(() =>
    Object.fromEntries(COMPONENTS.map((c) => [c, mr.component_scores?.[c] != null ? String(mr.component_scores[c]) : ""])));
  const [notes, setNotes] = useState<Record<string, string>>(() => ({ ...(mr.component_notes ?? {}) }));
  const [skillRatings, setSkillRatings] = useState<Record<string, number>>(() => ({ ...(mr.skill_ratings ?? {}) }));
  const [proposed, setProposed] = useState<string>(mr.proposed_rating ? String(mr.proposed_rating) : "");
  const [justification, setJustification] = useState(mr.rating_justification ?? "");
  const [feedback, setFeedback] = useState(mr.feedback ?? "");
  const [devRec, setDevRec] = useState(mr.development_recommendations ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [confirmOpen, setConfirmOpen] = useState(false);
  const names = useSkillNames(r);

  const weights: Record<string, number> = Object.fromEntries((r.breakdown ?? []).map((b: any) => [b.component, b.weight]));
  const preview = useMemo(() => {
    let wsum = 0, total = 0;
    const used: Record<string, number | null> = {};
    for (const c of COMPONENTS) {
      const v = scores[c] !== "" ? Number(scores[c]) : sysScore(c);
      used[c] = v != null && !isNaN(v) ? v : null;
      if (used[c] != null) wsum += weights[c] ?? 0;
    }
    for (const c of COMPONENTS) if (used[c] != null && wsum) total += (used[c]! * (weights[c] ?? 0)) / wsum;
    return wsum ? total : null;
  }, [scores, r.components, r.breakdown]);

  const save = useAction((submit: boolean) => put<any>(`/performance/reviews/${r.id}/manager`, {
    component_scores: Object.fromEntries(COMPONENTS.map((c) => [c, scores[c] !== "" ? Number(scores[c]) : null])),
    component_notes: Object.fromEntries(Object.entries(notes).filter(([, v]) => v?.trim())),
    skill_ratings: skillRatings, proposed_rating: proposed ? Number(proposed) : null,
    rating_justification: justification || null, feedback: feedback || null, development_recommendations: devRec || null, submit,
  }), {
    success: (x: any) => (x.manager_review?.submitted_at ? "Manager review submitted for approval" : "Draft saved"),
    invalidate: [reviewKey(r), ["cycle-reviews"]], onSuccess: () => setConfirmOpen(false),
  });

  const validate = (submit: boolean) => {
    const e: Record<string, string> = {};
    for (const c of COMPONENTS) {
      if (scores[c] === "") continue;
      const v = Number(scores[c]);
      if (isNaN(v) || v < 0 || v > 100) { e[`score_${c}`] = "0–100"; continue; }
      const s = sysScore(c);
      if ((s == null || Math.abs(v - s) > 0.01) && !notes[c]?.trim()) e[`note_${c}`] = "Explain why this differs from the evidence";
    }
    if (submit && !feedback.trim()) e.feedback = "Feedback is required to submit";
    setErrors(e);
    return !Object.keys(e).length;
  };

  return (
    <div className="space-y-4">
      {r.status === "pending_self" && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
          The employee has not submitted their self-review yet. You can prepare a draft; submitting now skips the self-review step.
        </div>
      )}
      <Card>
        <CardHeader title="Component scores" description="Leave a score empty to use the system-calculated score. Any override needs a note explaining why it differs from the evidence."
          actions={<span className="text-xs text-slate-500">Preview score: <span className="font-semibold text-slate-900">{preview != null ? num(preview, 2) : "N/A"}</span></span>} />
        <Table>
          <THead><Th>Component</Th><Th>System score</Th><Th>Weight</Th><Th>Your score (0–100)</Th><Th>Note</Th></THead>
          <TBody>
            {COMPONENTS.map((c) => {
              const s = sysScore(c);
              const overridden = scores[c] !== "" && (s == null || Math.abs(Number(scores[c]) - s) > 0.01);
              return (
                <tr key={c}>
                  <Td className="font-medium text-slate-900">{COMPONENT_LABELS[c]}</Td>
                  <Td className="tabular-nums">{s != null ? num(s, 2) : <Badge>N/A — no evidence</Badge>}</Td>
                  <Td className="tabular-nums">{num(weights[c])}%</Td>
                  <Td className="w-36">
                    <Input aria-label={`${COMPONENT_LABELS[c]}: your score (0 to 100)`} type="number" min={0} max={100} step="any" placeholder={s != null ? `Use ${num(s, 1)}` : "Excluded"} value={scores[c]}
                      onChange={(e) => setScores((x) => ({ ...x, [c]: e.target.value }))} />
                    {errors[`score_${c}`] && <p className="mt-1 text-xs text-red-600">{errors[`score_${c}`]}</p>}
                  </Td>
                  <Td className="min-w-[240px]">
                    <Input aria-label={`${COMPONENT_LABELS[c]}: note`} value={notes[c] ?? ""} placeholder={overridden ? "Required: reason for the difference" : "Optional"} onChange={(e) => setNotes((x) => ({ ...x, [c]: e.target.value }))} />
                    {errors[`note_${c}`] && <p className="mt-1 text-xs text-red-600">{errors[`note_${c}`]}</p>}
                  </Td>
                </tr>
              );
            })}
          </TBody>
        </Table>
      </Card>

      <Card>
        <CardHeader title="Skill ratings" description="Your manager rating for each skill (recorded on submit). This does not change the official level, which needs assessed or verified-work evidence." />
        {!r.skills?.length ? <EmptyState icon={<ListChecks />} title="No skills to rate" /> : (
          <Table>
            <THead><Th>Skill</Th><Th>Required</Th><Th>Official</Th><Th>Self</Th><Th>Assessment indicator</Th><Th>Your rating</Th></THead>
            <TBody>
              {r.skills.map((s: any) => {
                const selfR = r.self_review?.skill_ratings?.[String(s.skill_id)] ?? s.self_rating;
                return (
                  <tr key={s.skill_id}>
                    <Td className="font-medium text-slate-900">{names[String(s.skill_id)] ?? s.skill}</Td>
                    <Td>{s.required_level ?? "—"}</Td>
                    <Td>{s.current_level ?? "—"}</Td>
                    <Td>{selfR ?? "—"}</Td>
                    <Td className="text-xs">{s.assessment_indicator ? `${s.assessment_indicator} (indicative, ${s.assessment_evidence_count} assessments)` : "—"}</Td>
                    <Td><ScalePicker value={skillRatings[String(s.skill_id)]} labels={PROFICIENCY} onChange={(n) => setSkillRatings((x) => ({ ...x, [String(s.skill_id)]: n }))} /></Td>
                  </tr>
                );
              })}
            </TBody>
          </Table>
        )}
      </Card>

      <Card>
        <CardHeader title="Assessment" />
        <div className="grid grid-cols-1 gap-4 p-5 md:grid-cols-2">
          <Field label="Proposed overall rating" hint="The approver confirms the final rating; it defaults to the calculated rating.">
            <Select value={proposed} onChange={(e) => setProposed(e.target.value)}>
              <option value="">No proposal</option>
              {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} — {RATING_LABELS[n]}</option>)}
            </Select>
          </Field>
          <Field label="Rating justification"><Textarea value={justification} onChange={(e) => setJustification(e.target.value)} /></Field>
          <Field label="Feedback for the employee *" error={errors.feedback} className="md:col-span-2"><Textarea value={feedback} onChange={(e) => setFeedback(e.target.value)} /></Field>
          <Field label="Development recommendations" className="md:col-span-2"><Textarea value={devRec} onChange={(e) => setDevRec(e.target.value)} /></Field>
        </div>
        <div className="flex justify-end gap-2 border-t border-slate-100 px-5 py-3">
          <Button variant="secondary" loading={save.isPending && !confirmOpen} onClick={() => validate(false) && save.mutate(false)}>Save draft</Button>
          <Button onClick={() => validate(true) && setConfirmOpen(true)}>Submit for approval</Button>
        </div>
      </Card>

      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen} title="Submit manager review"
        footer={<><Button variant="secondary" onClick={() => setConfirmOpen(false)}>Cancel</Button><Button loading={save.isPending} onClick={() => save.mutate(true)}>Submit</Button></>}>
        <p className="text-sm text-slate-600">The review moves to Pending approval and your skill ratings are recorded on the employee's profile. Preview score: <span className="font-semibold">{preview != null ? num(preview, 2) : "N/A"}</span>.</p>
      </Dialog>
    </div>
  );
}

export function ManagerReviewView({ r }: { r: any }) {
  const names = useSkillNames(r);
  const mr = r.manager_review;
  if (!mr) {
    return <Card><EmptyState icon={<Star />} title={r.is_self ? "Manager review not visible yet" : "No manager review yet"}
      description={r.is_self ? "Your manager's assessment is shown once the review is published." : undefined} /></Card>;
  }
  const overrides = Object.entries(mr.component_scores ?? {});
  return (
    <Card>
      <CardHeader title="Manager review" description={mr.submitted_at ? `Submitted ${fmtDateTime(mr.submitted_at)}` : "Draft — not submitted"} />
      <div className="space-y-4 p-5">
        <div>
          <div className="label">Component overrides</div>
          {!overrides.length ? <p className="text-sm text-slate-500">None — system scores used for every component.</p> : (
            <ul className="space-y-1 text-sm">
              {overrides.map(([c, v]) => (
                <li key={c}><span className="font-medium">{COMPONENT_LABELS[c] ?? c}:</span> {num(v as number, 2)} <span className="text-slate-500">(system {num(r.components?.[c]?.score, 2)})</span>
                  {mr.component_notes?.[c] && <span className="text-slate-600"> — {mr.component_notes[c]}</span>}</li>
              ))}
            </ul>
          )}
        </div>
        <div><div className="label">Skill ratings</div><SkillRatingsView ratings={mr.skill_ratings} names={names} /></div>
        <div className="flex items-center gap-2 text-sm"><span className="text-xs font-medium text-slate-500">Proposed rating</span><RatingBadge rating={mr.proposed_rating} /></div>
        <TextView label="Rating justification" text={mr.rating_justification} />
        <TextView label="Feedback" text={mr.feedback} />
        <TextView label="Development recommendations" text={mr.development_recommendations} />
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------- approval & publication

export function ApprovalActions({ r }: { r: any }) {
  const [open, setOpen] = useState(false);
  const publish = useAction(() => post(`/performance/reviews/${r.id}/publish`), {
    success: "Review published to the employee", invalidate: [reviewKey(r), ["cycle-reviews"], ["perf-cycles"], ["perf-dashboard"]],
  });
  if (!r.can_approve) return null;
  if (r.status === "pending_approval") {
    return <>
      <Button variant="accent" onClick={() => setOpen(true)}><CheckCircle2 className="h-4 w-4" />Approve</Button>
      {open && <ApproveDialog r={r} onClose={() => setOpen(false)} />}
    </>;
  }
  if (r.status === "approved") {
    return (
      <ConfirmButton size="md" variant="accent" title="Publish review" confirmLabel="Publish"
        message={<>The employee will be notified and can see the final rating <span className="font-medium">{r.final_rating} — {r.final_rating_label}</span>, the breakdown and the manager's feedback. Publication cannot be undone.</>}
        onConfirm={() => publish.mutateAsync(undefined)}>Publish</ConfirmButton>
    );
  }
  return null;
}

function ApproveDialog({ r, onClose }: { r: any; onClose: () => void }) {
  const calc: number | null = r.calculated_rating ?? null;
  const [rating, setRating] = useState<string>(String(calc ?? r.manager_review?.proposed_rating ?? 3));
  const [justification, setJustification] = useState("");
  const [err, setErr] = useState("");
  const approve = useAction((b: any) => post(`/performance/reviews/${r.id}/approve`, b), {
    success: "Review approved", invalidate: [reviewKey(r), ["cycle-reviews"], ["perf-cycles"], ["perf-dashboard"]], onSuccess: onClose,
  });
  const needsJust = calc == null || Number(rating) !== calc;
  const submit = () => {
    if (needsJust && !justification.trim()) return setErr(calc == null ? "No component has evidence; a justification is required" : "Explain why the final rating differs from the calculated rating");
    setErr("");
    approve.mutate({ final_rating: Number(rating), justification: justification.trim() || null });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Approve review"
      description="Approval freezes the score breakdown. You can publish the review to the employee afterwards."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={approve.isPending} onClick={submit}>Approve</Button></>}>
      <div className="space-y-4">
        <div className="grid grid-cols-2 gap-3 rounded-md bg-slate-50 p-3 text-sm">
          <div><div className="text-xs text-slate-500">Calculated</div>{calc ? <RatingBadge rating={calc} /> : "N/A"} <span className="text-xs text-slate-500">score {num(r.calculated_score, 2)}</span></div>
          <div><div className="text-xs text-slate-500">Manager proposed</div><RatingBadge rating={r.manager_review?.proposed_rating} /></div>
        </div>
        <Field label="Final rating">
          <Select value={rating} onChange={(e) => setRating(e.target.value)}>
            {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} — {RATING_LABELS[n]}{n === calc ? " (calculated)" : ""}</option>)}
          </Select>
        </Field>
        <Field label={needsJust ? "Justification *" : "Justification"} error={err}
          hint={needsJust ? "Required because the final rating differs from the calculated rating" : undefined}>
          <Textarea value={justification} onChange={(e) => setJustification(e.target.value)} />
        </Field>
      </div>
    </Dialog>
  );
}

// ---------------------------------------------------------------- disputes

export function DisputeSection({ r }: { r: any }) {
  const [reason, setReason] = useState("");
  const [resolving, setResolving] = useState<any | null>(null);
  const raise = useAction((b: any) => post(`/performance/reviews/${r.id}/disputes`, b), {
    success: "Dispute raised", invalidate: [reviewKey(r), ["my-performance"]], onSuccess: () => setReason(""),
  });
  const disputes: any[] = r.disputes ?? [];
  const hasOpen = disputes.some((d) => d.status === "open");
  const canRaise = r.is_self && r.status === "published" && !hasOpen;
  if (!disputes.length && !canRaise) return null;
  const tooShort = reason.trim().length < 10;
  return (
    <Card>
      <CardHeader title="Disputes" description="The original published rating is always preserved. If a dispute is upheld, the revised rating is recorded separately alongside it." />
      {disputes.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {disputes.map((d) => (
            <li key={d.id} className="space-y-1 px-5 py-3 text-sm">
              <div className="flex items-center gap-2">
                <StatusBadge status={d.status === "upheld" ? "approved" : d.status === "open" ? "pending" : "rejected"} label={d.status} />
                <span className="text-xs text-slate-400">Raised {fmtDateTime(d.created_at)}</span>
                {r.can_approve && d.status === "open" && <Button size="sm" variant="secondary" className="ml-auto" onClick={() => setResolving(d)}>Resolve</Button>}
              </div>
              <p className="whitespace-pre-wrap text-slate-700">{d.reason}</p>
              {d.status !== "open" && (
                <div className="rounded bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700">
                  {d.status === "upheld" && <div>Revised rating: <RatingBadge rating={d.revised_rating} /> (original {r.final_rating ?? "—"} preserved)</div>}
                  {d.resolution_note && <div className="mt-0.5">{d.resolution_note}</div>}
                  <div className="mt-0.5 text-slate-400">Resolved {fmtDateTime(d.resolved_at)}</div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {canRaise && (
        <div className="space-y-2 border-t border-slate-100 p-4">
          <Field label="Raise a dispute" hint={`Explain which part of the review you disagree with and why (at least 10 characters${tooShort ? `, ${reason.trim().length}/10` : ""}).`}>
            <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={4000} />
          </Field>
          <div className="flex justify-end">
            <ConfirmButton size="sm" title="Raise dispute" confirmLabel="Raise dispute" disabled={tooShort}
              message="Your approver will be notified and will review the dispute. Only one dispute can be open at a time."
              onConfirm={() => raise.mutateAsync({ reason: reason.trim() })}>Raise dispute</ConfirmButton>
          </div>
        </div>
      )}
      {resolving && <ResolveDialog r={r} d={resolving} onClose={() => setResolving(null)} />}
    </Card>
  );
}

function ResolveDialog({ r, d, onClose }: { r: any; d: any; onClose: () => void }) {
  const [status, setStatus] = useState("rejected");
  const [revised, setRevised] = useState(String(r.final_rating ?? 3));
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const resolve = useAction((b: any) => post(`/performance/disputes/${d.id}/resolve`, b), {
    success: "Dispute resolved", invalidate: [reviewKey(r)], onSuccess: onClose,
  });
  const submit = () => {
    if (note.trim().length < 5) return setErr("Resolution note must be at least 5 characters");
    setErr("");
    resolve.mutate({ status, resolution_note: note.trim(), revised_rating: status === "upheld" ? Number(revised) : null });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Resolve dispute"
      description="The published rating is not edited. An upheld dispute records the revised rating in the dispute and rating history."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={resolve.isPending} onClick={submit}>Resolve</Button></>}>
      <div className="space-y-4">
        <p className="rounded bg-slate-50 px-3 py-2 text-sm text-slate-700">{d.reason}</p>
        <Field label="Decision">
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="rejected">Reject — the published rating stands</option>
            <option value="upheld">Uphold — record a revised rating</option>
          </Select>
        </Field>
        {status === "upheld" && (
          <Field label="Revised rating">
            <Select value={revised} onChange={(e) => setRevised(e.target.value)}>
              {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} — {RATING_LABELS[n]}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Resolution note *" error={err}><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      </div>
    </Dialog>
  );
}
