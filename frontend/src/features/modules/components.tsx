/** Shared pieces for learning / work modules: the create/edit form, topic + subtopic editors and the module card. */
import { Boxes, FileText, Plus, Users, X } from "lucide-react";
import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Badge, Button, Card, Checkbox, Dialog, DialogClose, Field, Input, MoreOptions, SearchField, StatusBadge, Textarea } from "@/components/ui";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { post, put } from "@/services/api-client";
import { useAction, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { cn, fmtDate } from "@/utils";
import type { TopicNode } from "@/features/modules/api";

export type WorkModule = {
  id: number; user_id: number; owner_name: string; department?: string | null; name: string; description?: string | null;
  objectives?: string | null; skill_id?: number | null; skill?: string | null; skills?: { id: number; name: string }[];
  topics: string[]; topic_tree?: TopicNode[]; status: "pending" | "active" | "paused" | "archived";
  auto_generate: number; generation_requested: number; question_counts: { draft: number; active: number; total: number };
  material_count?: number; assignment_count?: number;
  /** Files read successfully / all uploaded files; people the module reaches now. */
  files_ready?: number; files_total?: number; people_count?: number;
  topic_skills?: Record<string, number[]>; objectives_list?: string[];
  created_at: string; approved_at?: string | null;
};

/** Type a value and press Enter or comma to add it as a chip. */
export function TopicInput({ value, onChange, max = 20, maxLength = 80, placeholder, ariaLabel = "Add a topic" }: {
  value: string[]; onChange: (v: string[]) => void; max?: number; maxLength?: number; placeholder?: string; ariaLabel?: string;
}) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const t = draft.trim().replace(/,$/, "").slice(0, maxLength);
    if (t && !value.some((x) => x.toLowerCase() === t.toLowerCase()) && value.length < max) onChange([...value, t]);
    setDraft("");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    else if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
  };
  return (
    <div className="input flex min-h-[42px] flex-wrap items-center gap-1.5 py-1.5">
      {value.map((t) => (
        <span key={t} className="inline-flex items-center gap-1 rounded-full bg-accent-50 px-2 py-0.5 text-xs font-semibold text-accent-700">
          {t}
          <button type="button" onClick={() => onChange(value.filter((x) => x !== t))} aria-label={`Remove ${t}`} className="rounded-full hover:text-red-600">
            <X className="h-3 w-3" />
          </button>
        </span>
      ))}
      <input value={draft} onChange={(e) => setDraft(e.target.value)} onKeyDown={onKey} onBlur={add} aria-label={ariaLabel}
        placeholder={placeholder ?? (value.length ? "Add another…" : "e.g. invoice retries, idempotency keys")} className="min-w-[160px] flex-1 bg-transparent text-sm outline-none" />
    </div>
  );
}

/** Optional subtopics for each topic. */
export function SubtopicEditor({ topics, value, onChange }: { topics: string[]; value: Record<string, string[]>; onChange: (v: Record<string, string[]>) => void }) {
  if (!topics.length) return <p className="text-xs text-slate-500">Add topics first.</p>;
  return (
    <div className="space-y-2">
      {topics.map((t) => (
        <div key={t} className="grid grid-cols-1 items-start gap-1 sm:grid-cols-[160px_1fr] sm:gap-3">
          <div className="pt-2 text-sm font-medium text-slate-700">{t}</div>
          <TopicInput value={value[t] ?? []} maxLength={120} placeholder="Subtopics (optional)"
            onChange={(v) => onChange({ ...value, [t]: v })} />
        </div>
      ))}
    </div>
  );
}

