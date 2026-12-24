import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FolderTree, Grid3x3, Layers, ListChecks, Plus, SearchX, Trash2 } from "lucide-react";
import {
  Badge, Button, Card, CardHeader, Checkbox, DataPagination, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, StatusBadge,
  Table, TBody, Tabs, TabsContent, TabsList, TabsTrigger, Td, Textarea, Th, THead,
} from "@/components/ui";
import { get, post, put, qs } from "@/services/api-client";
import { useListParams, useSearchParam } from "@/hooks/useListParams";
import { clearFilters, hasFilters, SortTh, type Page } from "@/features/organization/listing";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations, useProficiencyLevels, useSkillCategories } from "@/hooks/useApi";
import { cn } from "@/utils";
import { AssignTopicsButton, TopicCatalogButton } from "@/features/expertise/Expertise";
import { NewSkills } from "@/features/expertise/NewSkills";
import { InlineError, LevelSelect, useLevelNames } from "@/components/shared/organization";

export default function Skills() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "skills";
  return (
    <div>
      <PageHeader title="Skills & competencies" description="The skill framework, proficiency scale and how employees measure up against requirements."
        actions={can("employees.manage") && <><TopicCatalogButton /><AssignTopicsButton /></>} />
      <NewSkills enabled={can("skills.manage", "employees.manage")} />
      <Tabs value={tab} onValueChange={(v) => setParams(v === "skills" ? {} : { tab: v }, { replace: true })}>
        <TabsList>
          <TabsTrigger value="skills">Skills</TabsTrigger>
          <TabsTrigger value="levels">Proficiency levels</TabsTrigger>
          {can("employees.view") && <TabsTrigger value="matrix">Competency matrix</TabsTrigger>}
        </TabsList>
        <TabsContent value="skills"><SkillsTab /></TabsContent>
        <TabsContent value="levels"><LevelsTab /></TabsContent>
        {can("employees.view") && <TabsContent value="matrix"><MatrixTab /></TabsContent>}
      </Tabs>
    </div>
  );
}

// ---------------------------------------------------------------- skills & categories

