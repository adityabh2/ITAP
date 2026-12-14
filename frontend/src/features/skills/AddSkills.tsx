/**
 * "+ Add skills": pick several skills for a department or a designation in one go. Search the catalogue, narrow by
 * category, tick as many as needed, add a skill that does not exist yet by typing its name, choose one required
 * level and weight for the batch, and save them together. Skills already required there are shown ticked and locked.
 */
import { useMemo, useState } from "react";
import { Plus, Search } from "lucide-react";
import { Badge, Button, Dialog, Field, Input, Select } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAction, useSkillCategories, useSkills } from "@/hooks/useApi";
import { InlineError, LevelSelect } from "@/components/shared/organization";

type Skill = { id: number; name: string; category_id?: number | null; is_active?: boolean };

export function AddSkillsDialog({ kind, ownerId, ownerName, existingIds, open, onClose, invalidate }: {
  kind: "department" | "designation"; ownerId: number | null | undefined; ownerName?: string; existingIds: number[];
  open: boolean; onClose: () => void; invalidate: unknown[][];
}) {
  const skills = useSkills();
  const categories = useSkillCategories();
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [picked, setPicked] = useState<number[]>([]);
  const [fresh, setFresh] = useState<string[]>([]);
  const [level, setLevel] = useState(3);
  const [weight, setWeight] = useState("1");
  const [err, setErr] = useState<string | null>(null);

  const all: Skill[] = useMemo(() => {
    const d: any = skills.data;
    return (Array.isArray(d) ? d : d?.items ?? []).filter((s: Skill) => s.is_active !== false);
  }, [skills.data]);
  const term = q.trim().toLowerCase();
  const shown = all.filter((s) => (!category || String(s.category_id ?? "") === category) && (!term || s.name.toLowerCase().includes(term)));
  const typed = q.trim().replace(/\s+/g, " ");
  const canCreate = !!typed && !all.some((s) => s.name.toLowerCase() === typed.toLowerCase()) && !fresh.some((n) => n.toLowerCase() === typed.toLowerCase());
  const has = new Set(existingIds);
  const count = picked.length + fresh.length;

  const reset = () => { setQ(""); setCategory(""); setPicked([]); setFresh([]); setLevel(3); setWeight("1"); setErr(null); };
  const close = () => { reset(); onClose(); };
  const save = useAction((body: any) => post<{ added: number; already: number; created: string[] }>(`/${kind}s/${ownerId}/skills`, body), {
    success: (r: any) => `${r.added} ${r.added === 1 ? "skill" : "skills"} added${r.created?.length ? ` (${r.created.length} new in the catalogue)` : ""}`,
    invalidate: [...invalidate, ["skills"]], onSuccess: close,
  });
  const submit = () => {
    const w = Number(weight);
    if (!count) return setErr("Tick at least one skill, or add a new one");
    if (!(w > 0 && w <= 100)) return setErr("The weight must be greater than 0 and at most 100");
    setErr(null);
    save.mutate({ skills: [...picked.map((id) => ({ skill_id: id })), ...fresh.map((name) => ({ name }))],
      category_id: category ? Number(category) : null, required_level: level, weight: w });
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()} title={`Add skills${ownerName ? ` · ${ownerName}` : ""}`} wide
      description={kind === "department" ? "Skills expected of everyone in this department. A designation can ask for more, or for a higher level."
        : "Skills this designation needs. They take precedence over the department's requirement for the same skill."}
      footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
        <Button onClick={submit} loading={save.isPending} disabled={!count}>{count ? `Add ${count} ${count === 1 ? "skill" : "skills"}` : "Add skills"}</Button></>}>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        <div className="relative sm:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" aria-hidden />
          <Input className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search skills, or type a new one" aria-label="Search skills" autoFocus />
        </div>
        <Select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
          <option value="">All categories</option>
          {(categories.data ?? []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
      </div>
      {canCreate && (
        <button type="button" onClick={() => { setFresh([...fresh, typed]); setQ(""); }}
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-dashed border-accent-300 bg-accent-50/60 px-3 py-1.5 text-sm font-medium text-accent-800 hover:bg-accent-50">
          <Plus className="h-4 w-4" /> Add “{typed}” as a new skill
        </button>
      )}
      {fresh.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {fresh.map((n) => (
            <Badge key={n} tone="green" className="gap-1">{n} <span className="text-[10px]">new</span>
              <button type="button" aria-label={`Remove ${n}`} className="ml-0.5 font-bold" onClick={() => setFresh(fresh.filter((x) => x !== n))}>×</button></Badge>
          ))}
        </div>
      )}
      <ul className="mt-3 max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
        {skills.isLoading ? <li className="px-3 py-4 text-sm text-slate-500">Loading skills…</li>
          : !shown.length ? <li className="px-3 py-4 text-sm text-slate-500">{all.length ? "No skill matches. Type its name above to add it." : "The skill catalogue is empty. Type a name above to add the first skill."}</li>
          : shown.map((s) => {
            const locked = has.has(s.id);
            const on = locked || picked.includes(s.id);
            return (
              <li key={s.id}>
                <label className={`flex items-center gap-3 px-3 py-2 ${locked ? "opacity-60" : "cursor-pointer hover:bg-slate-50"}`}>
                  <input type="checkbox" className="h-4 w-4 accent-[var(--brand)]" checked={on} disabled={locked}
                    onChange={() => setPicked(on ? picked.filter((x) => x !== s.id) : [...picked, s.id])} />
                  <span className="min-w-0 flex-1 truncate text-sm text-slate-800">{s.name}</span>
                  {locked && <span className="text-xs text-slate-500">already required</span>}
                </label>
              </li>
            );
          })}
      </ul>
      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Required level for these skills"><LevelSelect value={level} onChange={(v) => setLevel(v ?? 3)} ariaLabel="Required level" /></Field>
        <Field label="Importance (weight)"><Input type="number" min={0.1} max={100} step={0.1} value={weight} onChange={(e) => setWeight(e.target.value)} aria-label="Weight" /></Field>
      </div>
      {err && <InlineError error={err} />}
      <InlineError error={save.error} />
    </Dialog>
  );
}