/** Create or edit a module. `forOthers` shows an owner picker (managers). */
export function ModuleDialog({ open, onOpenChange, module, forOthers, invalidate }: {
  open: boolean; onOpenChange: (o: boolean) => void; module?: WorkModule | null; forOthers?: boolean; invalidate: unknown[][];
}) {
  const skills = useSkills();
  const people = useEmployeeOptions();
  const [name, setName] = useState(module?.name ?? "");
  const [description, setDescription] = useState(module?.description ?? "");
  const [objectives, setObjectives] = useState(module?.objectives ?? "");
  const [skillId, setSkillId] = useState(module?.skill_id ? String(module.skill_id) : "");
  const [extraSkills, setExtraSkills] = useState<number[]>(() => (module?.skills ?? []).map((s) => s.id).filter((id) => id !== module?.skill_id));
  const [topics, setTopics] = useState<string[]>(module?.topics ?? []);
  const [subtopics, setSubtopics] = useState<Record<string, string[]>>(() =>
    Object.fromEntries((module?.topic_tree ?? []).filter((t) => t.subtopics.length).map((t) => [t.name, t.subtopics])));
  const [owner, setOwner] = useState("");
  const [newSkills, setNewSkills] = useState<string[]>([]);
  const [auto, setAuto] = useState(String(module?.auto_generate ?? (forOthers ? 10 : 0)));
  const save = useAction((body: any) => (module ? put(`/modules/${module.id}`, body) : post("/modules", body)), {
    success: module ? "Module updated" : "Module created",
    invalidate: invalidate as any, onSuccess: () => { saved.current = true; onOpenChange(false); },
  });
  const [errs, setErrs] = useState<{ name?: string; topics?: string }>({});
  const nameErr = (v: string) => (v.trim().length >= 2 ? undefined : "At least 2 characters");
  const primary = skillId ? Number(skillId) : null;
  const current = { name, description, objectives, skillId, extraSkills, topics, subtopics, owner, newSkills, auto };
  const [base] = useState(current);
  const saved = useRef(false);
  const dirty = !saved.current && isDirty(base, current);
  const submit = () => {
    const e = { name: nameErr(name), topics: topics.length ? undefined : "Add at least one topic" };
    setErrs(e);
    if (e.name || e.topics) {
      if (e.name) document.getElementById("module-name")?.focus();
      else document.getElementById("module-topics")?.querySelector<HTMLElement>("input")?.focus();
      return;
    }
    save.mutate({
    name: name.trim(), description: description.trim() || null, objectives: objectives.trim() || null,
    skill_id: primary, skill_ids: [...(primary ? [primary] : []), ...extraSkills.filter((s) => s !== primary)], topics,
    ...(newSkills.length ? { skill_names: newSkills } : {}),
    subtopics: Object.fromEntries(topics.filter((t) => subtopics[t]?.length).map((t) => [t, subtopics[t]])),
    ...(forOthers && owner ? { user_id: Number(owner) } : {}),
    ...(forOthers ? { auto_generate: Math.max(0, Math.min(50, Number(auto) || 0)) } : {}),
    });
  };
  const skillOpts = (skills.data ?? []).map((s: any) => ({ value: s.id, label: s.name }));
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={module ? "Edit module" : "Add a module"} dirty={dirty}
      description="A module is an area of work or learning. Questions are generated from its topics and material; assignments add it to people's learning."
      footer={<>
        <DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose>
        <Button loading={save.isPending} onClick={submit}>{module ? "Save" : "Add module"}</Button>
      </>}>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          {forOthers && !module && (
            <SearchField label="Owner" hint="Leave empty to add it for yourself." emptyLabel="Me"
              options={(people.data ?? []).map((p: any) => ({ value: p.id, label: p.full_name, hint: p.email }))}
              value={owner ? Number(owner) : null} onChange={(v) => setOwner(v ? String(v) : "")} />
          )}
          <Field label="Module name" error={errs.name}><Input id="module-name" value={name} placeholder="e.g. Billing API" maxLength={200}
            onChange={(e) => { setName(e.target.value); if (errs.name) setErrs((x) => ({ ...x, name: nameErr(e.target.value) })); }}
            onBlur={() => setErrs((x) => ({ ...x, name: nameErr(name) }))} /></Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <SearchField label="Primary skill" options={skillOpts} value={skillId ? Number(skillId) : null} onChange={(v) => setSkillId(v ? String(v) : "")} />
            {forOthers && (
              <Field label="Questions on approval" hint="0 = none. Drafts for review.">
                <Input type="number" min={0} max={50} value={auto} onChange={(e) => setAuto(e.target.value)} />
              </Field>
            )}
          </div>
          <MoreOptions label="More details" open={!!(description || objectives || extraSkills.length || newSkills.length) || undefined}>
          <Field label="What it covers"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="One or two sentences about the module." /></Field>
          <Field label="Learning objectives" hint="What someone should be able to do after completing it.">
            <Textarea value={objectives} onChange={(e) => setObjectives(e.target.value)} maxLength={5000} />
          </Field>
          <Field label="Other skills this module teaches">
            <div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-slate-200 p-2">
              {(skills.data ?? []).filter((s: any) => s.id !== primary).map((s: any) => (
                <div key={s.id}>
                  <Checkbox label={s.name} checked={extraSkills.includes(s.id)}
                    onChange={(v) => setExtraSkills(v ? [...extraSkills, s.id] : extraSkills.filter((x) => x !== s.id))} />
                </div>
              ))}
              {!skills.data?.length && <p className="text-xs text-slate-500">No skills defined.</p>}
            </div>
          </Field>
          <Field label="Skills by name" hint={forOthers ? "Existing skills are matched by name; new names create the skill." : "Existing skill names only."}>
            <TopicInput value={newSkills} onChange={setNewSkills} maxLength={150} placeholder="e.g. Refund handling" ariaLabel="Add a skill by name" />
          </Field>
          </MoreOptions>
        </div>
        <div className="space-y-4">
          <Field label="Topics" hint="Press Enter after each topic. 1–20 topics." error={errs.topics}>
            <div id="module-topics"><TopicInput value={topics} onChange={(v) => { setTopics(v); if (v.length) setErrs((x) => ({ ...x, topics: undefined })); }} /></div>
          </Field>
          <Field label="Subtopics">
            <SubtopicEditor topics={topics} value={subtopics} onChange={setSubtopics} />
          </Field>
        </div>
      </div>
    </Dialog>
  );
}

