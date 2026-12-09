/** Helpers shared by the organization/admin pages. */
import { DataPagination } from "@/components/ui/pagination";
import { Plus, Trash2 } from "lucide-react";
import { Button, Input, Select } from "@/components/ui";
import { PROFICIENCY } from "@/utils";
import { useProficiencyLevels } from "@/hooks/useApi";

export const splitTags = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
export const joinTags = (a?: string[] | null) => (a ?? []).join(", ");
export const splitLines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** Format a number or show an em dash when the value is missing. */
export const num = (v?: number | null, digits = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : digits ? v.toFixed(digits) : String(v);

export const USER_STATUSES = ["active", "invited", "pending_verification", "pending_approval", "inactive", "rejected"];

/** Proficiency level names (configured levels first, built-in fallback). */
export function useLevelNames() {
  const lv = useProficiencyLevels();
  return (n?: number | null) => {
    if (!n) return "—";
    const found = lv.data?.find((x: any) => x.level === n);
    return found?.name ?? PROFICIENCY[n] ?? String(n);
  };
}

export function LevelSelect({ value, onChange, allowEmpty, emptyLabel = "—", className, ariaLabel = "Level" }: {
  value: number | null | ""; onChange: (v: number | null) => void; allowEmpty?: boolean; emptyLabel?: string; className?: string;
  /** Accessible name; the default suits a select inside an already labelled field. */
  ariaLabel?: string;
}) {
  const name = useLevelNames();
  return (
    <Select className={className} aria-label={ariaLabel} value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      {allowEmpty && <option value="">{emptyLabel}</option>}
      {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n} · {name(n)}</option>)}
    </Select>
  );
}

export type CompRow = { skill_id: number | null; required_level: number; weight: number };

/** Editable list of {skill, required level, weight}. */
export function CompetencyEditor({ rows, onChange, skills }: { rows: CompRow[]; onChange: (r: CompRow[]) => void; skills: { id: number; name: string }[] }) {
  const set = (i: number, patch: Partial<CompRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div className="space-y-2">
      {rows.length === 0 && <p className="text-sm text-slate-500">No competencies yet.</p>}
      {rows.length > 0 && (
        <div className="grid grid-cols-[1fr_170px_90px_32px] gap-2 text-xs font-medium text-slate-500">
          <span>Skill</span><span>Required level</span><span>Weight</span><span />
        </div>
      )}
      {rows.map((r, i) => (
        <div key={i} className="grid grid-cols-[1fr_170px_90px_32px] items-center gap-2">
          <Select aria-label={`Skill, row ${i + 1}`} value={r.skill_id ?? ""} onChange={(e) => set(i, { skill_id: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Select skill…</option>
            {skills.map((s) => (
              <option key={s.id} value={s.id} disabled={rows.some((x, j) => j !== i && x.skill_id === s.id)}>{s.name}</option>
            ))}
          </Select>
          <LevelSelect ariaLabel={`Required level, row ${i + 1}`} value={r.required_level} onChange={(v) => set(i, { required_level: v ?? 3 })} />
          <Input aria-label={`Weight, row ${i + 1}`} type="number" min={0.1} max={100} step={0.1} value={r.weight} onChange={(e) => set(i, { weight: Number(e.target.value) })} />
          <Button variant="ghost" size="icon" aria-label="Remove" onClick={() => onChange(rows.filter((_, j) => j !== i))}>
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      <Button variant="secondary" size="sm" onClick={() => onChange([...rows, { skill_id: null, required_level: 3, weight: 1 }])}>
        <Plus className="h-3.5 w-3.5" /> Add competency
      </Button>
    </div>
  );
}

/** Returns an error message when competency rows are incomplete, else null. */
export function validateCompetencies(rows: CompRow[]): string | null {
  if (rows.some((r) => !r.skill_id)) return "Select a skill for every row";
  if (rows.some((r) => !(r.weight > 0 && r.weight <= 100))) return "Weights must be greater than 0 and at most 100";
  if (new Set(rows.map((r) => r.skill_id)).size !== rows.length) return "Each skill can only appear once";
  return null;
}

/** Legacy name for the shared pagination bar. */
export function Pagination(props: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  return <DataPagination {...props} />;
}

/** Compact rendering of a JSON value. */
export function JsonBlock({ value }: { value: unknown }) {
  if (value === null || value === undefined) return <span className="text-slate-400">—</span>;
  return (
    <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-50 p-2 font-mono text-[11px] leading-relaxed text-slate-700">
      {JSON.stringify(value, null, 1)}
    </pre>
  );
}

/** Inline message for mutation errors (useAction also toasts them). */
export function InlineError({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof Error ? error.message : String(error);
  return <div className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{msg}</div>;
}
