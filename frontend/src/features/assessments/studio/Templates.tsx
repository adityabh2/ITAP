/**
 * Template cards, the template grid (search + category filters), Preview and Customize dialogs.
 * Every action calls the real API: duplicate (POST …/duplicate), save (PUT), save as new (POST), restore default
 * (DELETE …/customisation), delete/archive (DELETE), restore from archive (POST …/unarchive).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive, BookOpen, Building2, ClipboardList, Clock, Copy, Cpu, Eye, GraduationCap, History, ListChecks, MoreHorizontal,
  Pencil, Route, RotateCcw, Search, ShieldCheck, SlidersHorizontal, Sparkles, Target, Trash2, Zap,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Badge, Button, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Input, Select, Skeleton, Textarea } from "@/components/ui";
import { del, get, post, put } from "@/services/api-client";
import { useSkills } from "@/hooks/useApi";
import { MultiPicker } from "@/components/shared/assessment";
import { useDebouncedValue } from "@/hooks/useDebounce";
import { cn, fmtDateTime } from "@/utils";
import {
  CATEGORIES, SCOPES, categoryLabel, cfgBody, levelLabel, mixCounts, qtypeLabel, templatesKey, toCfg, tone, useTemplateList,
  type Cfg, type Template,
} from "./api";
import { AdvancedSettings, DifficultyMix, Essentials, LevelPicker, QuestionTypes } from "./ConfigEditor";

const ICONS: Record<string, ReactNode> = {
  zap: <Zap />, target: <Target />, cpu: <Cpu />, book: <BookOpen />, graduation: <GraduationCap />, building: <Building2 />,
  route: <Route />, shield: <ShieldCheck />, sliders: <SlidersHorizontal />, clipboard: <ClipboardList />,
};

export function TemplateIcon({ t, size = "md" }: { t: Pick<Template, "icon" | "category">; size?: "sm" | "md" | "lg" }) {
  const dims = size === "lg" ? "h-12 w-12 rounded-2xl [&>svg]:h-6 [&>svg]:w-6" : size === "sm" ? "h-8 w-8 rounded-lg [&>svg]:h-4 [&>svg]:w-4" : "h-10 w-10 rounded-xl [&>svg]:h-5 [&>svg]:w-5";
  return <span className={cn("grid shrink-0 place-items-center bg-gradient-to-br text-white shadow-sm", tone(t.category).tile, dims)}>{ICONS[t.icon] ?? <ClipboardList />}</span>;
}

const invalidate = (qc: ReturnType<typeof useQueryClient>) => qc.invalidateQueries({ queryKey: templatesKey });

function Menu({ items }: { items: { label: string; icon: ReactNode; onClick: () => void; danger?: boolean }[] }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-label="More actions" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700">
        <MoreHorizontal className="h-4 w-4" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-9 z-20 w-44 animate-scale-in overflow-hidden rounded-xl border border-slate-200 bg-white py-1 shadow-overlay">
          {items.map((i) => (
            <button key={i.label} role="menuitem" type="button" onClick={() => { setOpen(false); i.onClick(); }}
              className={cn("flex w-full items-center gap-2 px-3 py-2 text-left text-sm [&>svg]:h-4 [&>svg]:w-4", i.danger ? "text-red-600 hover:bg-red-50" : "text-slate-700 hover:bg-slate-50")}>
              {i.icon}{i.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function TemplateCard({ t, onUse, onPreview, onEdit, style }: {
  t: Template; onUse: () => void; onPreview: () => void; onEdit: () => void; style?: React.CSSProperties;
}) {
  const qc = useQueryClient();
  const tn = tone(t.category);
  async function duplicate() {
    try {
      const d = await post<Template>(`/assessment-templates/${t.key}/duplicate`, { scope: "personal" });
      toast.success(`“${d.name}” added to My templates`);
      invalidate(qc);
    } catch (e) { toast.error((e as Error).message); }
  }
  async function remove() {
    try {
      const r = await del<{ result: string }>(`/assessment-templates/${t.key}`);
      toast.success(r.result === "archived" ? `“${t.name}” archived (exams made from it keep their settings)` : `“${t.name}” deleted`);
      invalidate(qc);
    } catch (e) { toast.error((e as Error).message); }
  }
  async function unarchive() {
    try { await post(`/assessment-templates/${t.key}/unarchive`); toast.success(`“${t.name}” restored`); invalidate(qc); }
    catch (e) { toast.error((e as Error).message); }
  }
  return (
    <article style={style}
      className="group relative flex animate-page-in flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:border-accent-200 hover:shadow-raised">
      <div className="flex items-start gap-3">
        <TemplateIcon t={t} />
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-display text-[15px] font-semibold text-slate-900" title={t.name}>{t.name}</h3>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <span className={cn("rounded-full px-2 py-0.5 text-[11px] font-medium", tn.soft, tn.text)}>{categoryLabel(t.category)}</span>
            {t.scope !== "system" && <Badge tone="slate">{SCOPES[t.scope]}</Badge>}
            {t.customised && <Badge tone="amber">Edited</Badge>}
            {t.is_archived && <Badge tone="slate">Archived</Badge>}
          </div>
        </div>
        <Menu items={t.is_archived
          ? [{ label: "Restore", icon: <RotateCcw />, onClick: unarchive }]
          : [
            { label: "Customize", icon: <Pencil />, onClick: onEdit },
            { label: "Duplicate", icon: <Copy />, onClick: duplicate },
            ...(t.builtin ? [] : [{ label: t.usage_count ? "Archive" : "Delete", icon: t.usage_count ? <Archive /> : <Trash2 />, onClick: remove, danger: true }]),
          ]} />
      </div>
      <p className="mt-3 line-clamp-2 min-h-[2.5rem] text-sm text-slate-500">{t.description}</p>
      {t.best_for && <p className="mt-2 flex items-start gap-1.5 text-xs text-slate-600"><Target className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-600" /><span><b className="font-semibold text-slate-700">Best for:</b> {t.best_for}</span></p>}
      <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
        {[["Questions", t.questions], ["Minutes", t.duration_minutes], ["Pass", `${t.pass_percentage}%`]].map(([l, v]) => (
          <div key={l as string} className="rounded-lg bg-slate-50 px-2 py-2">
            <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">{l}</dt>
            <dd className="font-display text-base font-semibold tabular-nums text-slate-900">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
        <span className="rounded-full bg-accent-50 px-2 py-0.5 font-semibold text-accent-800" title="Exam level (sets the difficulty mix)">{levelLabel(t.level)}</span>
        <span className={cn("rounded-full px-2 py-0.5 font-medium",
          t.difficulty === "Easy" ? "bg-teal-50 text-teal-700" : t.difficulty === "Balanced" ? "bg-indigo-50 text-indigo-700" : "bg-violet-50 text-violet-700")}>{t.difficulty}</span>
        <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-medium", t.mode === "proctored" ? "bg-rose-50 text-rose-700" : "bg-slate-100 text-slate-600")}>
          {t.mode === "proctored" ? <><ShieldCheck className="h-3 w-3" /> Proctored</> : "Normal"}
        </span>
        {t.qtypes.length > 0 && <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-600">{t.qtypes.map(qtypeLabel).join(" · ")}</span>}
        {t.skill_ids.length > 0 && <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-600">{t.skill_ids.length} default skill{t.skill_ids.length === 1 ? "" : "s"}</span>}
        {t.usage_count > 0 && <span className="ml-auto text-slate-400">Used {t.usage_count}×</span>}
      </div>
      <div className="mt-4 flex gap-2 border-t border-slate-100 pt-4">
        <Button variant="secondary" size="sm" className="flex-1" onClick={onPreview}><Eye className="h-4 w-4" /> Preview</Button>
        <Button size="sm" className="flex-1" onClick={onUse} disabled={t.is_archived}><Sparkles className="h-4 w-4" /> Use template</Button>
      </div>
    </article>
  );
}

/** Search + category chips + responsive card grid, with Preview / Customize dialogs wired in. */
export function TemplateGrid({ scope, limit, showArchived, extra }: { scope?: string; limit?: number; showArchived?: boolean; extra?: ReactNode }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const dq = useDebouncedValue(q, 250);
  const list = useTemplateList({ scope, category, q: dq, archived: showArchived });
  const [preview, setPreview] = useState<string | null>(null);
  const [edit, setEdit] = useState<string | null>(null);
  const items = limit ? (list.data ?? []).slice(0, limit) : list.data ?? [];
  const use = (key: string) => nav(`/admin/assess/create?template=${encodeURIComponent(key)}`);
  return (
    <div>
      <div className="mb-4 flex flex-col gap-3 md:flex-row md:items-center">
        <div className="relative md:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search templates" aria-label="Search templates" className="pl-9" />
        </div>
        <div className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 md:pb-0" role="tablist" aria-label="Template categories">
          {CATEGORIES.map((c) => (
            <button key={c.key} type="button" role="tab" aria-selected={category === c.key} onClick={() => setCategory(c.key)}
              className={cn("whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium transition-all duration-200",
                category === c.key ? "bg-navy-900 text-white shadow-sm" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50")}>{c.label}</button>
          ))}
        </div>
        {extra && <div className="md:ml-auto">{extra}</div>}
      </div>
      {list.error ? <ErrorBox error={list.error} onRetry={() => list.refetch()} /> : list.isLoading ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-[268px] rounded-2xl" />)}
        </div>
      ) : !items.length ? (
        <div className="rounded-2xl border border-dashed border-slate-300 bg-white">
          <EmptyState icon={<ListChecks />} title={showArchived ? "Nothing archived" : "No templates match"}
            description={showArchived ? "Templates you archive appear here and can be restored." : "Try another search or category, or save an exam's settings as a new template."} />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((t, i) => (
            <TemplateCard key={t.key} t={t} style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}
              onUse={() => use(t.key)} onPreview={() => setPreview(t.key)} onEdit={() => setEdit(t.key)} />
          ))}
        </div>
      )}
      <TemplatePreview templateKey={preview} onClose={() => setPreview(null)} onUse={(k) => use(k)} onEdit={(k) => { setPreview(null); setEdit(k); }} />
      <TemplateEditDialog templateKey={edit} onClose={() => setEdit(null)} />
    </div>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-0.5 text-sm font-medium text-slate-900">{children}</div>
    </div>
  );
}

