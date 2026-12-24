/** What the reader found, skill by skill, with the words it was found in. HR decides; a mention is never shown as proven. */
import { useState } from "react";
import { Check, Plus, RotateCcw, X } from "lucide-react";
import { Badge, Button, Dialog, EmptyState, Field, SearchSelect, Select } from "@/components/ui";
import { useSkills } from "@/hooks/useApi";
import { cn } from "@/utils";
import { CONFIDENCE, LEVELS, SOURCE, type ResumeSkill } from "./model";

export type SkillChange = { status?: ResumeSkill["status"]; skill_id?: number; add_to_catalogue?: boolean; level?: number };

export function SkillReview({ skills, editable, busy, onChange, onAdd }: {
  skills: ResumeSkill[]; editable: boolean; busy?: boolean; onChange: (id: number, c: SkillChange) => void; onAdd?: (skillId: number) => void;
}) {
  const [matching, setMatching] = useState<ResumeSkill | null>(null);
  const [target, setTarget] = useState<number | null>(null);
  const all = useSkills();
  const options = (all.data ?? []).filter((s) => s.is_active !== false).map((s) => ({ value: s.id, label: s.name }));
  const shut = () => { setMatching(null); setTarget(null); };
  return (
    <div>
      {!skills.length ? <EmptyState title="No skills found" description={editable ? "Add the skills you can see in the resume." : undefined} /> : (
        <ul className="divide-y divide-slate-100">
          {skills.map((s) => {
            const removed = s.status === "rejected";
            return (
              <li key={s.id} className={cn("px-5 py-3.5 transition-opacity", removed && "opacity-60")}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className={cn("text-sm font-semibold text-slate-900", removed && "line-through")}>{s.skill ?? s.name}</span>
                  {s.confidence && s.source !== "added" && <Badge tone={CONFIDENCE[s.confidence].tone}>{CONFIDENCE[s.confidence].label}</Badge>}
                  {s.source !== "explicit" && <Badge tone={s.source === "inferred" ? "amber" : "slate"}>{SOURCE[s.source]}</Badge>}
                  {!s.skill_id && !removed && <Badge tone="amber">Not in the catalogue</Badge>}
                  <span className="ml-auto flex items-center gap-1.5">
                    {s.status === "approved" && <span className="mr-1 text-xs font-medium text-emerald-700">Approved{s.reviewed_by ? ` by ${s.reviewed_by}` : ""}</span>}
                    {editable && (removed || s.status === "approved" ? (
                      <Button size="sm" variant="ghost" disabled={busy} aria-label={`Undo ${s.name}`} onClick={() => onChange(s.id, { status: "pending" })}><RotateCcw className="h-3.5 w-3.5" /> Undo</Button>
                    ) : <>
                      <Button size="sm" variant="ghost" disabled={busy} aria-label={`Remove ${s.name}`} onClick={() => onChange(s.id, { status: "rejected" })}><X className="h-3.5 w-3.5" /> Remove</Button>
                      {s.skill_id ? <Button size="sm" variant="secondary" disabled={busy} aria-label={`Approve ${s.name}`} onClick={() => onChange(s.id, { status: "approved" })}><Check className="h-3.5 w-3.5" /> Approve</Button>
                        : <Button size="sm" variant="secondary" disabled={busy} onClick={() => { setTarget(s.suggestion?.skill_id ?? null); setMatching(s); }}>Match…</Button>}
                    </>)}
                  </span>
                </div>
                {s.evidence && <p className="mt-1.5 border-l-2 border-slate-200 pl-3 text-sm text-slate-600">“{s.evidence}”{s.context && <span className="block text-xs text-slate-500">{s.context}</span>}</p>}
                {s.status === "approved" && editable && (
                  <label className="mt-2 inline-flex items-center gap-2 text-xs text-slate-600">Estimated level
                    <Select className="h-7 w-36 py-0 text-xs" value={s.level ?? ""} disabled={busy} onChange={(e) => e.target.value && onChange(s.id, { level: Number(e.target.value) })}>
                      <option value="">Not stated</option>{LEVELS.map((l, i) => <option key={l} value={i + 1}>{l}</option>)}
                    </Select>
                  </label>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {editable && onAdd && (
        <div className="flex items-center gap-2 border-t border-slate-100 px-5 py-3">
          <SearchSelect aria-label="Skill to add" className="w-64" placeholder="Add a skill…" allowEmpty={false} options={options.filter((o) => !skills.some((s) => s.skill_id === o.value))} value={null}
            onChange={(v) => { if (v) onAdd(v); }} /><Plus aria-hidden className="h-4 w-4 text-slate-400" />
        </div>
      )}
      <Dialog open={!!matching} onOpenChange={(o) => !o && shut()} title={`“${matching?.name ?? ""}” is not in your skill catalogue`} description="Match it to a skill you already have. Add a new one only if it is really different."
        footer={<><Button variant="secondary" onClick={() => { if (matching) onChange(matching.id, { status: "approved", add_to_catalogue: true }); shut(); }}>Add as a new skill</Button>
          <Button disabled={!target} onClick={() => { if (matching && target) onChange(matching.id, { status: "approved", skill_id: target }); shut(); }}>Use this skill</Button></>}>
        <Field label="Existing skill" hint={matching?.suggestion ? `Closest match: ${matching.suggestion.name}` : undefined}>
          <SearchSelect aria-label="Existing skill" allowEmpty={false} options={options} value={target} onChange={setTarget} />
        </Field>
      </Dialog>
    </div>
  );
}