export function ModuleCard({ m, actions, showOwner }: { m: WorkModule; actions?: ReactNode; showOwner?: boolean }) {
  const c = m.question_counts;
  return (
    <Card hover className={cn("group flex flex-col p-4 transition duration-300 hover:-translate-y-0.5", m.status === "pending" && "border-amber-300")}>
      <div className="flex items-start gap-3">
        <span aria-hidden className={cn("grid h-10 w-10 shrink-0 place-items-center rounded-lg transition-transform duration-300 group-hover:scale-105",
          m.status === "pending" ? "bg-amber-50 text-amber-700" : m.status === "archived" ? "bg-slate-100 text-slate-500" : "bg-accent-50 text-accent-600")}><Boxes className="h-5 w-5" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate text-[15px] font-semibold text-slate-900">{m.name}</h3>
            <StatusBadge status={m.status === "pending" ? "pending_approval" : m.status} label={m.status === "pending" ? "awaiting approval" : undefined} />
          </div>
          <div className="text-xs text-slate-500">
            {showOwner && <>{m.owner_name}{m.department ? ` · ${m.department}` : ""} · </>}
            {m.skills?.length ? `${m.skills.map((s) => s.name).join(", ")} · ` : m.skill ? `${m.skill} · ` : ""}added {fmtDate(m.created_at)}
          </div>
        </div>
      </div>
      {m.description && <p className="mt-2 line-clamp-2 text-sm text-slate-600">{m.description}</p>}
      <div className="mt-3 flex flex-wrap gap-1.5">
        {m.topics.slice(0, 8).map((t) => <Badge key={t} tone="teal">{t}</Badge>)}
        {m.topics.length > 8 && <Badge>+{m.topics.length - 8}</Badge>}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs text-slate-500">
        <span><b className="figure text-sm font-semibold text-emerald-700">{c.active}</b> live questions</span>
        <span><b className="figure text-sm font-semibold text-amber-700">{c.draft}</b> drafts</span>
        {m.material_count != null && <span className="inline-flex items-center gap-1"><FileText className="h-3.5 w-3.5" />{m.material_count} materials</span>}
        {m.assignment_count != null && <span className="inline-flex items-center gap-1"><Users className="h-3.5 w-3.5" />{m.assignment_count} assignments</span>}
        {m.generation_requested > 0 && <span>Generating {m.generation_requested}…</span>}
      </div>
      {actions && <div className="mt-auto flex flex-wrap gap-2 pt-3">{actions}</div>}
    </Card>
  );
}

export function AddModuleButton({ onClick, label = "Add module" }: { onClick: () => void; label?: string }) {
  return <Button onClick={onClick}><Plus className="h-4 w-4" /> {label}</Button>;
}
