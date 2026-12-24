import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, History, Layers, ListChecks, Plus, RefreshCw, TrendingDown } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, Dialog, EmptyState, ErrorBox, Field, Loading, PageHeader, Select, StatCard, StatGrid, Table, TBody, Td,
  Textarea, Th, THead,
} from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useProficiencyLevels, useSkills } from "@/hooks/useApi";
import { cn, fmtDate, fmtDateTime, PROFICIENCY, titleCase } from "@/utils";
import { num } from "@/components/shared/performance";
import { SkillSources } from "@/features/skills/SkillSources";
import { skillsApi, type MatrixRow } from "@/features/skills/api";
import { SkillHistoryChart, SkillIntelligenceTable, StrengthsAndWeaknesses } from "@/features/skills/components";

export default function MySkills() {
  const { me } = useAuth();
  const uid = me?.user.id;
  const matrix = useQuery({ queryKey: ["my-skills", uid], enabled: !!uid, queryFn: () => skillsApi.matrix(uid!) });
  const [history, setHistory] = useState<MatrixRow | null>(null);
  const levels = useProficiencyLevels();
  const [rating, setRating] = useState<any | null>(null);
  const [viewing, setViewing] = useState<any | null>(null);
  const rows = matrix.data ?? [];
  const required = rows.filter((r) => r.required_level);

  return (
    <div>
      <PageHeader title="My skills"
        description="Your required skills, current official level and the evidence behind it. Self-ratings are recorded for discussion; the official level changes only with assessed or verified-work evidence and an authorised rating."
        actions={<Button variant="secondary" onClick={() => setRating({})}><Plus className="h-4 w-4" />Rate a skill</Button>} />

      <div className="mb-4"><SkillSources own /></div>
      {matrix.isLoading ? <Loading /> : matrix.error ? <ErrorBox error={matrix.error} /> : (
        <>
          <StatGrid className="mb-4">
            <StatCard icon={<ListChecks />} label="Required skills" value={required.length} />
            <StatCard icon={<CheckCircle2 />} label="Meeting requirement" value={required.filter((r) => (r.current_level ?? 0) >= (r.required_level ?? 0)).length} tone="good" />
            <StatCard icon={<TrendingDown />} label="With a gap" value={required.filter((r) => r.gap > 0).length} tone={required.some((r) => r.gap > 0) ? "warn" : "default"} />
            <StatCard icon={<RefreshCw />} label="Reassessment due" value={rows.filter((r) => r.reassessment_due).length} tone={rows.some((r) => r.reassessment_due) ? "warn" : "default"} />
          </StatGrid>
          {uid && rows.length > 0 && <div className="mb-4"><StrengthsAndWeaknesses uid={uid} /></div>}
          <Card className="mb-4">
            <CardHeader title="Skill matrix" description="Pips show the official current level; the outlined pip marks the required level. Completing learning never changes the official level by itself." />
            {!rows.length ? <EmptyState icon={<ListChecks />} title="No skills on your profile yet" description="Required skills appear once your department or designation has competencies configured." /> : (
              <SkillIntelligenceTable rows={rows} renderAction={(r) => <>
                <Button size="sm" variant="ghost" onClick={() => setHistory(r)}>History</Button>
                <Button size="sm" variant="ghost" onClick={() => setRating(r)}>Self-rate</Button>
                <Button size="sm" variant="ghost" onClick={() => setViewing(r)}>Evidence</Button>
              </>} />
            )}
          </Card>
        </>
      )}

      <Card>
        <CardHeader title="Proficiency levels" description="What each level means" />
        {levels.isLoading ? <Loading /> : !levels.data?.length ? <EmptyState icon={<Layers />} title="No level descriptions configured" /> : (
          <ul className="divide-y divide-slate-100">
            {levels.data.map((l) => (
              <li key={l.level} className="flex gap-4 px-5 py-2.5 text-sm">
                <span className="w-36 shrink-0 font-medium text-slate-900">{l.level} · {l.name}</span>
                <span className="text-slate-600">{l.description}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {rating && uid && <SelfRateDialog uid={uid} row={rating} levels={levels.data ?? []} existing={rows} onClose={() => setRating(null)} />}
      {viewing && uid && <EvidenceDialog uid={uid} row={viewing} onClose={() => setViewing(null)} />}
      {history && uid && <HistoryDialog uid={uid} row={history} onClose={() => setHistory(null)} />}
    </div>
  );
}

function SelfRateDialog({ uid, row, levels, existing, onClose }: { uid: number; row: any; levels: any[]; existing: any[]; onClose: () => void }) {
  const skills = useSkills();
  const [skillId, setSkillId] = useState<string>(row.skill_id ? String(row.skill_id) : "");
  const current = existing.find((r) => String(r.skill_id) === skillId);
  const [level, setLevel] = useState<number | null>(row.self_rating ?? null);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const save = useAction((b: any) => post(`/employees/${uid}/skills/${skillId}/rating`, b), {
    success: "Self-rating recorded", invalidate: [["my-skills", uid], ["dashboard-me"]], onSuccess: onClose,
  });
  const submit = () => {
    if (!skillId) return setErr("Choose a skill");
    if (!level) return setErr("Choose a level");
    setErr("");
    save.mutate({ rating_type: "self", level, reason: reason.trim() || null });
  };
  const levelList = levels.length ? levels : [1, 2, 3, 4, 5].map((n) => ({ level: n, name: PROFICIENCY[n], description: "" }));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={row.skill ? `Self-rate: ${row.skill}` : "Rate a skill"}
      description="Your self-rating is recorded with its history and shown to your manager. It does not change your official level."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>Save rating</Button></>}>
      <div className="space-y-4">
        {!row.skill_id && (
          <Field label="Skill">
            <Select value={skillId} onChange={(e) => { setSkillId(e.target.value); setLevel(null); }}>
              <option value="">Select…</option>
              {skills.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </Field>
        )}
        {current && (
          <div className="rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
            Required {current.required_level ?? "n/a"} · official {current.current_level ?? "unrated"} · your last self-rating {current.self_rating ?? "none"}
          </div>
        )}
        <div className="space-y-1.5">
          {levelList.map((l) => (
            <label key={l.level} className={cn("flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 text-sm",
              level === l.level ? "border-accent-500 bg-accent-50" : "border-slate-200 hover:bg-slate-50")}>
              <input type="radio" name="level" className="mt-0.5" checked={level === l.level} onChange={() => setLevel(l.level)} />
              <span><span className="font-medium">{l.level} · {l.name}</span>{l.description && <span className="block text-xs text-slate-600">{l.description}</span>}</span>
            </label>
          ))}
        </div>
        <Field label="Why this level? (optional)"><Textarea value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        {err && <p className="text-xs text-red-600">{err}</p>}
      </div>
    </Dialog>
  );
}

function HistoryDialog({ uid, row, onClose }: { uid: number; row: MatrixRow; onClose: () => void }) {
  const q = useQuery({ queryKey: ["skill-history", uid, row.skill_id], queryFn: () => skillsApi.history(uid, row.skill_id) });
  const series = q.data?.skills[0];
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} title={`${row.skill} — history`}
      description="Official level changes (left axis) and assessment scores (right axis) over time.">
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !series ? <EmptyState icon={<History />} title="No history yet" /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <div><div className="text-xs text-slate-500">Current</div>{series.current_level ?? "Unrated"}</div>
            <div><div className="text-xs text-slate-500">Previous</div>{series.previous_level ?? "—"}</div>
            <div><div className="text-xs text-slate-500">Improvement</div>{series.improvement_pct != null ? `${series.improvement_pct > 0 ? "+" : ""}${series.improvement_pct}%` : "—"}</div>
            <div><div className="text-xs text-slate-500">Next reassessment</div>{row.next_reassessment_date ? fmtDate(row.next_reassessment_date) : "After first assessment"}</div>
          </div>
          <SkillHistoryChart series={series} />
        </div>
      )}
    </Dialog>
  );
}