function SkillsTab() {
  const { can } = useAuth();
  const manage = can("skills.manage");
  const lp = useListParams();
  const [search, setSearch] = useSearchParam(lp);
  const [editing, setEditing] = useState<any | null>(null);
  const [open, setOpen] = useState(false);
  const level = useLevelNames();
  const cats = useSkillCategories();
  const depts = useDepartments(true);
  const modules = useQuery({ queryKey: ["modules", "options"], queryFn: () => get<any>("/modules?status=active"), staleTime: 60_000 });
  const moduleOptions: any[] = Array.isArray(modules.data) ? modules.data : modules.data?.items ?? [];
  const FILTERS = ["q", "status", "category_id", "difficulty", "department_id", "module_id"];
  const filtered = hasFilters(lp, FILTERS);
  const q = useQuery({
    queryKey: ["skills", "list", lp.query],
    queryFn: () => get<Page<any>>(`/skills${qs({ status: "active", ...lp.query })}`),
    placeholderData: keepPreviousData,
  });
  const list = q.data?.items ?? [];
  const reset = () => { setSearch(""); clearFilters(lp, FILTERS); };

  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-4">
      <CategoriesCard manage={manage} />
      <Card className="xl:col-span-3">
        <CardHeader title="Skills" description="Default requirements apply where a department or designation row does not override them."
          actions={manage && <Button size="sm" onClick={() => { setEditing(null); setOpen(true); }}><Plus className="h-3.5 w-3.5" /> New skill</Button>} />
        <div className="grid grid-cols-1 gap-3 border-b border-slate-100 px-4 py-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Search" className="lg:col-span-2">
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Skill name or description" aria-label="Search skills" />
          </Field>
          <Field label="Category">
            <Select value={lp.get("category_id")} onChange={(e) => lp.set({ category_id: e.target.value })}>
              <option value="">All categories</option>
              {cats.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          </Field>
          <Field label="Status">
            <Select value={lp.get("status", "active")} onChange={(e) => lp.set({ status: e.target.value === "active" ? "" : e.target.value })}>
              <option value="active">Active</option><option value="inactive">Inactive</option><option value="all">All</option>
            </Select>
          </Field>
          <Field label="Difficulty">
            <Select value={lp.get("difficulty")} onChange={(e) => lp.set({ difficulty: e.target.value })}>
              <option value="">Any difficulty</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
            </Select>
          </Field>
          <Field label="Required by department">
            <Select value={lp.get("department_id")} onChange={(e) => lp.set({ department_id: e.target.value })}>
              <option value="">Any department</option>
              {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
          <Field label="Learning module">
            <Select value={lp.get("module_id")} onChange={(e) => lp.set({ module_id: e.target.value })}>
              <option value="">Any module</option>
              {moduleOptions.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </Select>
          </Field>
          {filtered && <div className="flex items-end"><Button variant="ghost" size="sm" onClick={reset}>Clear filters</Button></div>}
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !list.length ? (
          <EmptyState icon={filtered ? <SearchX /> : <ListChecks />} title={filtered ? "No skills match these filters" : "No skills defined"}
            description={filtered ? "Try clearing a filter." : "Skills are the building blocks for requirements, ratings, questions and work items."}
            action={filtered ? <Button variant="secondary" onClick={reset}>Clear filters</Button>
              : manage && <Button onClick={() => { setEditing(null); setOpen(true); }}>New skill</Button>} />
        ) : (
          <div className={q.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          <Table>
            <THead><SortTh lp={lp} k="name" defaultSort="name">Skill</SortTh><SortTh lp={lp} k="category" defaultSort="name">Category</SortTh><Th>Default level</Th>
              <SortTh lp={lp} k="target" defaultSort="name" defaultDesc>Target</SortTh><Th className="text-right">Weight</Th><Th className="text-right">Depts</Th><Th className="text-right">Designations</Th><Th className="text-right">Questions</Th><Th className="text-right">Modules</Th><Th>Status</Th>{manage && <Th />}</THead>
            <TBody>
              {list.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50/60">
                  <Td>
                    <div className="font-medium text-slate-900">{s.name}</div>
                    {s.description && <div className="max-w-xs truncate text-xs text-slate-500">{s.description}</div>}
                  </Td>
                  <Td>{s.category ?? "—"}</Td>
                  <Td className="whitespace-nowrap">{s.default_required_level} · <span className="text-xs text-slate-500">{level(s.default_required_level)}</span></Td>
                  <Td className="whitespace-nowrap text-xs">{s.target_proficiency ? `${s.target_proficiency} · ${level(s.target_proficiency)}` : "—"}{s.difficulty && <div className="text-slate-500">{s.difficulty}</div>}</Td>
                  <Td className="text-right tabular-nums">{s.default_weight}</Td>
                  <Td className="text-right tabular-nums">{s.departments?.length ?? 0}</Td>
                  <Td className="text-right tabular-nums">{s.designations?.length ?? 0}</Td>
                  <Td className="text-right tabular-nums">{s.question_count}</Td>
                  <Td className="text-right tabular-nums" title={(s.modules ?? []).map((m: any) => m.name).join(", ")}>{s.modules?.length ?? 0}</Td>
                  <Td><StatusBadge status={s.is_active ? "active" : "inactive"} /></Td>
                  {manage && <Td><Button size="sm" variant="ghost" onClick={() => { setEditing(s); setOpen(true); }}>Edit</Button></Td>}
                </tr>
              ))}
            </TBody>
          </Table>
          </div>
        )}
        {!!q.data && <DataPagination {...lp.pager(q.data.total)} noun="skills" />}
      </Card>
      <SkillDialog open={open} onOpenChange={setOpen} skill={editing} />
    </div>
  );
}