const SEC_LABELS: [keyof Template["security"], string][] = [
  ["require_camera", "Camera"], ["require_microphone", "Microphone"], ["snapshots", "Snapshots on flags"],
  ["require_fullscreen", "Full screen"], ["block_copy_paste", "Copy/paste blocked"], ["block_right_click", "Right-click blocked"],
  ["manual_review", "Review before results"],
];

export function TemplatePreview({ templateKey, onClose, onUse, onEdit }: {
  templateKey: string | null; onClose: () => void; onUse: (key: string) => void; onEdit: (key: string) => void;
}) {
  const skills = useSkills();
  const t = useQuery({ queryKey: [...templatesKey, "one", templateKey], enabled: !!templateKey, queryFn: () => get<Template>(`/assessment-templates/${templateKey}`) });
  const versions = useQuery({ queryKey: [...templatesKey, "versions", templateKey], enabled: !!templateKey, queryFn: () => get<any[]>(`/assessment-templates/${templateKey}/versions`) });
  const usage = useQuery({ queryKey: [...templatesKey, "usage", templateKey], enabled: !!templateKey, queryFn: () => get<any[]>(`/assessment-templates/${templateKey}/usage`) });
  const d = t.data;
  const counts = d ? mixCounts(d) : null;
  return (
    <Dialog open={!!templateKey} onOpenChange={(o) => { if (!o) onClose(); }} wide title={d?.name ?? "Template"} description="Preview only — nothing is created until you use the template."
      footer={d && <>
        {!d.is_archived && <Button variant="ghost" className="mr-auto" onClick={() => onEdit(d.key)}><Pencil className="h-4 w-4" /> Customize</Button>}
        <Button variant="secondary" onClick={onClose}>Close</Button>
        {!d.is_archived && <Button onClick={() => onUse(d.key)}><Sparkles className="h-4 w-4" /> Use template</Button>}
      </>}>
      {t.error ? <ErrorBox error={t.error} /> : !d || !counts ? <Skeleton className="h-64" /> : (
        <div className="space-y-5">
          <div className="flex items-start gap-4">
            <TemplateIcon t={d} size="lg" />
            <div>
              <p className="text-sm text-slate-600">{d.description}</p>
              {d.best_for && <p className="text-xs text-slate-500"><b className="text-slate-700">Best for:</b> {d.best_for}</p>}
              <p className="mt-1 text-xs text-slate-400">{SCOPES[d.scope]} · {categoryLabel(d.category)} · version {d.version}{d.usage_count ? ` · used ${d.usage_count}×` : ""}</p>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <Fact label="Questions">{d.questions}</Fact>
            <Fact label="Duration">{d.duration_minutes} min</Fact>
            <Fact label="Pass mark">{d.pass_percentage}%</Fact>
            <Fact label="Attempts">{d.max_attempts}</Fact>
            <Fact label="Level">{levelLabel(d.level)}</Fact>
            <Fact label="Difficulty">{d.difficulty} · {counts.easy}/{counts.medium}/{counts.hard}</Fact>
            <Fact label="Question types">{d.qtypes.length ? d.qtypes.map(qtypeLabel).join(", ") : "Any"}</Fact>
            <Fact label="Mode">{d.mode === "proctored" ? "Proctored" : "Normal"}</Fact>
            <Fact label="Results">{d.result_policy === "immediate" ? "Straight away" : d.result_policy === "after_close" ? "After closing" : "On release"}</Fact>
            <Fact label="Negative marking">{d.negative_marking ? "On" : "Off"}</Fact>
            <Fact label="Order">{d.shuffle_questions ? "Randomised" : "Fixed"}</Fact>
            <Fact label="Papers">{d.unique_papers ? "No shared questions" : "Own selection each"}</Fact>
            <Fact label="Open for">{d.window_hours} h</Fact>
          </div>
          <div>
            <div className="label">Security</div>
            <div className="flex flex-wrap gap-1.5">
              {SEC_LABELS.map(([k, l]) => (
                <span key={k} className={cn("rounded-full px-2.5 py-1 text-xs font-medium", d.security[k] ? "bg-accent-50 text-accent-800" : "bg-slate-100 text-slate-400 line-through")}>{l}</span>
              ))}
              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600">
                Tab switch: {d.security.tab_switch === "warn_only" ? "warn only" : d.security.tab_switch === "end_now" ? "submit at once" : "submit on 3rd"}
              </span>
            </div>
          </div>
          {d.skill_ids.length > 0 && (
            <div><div className="label">Default skills</div>
              <p className="text-sm text-slate-700">{d.skill_ids.map((id) => skills.data?.find((s: any) => s.id === id)?.name ?? `#${id}`).join(", ")}</p></div>
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <div className="label flex items-center gap-1.5"><History className="h-3.5 w-3.5" /> Versions</div>
              <ul className="max-h-40 space-y-1 overflow-y-auto text-xs">
                {(versions.data ?? []).map((v) => (
                  <li key={v.version} className="flex gap-2 rounded-md bg-slate-50 px-2 py-1.5"><b className="text-slate-700">v{v.version}</b><span className="truncate text-slate-500">{v.note || `${v.questions} q · ${v.duration_minutes} min · ${v.mode}`}</span><span className="ml-auto whitespace-nowrap text-slate-400">{fmtDateTime(v.changed_at)}</span></li>
                ))}
              </ul>
            </div>
            <div>
              <div className="label flex items-center gap-1.5"><Clock className="h-3.5 w-3.5" /> Recent exams from it</div>
              {usage.data?.length ? (
                <ul className="max-h-40 space-y-1 overflow-y-auto text-xs">
                  {usage.data.map((u) => <li key={u.assessment_id} className="flex gap-2 rounded-md bg-slate-50 px-2 py-1.5"><Link className="truncate font-medium text-accent-700 hover:underline" to={`/admin/assessments/${u.assessment_id}`}>{u.name}</Link><span className="ml-auto text-slate-400">v{u.template_version}</span></li>)}
                </ul>
              ) : <p className="text-xs text-slate-400">Not used yet.</p>}
            </div>
          </div>
        </div>
      )}
    </Dialog>
  );
}

/** Customize a template: Save changes · Save as new template · Duplicate · Restore default. */
export function TemplateEditDialog({ templateKey, onClose }: { templateKey: string | null; onClose: () => void }) {
  const qc = useQueryClient();
  const skills = useSkills();
  const t = useQuery({ queryKey: [...templatesKey, "one", templateKey], enabled: !!templateKey, queryFn: () => get<Template>(`/assessment-templates/${templateKey}`) });
  const [cfg, setCfg] = useState<Cfg | null>(null);
  const [meta, setMeta] = useState({ name: "", description: "", category: "general", best_for: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const [asNew, setAsNew] = useState<{ name: string; scope: "organization" | "personal" } | null>(null);
  useEffect(() => {
    if (t.data) { setCfg(toCfg(t.data)); setMeta({ name: t.data.name, description: t.data.description, category: t.data.category, best_for: t.data.best_for ?? "" }); setErr(""); }
  }, [t.data?.key, t.data?.version]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (p: Partial<Cfg>) => setCfg((c) => (c ? { ...c, ...p } : c));
  const d = t.data;
  async function run(label: string, fn: () => Promise<any>, ok: string) {
    setBusy(label); setErr("");
    try { await fn(); toast.success(ok); await invalidate(qc); return true; } catch (e) { setErr((e as Error).message); return false; } finally { setBusy(null); }
  }
  const save = () => d && cfg && run("save", () => put(`/assessment-templates/${d.key}`, { ...cfgBody(cfg), ...meta }), `“${meta.name}” saved as version ${d.version + 1}. Existing exams are unchanged.`).then((ok) => ok && onClose());
  const saveNew = () => d && cfg && asNew && run("new", () => post("/assessment-templates", { ...cfgBody(cfg), description: meta.description, category: meta.category, best_for: meta.best_for, name: asNew.name, scope: asNew.scope, copy_from: d.key }),
    `“${asNew.name}” created`).then((ok) => { if (ok) { setAsNew(null); onClose(); } });
  const restore = () => d && run("restore", () => del(`/assessment-templates/${d.key}/customisation`), "Restored to the default settings");
  const dup = () => d && run("dup", () => post(`/assessment-templates/${d.key}/duplicate`, { scope: "personal" }), "Copy added to My templates");
  return (
    <>
      <Dialog open={!!templateKey && !asNew} onOpenChange={(o) => { if (!o) onClose(); }} wide title={d ? `Customize “${d.name}”` : "Customize template"}
        description="Changes apply to exams created from now on. Every save keeps a version; exams already created keep their own settings."
        footer={d && <>
          <div className="mr-auto flex flex-wrap gap-1">
            {d.builtin && d.customised && <ConfirmButton size="md" variant="ghost" title="Restore default" confirmLabel="Restore" message="Put this template back to the settings TALVO ships with? (Saved as a new version.)" onConfirm={restore}><RotateCcw className="h-4 w-4" /> Restore default</ConfirmButton>}
            <Button variant="ghost" loading={busy === "dup"} onClick={dup}><Copy className="h-4 w-4" /> Duplicate</Button>
          </div>
          <Button variant="secondary" onClick={() => setAsNew({ name: `${meta.name} (custom)`, scope: "organization" })}>Save as new template</Button>
          <Button loading={busy === "save"} onClick={save}>Save changes</Button>
        </>}>
        {t.error ? <ErrorBox error={t.error} /> : !d || !cfg ? <Skeleton className="h-80" /> : (
          <div className="space-y-5">
            <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_180px]">
              <Field label="Name"><Input value={meta.name} maxLength={120} onChange={(e) => setMeta({ ...meta, name: e.target.value })} /></Field>
              <Field label="Category">
                <Select value={meta.category} onChange={(e) => setMeta({ ...meta, category: e.target.value })}>
                  {CATEGORIES.filter((c) => c.key).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
                </Select>
              </Field>
              <Field label="Description" className="md:col-span-2"><Textarea rows={2} maxLength={500} value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} /></Field>
              <Field label="Best for" className="md:col-span-2" hint="One line shown on the template card"><Input maxLength={120} value={meta.best_for} placeholder="e.g. A quick weekly check for everyone in a team" onChange={(e) => setMeta({ ...meta, best_for: e.target.value })} /></Field>
            </div>
            <LevelPicker cfg={cfg} set={set} />
            <Essentials cfg={cfg} set={set} />
            <div><div className="label">Difficulty</div><DifficultyMix cfg={cfg} set={set} /></div>
            <div><div className="label">Question types</div><QuestionTypes cfg={cfg} set={set} /></div>
            <div>
              <div className="label">Default skills <span className="font-normal normal-case text-slate-400">(optional — pre-selected when the template is used)</span></div>
              <MultiPicker loading={skills.isLoading} error={skills.error} items={skills.data} value={cfg.skill_ids} onChange={(v) => set({ skill_ids: v })}
                getLabel={(s: any) => s.name} placeholder="Search skills…" />
            </div>
            <div><div className="label">More settings</div><AdvancedSettings cfg={cfg} set={set} /></div>
            {err && <ErrorBox error={err} />}
          </div>
        )}
      </Dialog>
      <Dialog open={!!asNew} onOpenChange={(o) => { if (!o) setAsNew(null); }} title="Save as a new template"
        description="Keeps these settings as a separate template; the original is not changed."
        footer={<><Button variant="secondary" onClick={() => setAsNew(null)}>Back</Button><Button loading={busy === "new"} onClick={saveNew} disabled={!asNew?.name.trim()}>Create template</Button></>}>
        {asNew && (
          <div className="space-y-4">
            <Field label="Template name"><Input autoFocus value={asNew.name} maxLength={120} onChange={(e) => setAsNew({ ...asNew, name: e.target.value })} /></Field>
            <Field label="Who can use it">
              <Select value={asNew.scope} onChange={(e) => setAsNew({ ...asNew, scope: e.target.value as "organization" | "personal" })}>
                <option value="organization">Everyone who manages exams (Organization)</option>
                <option value="personal">Only me (My templates)</option>
              </Select>
            </Field>
            {err && <ErrorBox error={err} />}
          </div>
        )}
      </Dialog>
    </>
  );
}