const SOURCE_TONE: Record<string, any> = { assessment: "blue", work: "green", development: "teal", manager: "amber", review: "slate" };

function EvidenceDialog({ uid, row, onClose }: { uid: number; row: any; onClose: () => void }) {
  const q = useQuery({ queryKey: ["skill-evidence", uid, row.skill_id], queryFn: () => get<any>(`/employees/${uid}/skills/${row.skill_id}/evidence`) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`${row.skill} — evidence & history`} wide>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <div><div className="text-xs text-slate-500">Official level</div>{row.current_level ? `${row.current_level} · ${PROFICIENCY[row.current_level]}` : "Unrated"}</div>
            <div><div className="text-xs text-slate-500">Required</div>{row.required_level ?? "n/a"}</div>
            <div><div className="text-xs text-slate-500">Assessment average</div>{row.assessment_average != null ? `${num(row.assessment_average)}%` : "—"}</div>
            <div><div className="text-xs text-slate-500">Verified work quality</div>{row.verified_work_quality != null ? `${num(row.verified_work_quality, 2)}/5` : "—"}</div>
          </div>
          <div>
            <div className="mb-2 text-sm font-semibold text-slate-900">Evidence</div>
            {!q.data.evidence.length ? <p className="text-sm text-slate-400">No evidence recorded yet.</p> : (
              <Table>
                <THead><Th>When</Th><Th>Source</Th><Th>Score</Th><Th>Note</Th><Th>Recorded by</Th></THead>
                <TBody>
                  {q.data.evidence.map((e: any) => (
                    <tr key={e.id}>
                      <Td className="whitespace-nowrap text-xs">{fmtDateTime(e.at)}</Td>
                      <Td><Badge tone={SOURCE_TONE[e.source_type] ?? "slate"}>{titleCase(e.source_type)}</Badge></Td>
                      <Td className="tabular-nums">{e.score != null ? num(e.score) : "—"}</Td>
                      <Td className="text-xs">{e.note ?? "—"}</Td>
                      <Td className="text-xs">{e.recorded_by_name ?? "System"}</Td>
                    </tr>
                  ))}
                </TBody>
              </Table>
            )}
          </div>
          <div>
            <div className="mb-2 text-sm font-semibold text-slate-900">Rating history</div>
            {!q.data.history.length ? <p className="text-sm text-slate-400">No ratings recorded yet.</p> : (
              <Table>
                <THead><Th>When</Th><Th>Type</Th><Th>Change</Th><Th>Reason</Th><Th>Rater</Th></THead>
                <TBody>
                  {q.data.history.map((h: any) => (
                    <tr key={h.id}>
                      <Td className="whitespace-nowrap text-xs">{fmtDateTime(h.at)}</Td>
                      <Td><Badge tone={h.rating_type === "official" ? "navy" : h.rating_type === "manager" ? "amber" : "slate"}>{titleCase(h.rating_type)}</Badge></Td>
                      <Td className="tabular-nums">{h.old_level ?? "—"} → {h.new_level}</Td>
                      <Td className="text-xs">{h.reason ?? "—"}</Td>
                      <Td className="text-xs">{h.rater_name ?? "—"}</Td>
                    </tr>
                  ))}
                </TBody>
              </Table>
            )}
          </div>
        </div>
      )}
    </Dialog>
  );
}