function CategoriesCard({ manage }: { manage: boolean }) {
  const cats = useSkillCategories();
  const [edit, setEdit] = useState<any | null>(null);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (open) { setName(edit?.name ?? ""); setDesc(edit?.description ?? ""); setErr(null); } }, [open, edit]);
  const save = useAction((b: any) => (edit ? put(`/skill-categories/${edit.id}`, b) : post("/skill-categories", b)), {
    success: edit ? "Category updated" : "Category created", invalidate: [["skill-categories"], ["skills"]], onSuccess: () => setOpen(false),
  });
  return (
    <Card className="self-start">
      <CardHeader title="Categories" actions={manage && <Button size="sm" variant="secondary" onClick={() => { setEdit(null); setOpen(true); }}><Plus className="h-3.5 w-3.5" /> Add</Button>} />
      {cats.isLoading ? <Loading /> : cats.error ? <div className="p-4"><ErrorBox error={cats.error} /></div> : !cats.data?.length ? (
        <EmptyState icon={<FolderTree />} title="No categories" description="Group related skills, e.g. Technical, Communication." />
      ) : (
        <ul className="divide-y divide-slate-100">
          {cats.data.map((c) => (
            <li key={c.id} className="flex items-start justify-between gap-2 px-4 py-2.5">
              <div className="min-w-0">
                <div className="text-sm font-medium text-slate-800">{c.name}</div>
                {c.description && <div className="text-xs text-slate-500">{c.description}</div>}
              </div>
              {manage && <Button size="sm" variant="ghost" onClick={() => { setEdit(c); setOpen(true); }}>Edit</Button>}
            </li>
          ))}
        </ul>
      )}
      <Dialog open={open} onOpenChange={setOpen} title={edit ? "Edit category" : "New category"}
        footer={<><Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
          <Button loading={save.isPending} onClick={() => { if (!name.trim()) return setErr("Name is required"); save.mutate({ name: name.trim(), description: desc.trim() || null }); }}>Save</Button></>}>
        <div className="space-y-4">
          <Field label="Name *" error={err ?? undefined}><Input value={name} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
          <Field label="Description"><Textarea value={desc} onChange={(e) => setDesc(e.target.value)} /></Field>
        </div>
      </Dialog>
    </Card>
  );
}

type ReqRow = { ref_id: string; required_level: number; weight: number };

function SkillDialog({ open, onOpenChange, skill }: { open: boolean; onOpenChange: (o: boolean) => void; skill: any | null }) {
  const cats = useSkillCategories();
  const depts = useDepartments(true);
  const desigs = useDesignations();
  const init = () => ({
    name: skill?.name ?? "", category_id: skill?.category_id ? String(skill.category_id) : "", description: skill?.description ?? "",
    evaluation_criteria: skill?.evaluation_criteria ?? "", default_weight: String(skill?.default_weight ?? 1),
    default_required_level: skill?.default_required_level ?? 3, is_active: skill ? !!skill.is_active : true,
    target_proficiency: (skill?.target_proficiency ?? null) as number | null, difficulty: skill?.difficulty ?? "",
    reassessment_days: skill?.reassessment_days ? String(skill.reassessment_days) : "",
  });
  const [f, setF] = useState(init);
  const [deptRows, setDeptRows] = useState<ReqRow[]>([]);
  const [desigRows, setDesigRows] = useState<ReqRow[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setF(init()); setErr(null);
    setDeptRows((skill?.departments ?? []).map((r: any) => ({ ref_id: String(r.department_id), required_level: r.required_level, weight: r.weight })));
    setDesigRows((skill?.designations ?? []).map((r: any) => ({ ref_id: String(r.designation_id), required_level: r.required_level, weight: r.weight })));
  }, [open, skill]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (p: Partial<ReturnType<typeof init>>) => setF((x) => ({ ...x, ...p }));
  const save = useAction((b: any) => (skill ? put(`/skills/${skill.id}`, b) : post("/skills", b)), {
    success: skill ? "Skill updated" : "Skill created", invalidate: [["skills"], ["department"], ["designations"], ["employee-skills"]],
    onSuccess: () => onOpenChange(false),
  });
  const submit = () => {
    const w = Number(f.default_weight);
    if (!f.name.trim()) return setErr("Name is required");
    if (!(w > 0)) return setErr("Default weight must be greater than 0");
    const days = f.reassessment_days.trim() ? Number(f.reassessment_days) : null;
    if (days !== null && !(Number.isInteger(days) && days >= 7 && days <= 730)) return setErr("Reassessment interval must be 7–730 days");
    for (const [rows, label] of [[deptRows, "department"], [desigRows, "designation"]] as const) {
      if (rows.some((r) => !r.ref_id)) return setErr(`Select a ${label} for every requirement row`);
      if (new Set(rows.map((r) => r.ref_id)).size !== rows.length) return setErr(`Each ${label} can only appear once`);
      if (rows.some((r) => !(r.weight > 0 && r.weight <= 100))) return setErr("Requirement weights must be greater than 0 and at most 100");
    }
    setErr(null);
    save.mutate({
      name: f.name.trim(), category_id: f.category_id ? Number(f.category_id) : null, description: f.description.trim() || null,
      evaluation_criteria: f.evaluation_criteria.trim() || null, default_weight: w, default_required_level: f.default_required_level,
      is_active: f.is_active, target_proficiency: f.target_proficiency, difficulty: f.difficulty || null, reassessment_days: days,
      department_requirements: deptRows.map((r) => ({ department_id: Number(r.ref_id), required_level: r.required_level, weight: r.weight })),
      designation_requirements: desigRows.map((r) => ({ designation_id: Number(r.ref_id), required_level: r.required_level, weight: r.weight })),
    });
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={skill ? `Edit ${skill.name}` : "New skill"} wide
      footer={<><Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button><Button onClick={submit} loading={save.isPending}>Save skill</Button></>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Name *"><Input value={f.name} onChange={(e) => set({ name: e.target.value })} autoFocus /></Field>
        <Field label="Category">
          <Select value={f.category_id} onChange={(e) => set({ category_id: e.target.value })}>
            <option value="">Uncategorized</option>
            {cats.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>
        </Field>
        <Field label="Description" className="sm:col-span-2"><Textarea value={f.description} onChange={(e) => set({ description: e.target.value })} /></Field>
        <Field label="Evaluation criteria" className="sm:col-span-2" hint="What each level looks like for this skill"><Textarea value={f.evaluation_criteria} onChange={(e) => set({ evaluation_criteria: e.target.value })} /></Field>
        <Field label="Default required level"><LevelSelect value={f.default_required_level} onChange={(v) => set({ default_required_level: v ?? 3 })} /></Field>
        <Field label="Default weight"><Input type="number" min={0.1} step={0.1} value={f.default_weight} onChange={(e) => set({ default_weight: e.target.value })} /></Field>
        <Field label="Target proficiency" hint="The level the organisation aims for (optional)">
          <LevelSelect allowEmpty emptyLabel="Not set" value={f.target_proficiency} onChange={(v) => set({ target_proficiency: v })} />
        </Field>
        <Field label="Learning difficulty">
          <Select value={f.difficulty} onChange={(e) => set({ difficulty: e.target.value })}>
            <option value="">Not set</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
          </Select>
        </Field>
        <Field label="Reassess every (days)" hint="Empty = 90 days after the last assessment">
          <Input type="number" min={7} max={730} value={f.reassessment_days} onChange={(e) => set({ reassessment_days: e.target.value })} placeholder="90" />
        </Field>
        <div className="sm:col-span-2"><Checkbox label="Active (inactive skills are hidden from requirements and new ratings)" checked={f.is_active} onChange={(v) => set({ is_active: v })} /></div>
      </div>
      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
        <RequirementRows title="Department requirements" rows={deptRows} onChange={setDeptRows}
          options={(depts.data ?? []).map((d) => ({ id: d.id, name: d.name + (d.is_active ? "" : " (inactive)") }))} defLevel={f.default_required_level} defWeight={Number(f.default_weight) || 1} />
        <RequirementRows title="Designation requirements" rows={desigRows} onChange={setDesigRows}
          options={(desigs.data ?? []).map((d) => ({ id: d.id, name: d.name }))} defLevel={f.default_required_level} defWeight={Number(f.default_weight) || 1} />
      </div>
      {err && <InlineError error={err} />}
      <InlineError error={save.error} />
    </Dialog>
  );
}

function RequirementRows({ title, rows, onChange, options, defLevel, defWeight }: {
  title: string; rows: ReqRow[]; onChange: (r: ReqRow[]) => void; options: { id: number; name: string }[]; defLevel: number; defWeight: number;
}) {
  const set = (i: number, p: Partial<ReqRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...p } : r)));
  return (
    <div className="rounded-md border border-slate-200 p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-xs font-semibold text-slate-700">{title}</span>
        <Button size="sm" variant="ghost" onClick={() => onChange([...rows, { ref_id: "", required_level: defLevel, weight: defWeight }])}><Plus className="h-3.5 w-3.5" /> Add</Button>
      </div>
      {!rows.length && <p className="text-xs text-slate-500">None.</p>}
      <div className="space-y-2">
        {rows.map((r, i) => (
          <div key={i} className="grid grid-cols-[1fr_130px_70px_32px] items-center gap-2">
            <Select aria-label={`${title}, row ${i + 1}`} value={r.ref_id} onChange={(e) => set(i, { ref_id: e.target.value })}>
              <option value="">Select…</option>
              {options.map((o) => <option key={o.id} value={o.id} disabled={rows.some((x, j) => j !== i && x.ref_id === String(o.id))}>{o.name}</option>)}
            </Select>
            <LevelSelect value={r.required_level} onChange={(v) => set(i, { required_level: v ?? defLevel })} />
            <Input type="number" min={0.1} max={100} step={0.1} value={r.weight} aria-label="Weight" onChange={(e) => set(i, { weight: Number(e.target.value) })} />
            <Button variant="ghost" size="icon" aria-label="Remove" onClick={() => onChange(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- proficiency levels

function LevelsTab() {
  const { can } = useAuth();
  const manage = can("skills.manage");
  const q = useProficiencyLevels();
  const [rows, setRows] = useState<{ level: number; name: string; description: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    if (q.data) setRows(q.data.map((l: any) => ({ level: l.level, name: l.name ?? "", description: l.description ?? "" })));
  }, [q.data]);
  const save = useAction((b: any) => put("/proficiency-levels", b), { success: "Proficiency levels saved", invalidate: [["proficiency-levels"]] });
  const submit = () => {
    if (rows.some((r) => !r.name.trim() || !r.description.trim())) return setErr("Every level needs a name and a description");
    setErr(null);
    save.mutate(rows.map((r) => ({ ...r, name: r.name.trim(), description: r.description.trim() })));
  };
  return (
    <Card>
      <CardHeader title="Proficiency scale" description="The five levels used for requirements, ratings and gap analysis."
        actions={manage && rows.length > 0 && <Button size="sm" onClick={submit} loading={save.isPending}>Save levels</Button>} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !rows.length ? (
        <EmptyState icon={<Layers />} title="No proficiency levels configured" />
      ) : (
        <div className="divide-y divide-slate-100">
          {rows.map((r, i) => (
            <div key={r.level} className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-[60px_220px_1fr]">
              <div className="text-2xl font-semibold tabular-nums text-slate-300">{r.level}</div>
              <Field label="Name"><Input value={r.name} disabled={!manage} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} /></Field>
              <Field label="Description"><Textarea rows={2} value={r.description} disabled={!manage} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} /></Field>
            </div>
          ))}
        </div>
      )}
      {(err || save.error) && <div className="px-5 pb-4">{err && <InlineError error={err} />}<InlineError error={save.error} /></div>}
    </Card>
  );
}

// ---------------------------------------------------------------- matrix

function cellClass(c: any) {
  if (!c) return "bg-white text-slate-300";
  if (c.required && !c.current) return "bg-slate-200 text-slate-600";
  if (!c.required) return "bg-white text-slate-600";
  if (c.gap <= 0) return "bg-emerald-50 font-semibold text-emerald-700";
  if (c.gap === 1) return "bg-amber-100 font-semibold text-amber-800";
  return "bg-red-100 font-semibold text-red-700";
}

function MatrixTab() {
  const depts = useDepartments();
  const [dept, setDept] = useState("");
  const q = useQuery({ queryKey: ["skill-matrix", dept], queryFn: () => get(`/skills/matrix${dept ? `?department_id=${dept}` : ""}`) });
  const d = q.data;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-4">
        <Select className="w-64" value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
          <option value="">All departments in scope</option>
          {depts.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </Select>
        <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
          <Legend cls="bg-emerald-50 ring-1 ring-emerald-200" label="Meets requirement" />
          <Legend cls="bg-amber-100" label="Gap of 1" />
          <Legend cls="bg-red-100" label="Gap of 2+" />
          <Legend cls="bg-slate-200" label="Required, unrated" />
          <Legend cls="bg-white ring-1 ring-slate-200" label="Not required" />
        </div>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : !d?.employees?.length || !d?.skills?.length ? (
        <Card><EmptyState icon={<Grid3x3 />} title="Nothing to show" description={!d?.employees?.length ? "No active employees in this scope." : "No skill requirements or ratings exist for these employees yet."} /></Card>
      ) : (
        <>
          <Card>
            <CardHeader title="Matrix" description="Cells show current / required level." />
            <div className="max-h-[70vh] overflow-auto">
              <table className="border-separate border-spacing-0 text-xs">
                <thead>
                  <tr>
                    <th className="sticky left-0 top-0 z-20 min-w-[180px] border-b border-r border-slate-200 bg-slate-50 px-3 py-2 text-left font-semibold text-slate-600">Employee</th>
                    {d.skills.map((s: any) => (
                      <th key={s.skill_id} className="sticky top-0 z-10 h-28 min-w-[56px] border-b border-slate-200 bg-slate-50 px-1 align-bottom font-medium text-slate-600">
                        <div className="mx-auto w-5 whitespace-nowrap [writing-mode:vertical-rl] rotate-180 text-left" title={s.skill}>{s.skill}</div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {d.employees.map((e: any) => (
                    <tr key={e.user_id}>
                      <td className="sticky left-0 z-10 border-b border-r border-slate-200 bg-white px-3 py-1.5">
                        <Link to={`/admin/employees/${e.user_id}`} className="font-medium text-slate-800 hover:text-accent-700">{e.full_name}</Link>
                      </td>
                      {d.skills.map((s: any) => {
                        const c = e.cells[s.skill_id];
                        return (
                          <td key={s.skill_id} className="border-b border-slate-100 p-0.5">
                            <div className={cn("flex h-8 items-center justify-center rounded-md tabular-nums transition-transform duration-150 hover:scale-[1.06]", cellClass(c))}
                              title={c ? `${s.skill}: current ${c.current ?? "unrated"}, required ${c.required ?? "none"}${c.indicator ? `, assessment indicator ${c.indicator}` : ""}` : `${s.skill}: not tracked`}>
                              {c ? `${c.current ?? "–"}/${c.required ?? "–"}` : ""}
                            </div>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card>
            <CardHeader title="Summary by skill" description="Counts only employees for whom the skill is required." />
            <Table>
              <THead><Th>Skill</Th><Th className="text-right">Required for</Th><Th className="text-right">Meeting</Th><Th className="text-right">With gap</Th><Th className="text-right">Unrated</Th><Th>Coverage</Th></THead>
              <TBody>
                {d.summary.map((s: any) => (
                  <tr key={s.skill_id}>
                    <Td className="font-medium text-slate-900">{s.skill}</Td>
                    <Td className="text-right tabular-nums">{s.required_count}</Td>
                    <Td className="text-right tabular-nums">{s.meeting}</Td>
                    <Td className="text-right tabular-nums">{s.with_gap ? <Badge tone="amber">{s.with_gap}</Badge> : 0}</Td>
                    <Td className="text-right tabular-nums">{s.unrated}</Td>
                    <Td className="w-40">
                      {s.required_count ? (
                        <div className="flex items-center gap-2">
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                            <div className="h-full origin-left animate-grow-x rounded-full" style={{
                              width: `${(s.meeting / s.required_count) * 100}%`,
                              background: s.meeting / s.required_count >= 0.8 ? "linear-gradient(90deg,#34d399,#10b981)" : s.meeting / s.required_count >= 0.5 ? "linear-gradient(90deg,#7c98f0,#3157e0)" : "linear-gradient(90deg,#fbbf24,#f59e0b)",
                            }} />
                          </div>
                          <span className="w-9 text-right text-xs tabular-nums text-slate-500">{Math.round((s.meeting / s.required_count) * 100)}%</span>
                        </div>
                      ) : <span className="text-xs text-slate-400">Not required</span>}
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </Card>
        </>
      )}
    </div>
  );
}

function Legend({ cls, label }: { cls: string; label: string }) {
  return <span className="inline-flex items-center gap-1.5"><span className={cn("h-3 w-3 rounded-sm", cls)} />{label}</span>;
}
