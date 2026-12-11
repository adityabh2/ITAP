import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Plus, SlidersHorizontal, Star } from "lucide-react";
import {
  Button, Card, CardHeader, ConfirmButton, Dialog, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, Select, Table, TBody, Tabs,
  TabsContent, TabsList, TabsTrigger, Td, Textarea, Th, THead,
} from "@/components/ui";
import { del, get, post, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDepartments, useDesignations } from "@/hooks/useApi";
import { cn, RATING_LABELS } from "@/utils";
import { InlineError } from "@/components/shared/organization";

export default function Settings() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const showRoles = can("roles.manage");
  const def = showRoles ? "roles" : "rating";
  const tab = params.get("tab") ?? def;
  return (
    <div>
      <PageHeader title="Settings" description="Access control, the monthly rating framework and how performance components are weighted." />
      <Tabs value={tab} onValueChange={(v) => setParams(v === def ? {} : { tab: v }, { replace: true })}>
        <TabsList>
          {showRoles && <TabsTrigger value="roles">Roles & permissions</TabsTrigger>}
          <TabsTrigger value="rating">Rating framework</TabsTrigger>
          <TabsTrigger value="weights">Performance weights</TabsTrigger>
        </TabsList>
        {showRoles && <TabsContent value="roles"><RolesTab /></TabsContent>}
        <TabsContent value="rating"><RatingTab /></TabsContent>
        <TabsContent value="weights"><WeightsTab /></TabsContent>
      </Tabs>
    </div>
  );
}

// ---------------------------------------------------------------- roles & permissions

function RolesTab() {
  const { me } = useAuth();
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => get<any[]>("/roles") });
  const perms = useQuery({ queryKey: ["permissions"], queryFn: () => get<any[]>("/permissions") });
  const [draft, setDraft] = useState<Record<number, string[]>>({});
  useEffect(() => {
    if (roles.data) setDraft(Object.fromEntries(roles.data.map((r) => [r.id, [...r.permissions]])));
  }, [roles.data]);
  const save = useAction(({ id, codes }: { id: number; codes: string[] }) => put(`/roles/${id}/permissions`, codes), {
    success: "Permissions saved", invalidate: [["roles"]],
  });
  const isSuper = !!me?.roles.includes("super_admin");
  const mine = new Set(me?.permissions ?? []);
  // Group permissions by their prefix (org., employees., ...).
  const groups = useMemo(() => {
    const g: Record<string, any[]> = {};
    for (const p of perms.data ?? []) (g[p.code.split(".")[0]] ??= []).push(p);
    return Object.entries(g);
  }, [perms.data]);

  if (roles.isLoading || perms.isLoading) return <Loading />;
  if (roles.error || perms.error) return <ErrorBox error={roles.error ?? perms.error} />;
  const list = roles.data ?? [];
  const dirty = (r: any) => [...(draft[r.id] ?? [])].sort().join() !== [...r.permissions].sort().join();
  const toggle = (rid: number, code: string, on: boolean) =>
    setDraft((d) => ({ ...d, [rid]: on ? [...(d[rid] ?? []), code] : (d[rid] ?? []).filter((c) => c !== code) }));

  return (
    <Card>
      <CardHeader title="Permission matrix"
        description="The Super Administrator always holds every permission. The Employee role is self-service only. You can only grant permissions you hold yourself. A role that can manage the question bank or examinations can see the answer keys, so people with that role are never given an examination and are not offered as candidates." />
      <div className="max-h-[72vh] overflow-auto">
        <table className="min-w-full border-separate border-spacing-0 text-sm">
          <thead>
            <tr>
              <th className="sticky left-0 top-0 z-20 min-w-[260px] border-b border-r border-slate-200 bg-slate-50 px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wide text-slate-500">Permission</th>
              {list.map((r) => (
                <th key={r.id} className="sticky top-0 z-10 min-w-[104px] border-b border-slate-200 bg-slate-50 px-2 py-2 text-center text-xs font-semibold text-slate-700" title={r.description ?? undefined}>
                  {r.name}
                  {(r.code === "super_admin" || (draft[r.id] ?? r.permissions).some((c: string) => c === "questions.manage" || c === "assessments.manage")) && (
                    <span className="mt-1 block rounded-full bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium normal-case text-amber-700" title="This role can see the answer keys, so its people are never given an examination.">Never sits exams</span>
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {groups.map(([group, items]) => (
              <GroupRows key={group} group={group} items={items} roles={list} draft={draft} toggle={toggle} isSuper={isSuper} mine={mine} />
            ))}
            <tr>
              <td className="sticky left-0 z-10 border-r border-slate-200 bg-white px-3 py-2.5 text-xs text-slate-500">Changes</td>
              {list.map((r) => {
                const locked = r.code === "super_admin" || r.code === "employee";
                return (
                  <td key={r.id} className="px-2 py-2.5 text-center">
                    {locked ? <span className="text-[11px] text-slate-400">Fixed</span> : (
                      <div className="flex flex-col items-center gap-1">
                        <Button size="sm" disabled={!dirty(r)} loading={save.isPending && save.variables?.id === r.id}
                          onClick={() => save.mutate({ id: r.id, codes: draft[r.id] ?? [] })}>Save</Button>
                        {dirty(r) && <button type="button" className="text-[11px] text-slate-500 hover:underline" onClick={() => setDraft((d) => ({ ...d, [r.id]: [...r.permissions] }))}>Reset</button>}
                      </div>
                    )}
                  </td>
                );
              })}
            </tr>
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function GroupRows({ group, items, roles, draft, toggle, isSuper, mine }: {
  group: string; items: any[]; roles: any[]; draft: Record<number, string[]>; toggle: (rid: number, code: string, on: boolean) => void; isSuper: boolean; mine: Set<string>;
}) {
  return (
    <>
      <tr>
        <td colSpan={roles.length + 1} className="sticky left-0 border-b border-slate-100 bg-slate-50/60 px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{group}</td>
      </tr>
      {items.map((p) => (
        <tr key={p.code} className="hover:bg-slate-50/50">
          <td className="sticky left-0 z-10 border-b border-r border-slate-100 bg-white px-3 py-1.5">
            <div className="font-mono text-xs text-slate-800">{p.code}</div>
            <div className="text-[11px] text-slate-500">{p.description}</div>
          </td>
          {roles.map((r) => {
            const superRow = r.code === "super_admin";
            const empRow = r.code === "employee";
            const checked = superRow || (draft[r.id] ?? []).includes(p.code);
            const disabled = superRow || empRow || (!isSuper && !mine.has(p.code));
            return (
              <td key={r.id} className="border-b border-slate-100 px-2 py-1.5 text-center">
                <input type="checkbox" aria-label={`${r.name}: ${p.code}`} checked={checked} disabled={disabled}
                  className={cn("h-4 w-4 rounded border-slate-300 text-accent-600 focus:ring-accent-500", disabled && "opacity-50")}
                  onChange={(e) => toggle(r.id, p.code, e.target.checked)} />
              </td>
            );
          })}
        </tr>
      ))}
    </>
  );
}

// ---------------------------------------------------------------- rating framework

function RatingTab() {
  const { can } = useAuth();
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-3">
      <div className="xl:col-span-2"><CriteriaCard editable={can("performance.cycles")} /></div>
      <ThresholdsCard editable={can("settings.manage")} />
    </div>
  );
}

function CriteriaCard({ editable }: { editable: boolean }) {
  const q = useQuery({ queryKey: ["performance-criteria"], queryFn: () => get<any[]>("/performance/criteria") });
  const [rows, setRows] = useState<{ level: number; label: string; description: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (q.data) setRows(q.data.map((c) => ({ level: c.level, label: c.label ?? "", description: c.description ?? "" }))); }, [q.data]);
  const save = useAction((b: any) => put("/performance/criteria", b), { success: "Rating criteria saved", invalidate: [["performance-criteria"]] });
  const submit = () => {
    if (rows.some((r) => !r.label.trim() || !r.description.trim())) return setErr("Every level needs a label and a description");
    setErr(null);
    save.mutate(rows.map((r) => ({ level: r.level, label: r.label.trim(), description: r.description.trim() })));
  };
  return (
    <Card>
      <CardHeader title="Rating levels" description="Labels and guidance shown to reviewers for each monthly rating level."
        actions={editable && rows.length > 0 && <Button size="sm" onClick={submit} loading={save.isPending}>Save levels</Button>} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !rows.length ? (
        <EmptyState icon={<Star />} title="No rating criteria configured" />
      ) : (
        <div className="divide-y divide-slate-100">
          {rows.map((r, i) => (
            <div key={r.level} className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-[48px_240px_1fr]">
              <div className="text-2xl font-semibold tabular-nums text-slate-300">{r.level}</div>
              <Field label="Label"><Input value={r.label} disabled={!editable} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} /></Field>
              <Field label="Description"><Textarea rows={2} value={r.description} disabled={!editable} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} /></Field>
            </div>
          ))}
        </div>
      )}
      {(err || save.error) && <div className="px-5 pb-4">{err && <InlineError error={err} />}<InlineError error={save.error} /></div>}
    </Card>
  );
}

function ThresholdsCard({ editable }: { editable: boolean }) {
  const q = useQuery({ queryKey: ["organization"], queryFn: () => get("/organization") });
  const criteria = useQuery({ queryKey: ["performance-criteria"], queryFn: () => get<any[]>("/performance/criteria") });
  const [vals, setVals] = useState<string[]>(["", "", "", ""]);
  const [err, setErr] = useState<string | null>(null);
  const stored: number[] | undefined = q.data?.settings?.rating_thresholds;
  useEffect(() => { if (stored) setVals(stored.map(String)); }, [stored]);
  const save = useAction((b: any) => put("/organization/settings", b), { success: "Thresholds saved", invalidate: [["organization"]] });
  const label = (lvl: number) => criteria.data?.find((c) => c.level === lvl)?.label ?? RATING_LABELS[lvl];
  const submit = () => {
    const n = vals.map(Number);
    if (vals.some((v) => v.trim() === "") || n.some((x) => Number.isNaN(x) || x < 0 || x > 100)) return setErr("Enter four numbers between 0 and 100");
    if (n.some((x, i) => i > 0 && x < n[i - 1])) return setErr("Thresholds must be in ascending order");
    setErr(null);
    save.mutate({ rating_thresholds: n });
  };
  return (
    <Card className="self-start">
      <CardHeader title="Score thresholds" description="Minimum weighted score (0–100) for each system-suggested rating."
        actions={editable && stored && <Button size="sm" onClick={submit} loading={save.isPending}>Save</Button>} />
      {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} /></div> : !q.data?.settings ? (
        <p className="p-5 text-sm text-slate-500">You need the settings permission to view thresholds.</p>
      ) : (
        <div className="space-y-3 p-5">
          <div className="flex items-center justify-between text-sm">
            <span className="text-slate-600">1 · {label(1)}</span><span className="text-xs text-slate-500">below {vals[0] || "—"}</span>
          </div>
          {vals.map((v, i) => (
            <div key={i} className="flex items-center justify-between gap-3">
              <span className="text-sm text-slate-700">{i + 2} · {label(i + 2)}</span>
              <div className="flex items-center gap-1.5">
                <span className="text-xs text-slate-500">≥</span>
                <Input className="w-20 text-right" type="number" min={0} max={100} value={v} disabled={!editable}
                  onChange={(e) => setVals(vals.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`Threshold for level ${i + 2}`} />
              </div>
            </div>
          ))}
          {err && <InlineError error={err} />}
          <InlineError error={save.error} />
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- weights

const COMPONENTS = [
  ["skills", "Skills"], ["work", "Work"], ["goals", "Goals"], ["assessments", "Assessments"], ["learning", "Learning"],
] as const;
type Weights = Record<(typeof COMPONENTS)[number][0], string>;
const toForm = (w?: Record<string, number> | null): Weights =>
  Object.fromEntries(COMPONENTS.map(([k]) => [k, w?.[k] != null ? String(w[k]) : "0"])) as Weights;
const total = (w: Weights) => COMPONENTS.reduce((s, [k]) => s + (Number(w[k]) || 0), 0);

function WeightsTab() {
  const { can } = useAuth();
  const editable = can("performance.cycles");
  const q = useQuery({ queryKey: ["performance-weights"], queryFn: () => get<any[]>("/performance/weights") });
  const [edit, setEdit] = useState<{ row: any | null; override: boolean } | null>(null);
  const remove = useAction((id: number) => del(`/performance/weights/${id}`), { success: "Override removed", invalidate: [["performance-weights"]] });
  const rec = useQuery({ queryKey: ["performance-weights", "recommended"], queryFn: () => get<any>("/performance/weights/recommended") });
  const reset = useAction(() => post("/performance/weights/reset-defaults"), {
    success: "Recommended weights applied to the organization default", invalidate: [["performance-weights"]],
  });
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox error={q.error} />;
  const rows = q.data ?? [];
  const def = rows.find((w) => w.department_id == null && w.designation_id == null);
  const overrides = rows.filter((w) => w !== def);
  const cells = (w: any) => COMPONENTS.map(([k]) => <Td key={k} className="text-right tabular-nums">{w.weights?.[k] ?? 0}%</Td>);

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader title="Organization default" description="Used when no department or designation override applies. Components must total 100%."
          actions={editable && <span className="flex gap-2">
            {rec.data && !rec.data.matches_recommended && (
              <ConfirmButton title="Reset to recommended defaults" confirmLabel="Apply recommended weights"
                message={`Replace the organization default with the recommended weights: ${COMPONENTS.map(([k, l]) => `${l} ${rec.data.weights[k]}%`).join(", ")}. Department and designation overrides are not changed. Reviews already approved keep the weights they used; open reviews use the new weights on their next refresh.`}
                onConfirm={() => reset.mutateAsync(undefined)}>Reset to recommended</ConfirmButton>
            )}
            <Button size="sm" variant="secondary" onClick={() => setEdit({ row: def ?? null, override: false })}>{def ? "Edit default" : "Set default"}</Button>
          </span>} />
        {def ? (
          <div className="grid grid-cols-2 gap-3 p-5 sm:grid-cols-5">
            {COMPONENTS.map(([k, l]) => (
              <div key={k} className="rounded-md border border-slate-200 px-3 py-2.5">
                <div className="text-xs text-slate-500">{l}</div>
                <div className="text-xl font-semibold tabular-nums text-slate-900">{def.weights?.[k] ?? 0}%</div>
              </div>
            ))}
          </div>
        ) : <EmptyState icon={<SlidersHorizontal />} title="No organization default set" />}
        {rec.data && (
          <p className="border-t border-slate-100 px-5 py-2.5 text-xs text-slate-500">
            Recommended: {COMPONENTS.map(([k, l]) => `${l} ${rec.data.weights[k]}%`).join(" · ")}.
            {rec.data.matches_recommended ? " The organization default matches." : " Existing defaults are never changed automatically."}
            {" "}Learning is 0% by default; give it a weight to include it.
          </p>
        )}
      </Card>
      <Card>
        <CardHeader title="Overrides" description="Most specific wins: department + designation, then designation, then department."
          actions={editable && <Button size="sm" onClick={() => setEdit({ row: null, override: true })}><Plus className="h-3.5 w-3.5" /> Add override</Button>} />
        {!overrides.length ? <EmptyState icon={<SlidersHorizontal />} title="No overrides" description="All employees use the organization default." /> : (
          <Table>
            <THead><Th>Department</Th><Th>Designation</Th>{COMPONENTS.map(([k, l]) => <Th key={k} className="text-right">{l}</Th>)}{editable && <Th />}</THead>
            <TBody>
              {overrides.map((w) => (
                <tr key={w.id}>
                  <Td>{w.department ?? <span className="text-slate-400">Any</span>}</Td>
                  <Td>{w.designation ?? <span className="text-slate-400">Any</span>}</Td>
                  {cells(w)}
                  {editable && (
                    <Td>
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="ghost" onClick={() => setEdit({ row: w, override: true })}>Edit</Button>
                        <ConfirmButton title="Remove override?" variant="danger" confirmLabel="Remove"
                          message="Employees in this scope will fall back to the next applicable weights. Reviews already computed keep the weights they used."
                          onConfirm={() => remove.mutateAsync(w.id)}>Remove</ConfirmButton>
                      </div>
                    </Td>
                  )}
                </tr>
              ))}
            </TBody>
          </Table>
        )}
      </Card>
      <WeightsDialog state={edit} onClose={() => setEdit(null)} defaults={def?.weights} />
    </div>
  );
}

function WeightsDialog({ state, onClose, defaults }: { state: { row: any | null; override: boolean } | null; onClose: () => void; defaults?: Record<string, number> }) {
  const [dept, setDept] = useState("");
  const [desig, setDesig] = useState("");
  const [w, setW] = useState<Weights>(toForm());
  const [err, setErr] = useState<string | null>(null);
  const depts = useDepartments();
  const desigs = useDesignations();
  useEffect(() => {
    if (!state) return;
    setErr(null);
    setDept(state.row?.department_id ? String(state.row.department_id) : "");
    setDesig(state.row?.designation_id ? String(state.row.designation_id) : "");
    setW(toForm(state.row?.weights ?? defaults));
  }, [state, defaults]);
  const save = useAction((b: any) => put("/performance/weights", b), { success: "Weights saved", invalidate: [["performance-weights"]], onSuccess: onClose });
  const t = total(w);
  const ok = Math.abs(t - 100) < 0.01 && COMPONENTS.every(([k]) => Number(w[k]) >= 0 && w[k].trim() !== "");
  const existing = !!state?.row;
  const submit = () => {
    if (state?.override && !dept && !desig) return setErr("Choose a department, a designation, or both");
    if (!ok) return setErr("Weights must be non-negative and total exactly 100");
    setErr(null);
    save.mutate({
      department_id: state?.override && dept ? Number(dept) : null, designation_id: state?.override && desig ? Number(desig) : null,
      weights: Object.fromEntries(COMPONENTS.map(([k]) => [k, Number(w[k])])),
    });
  };
  return (
    <Dialog open={!!state} onOpenChange={(o) => !o && onClose()}
      title={!state?.override ? "Organization default weights" : existing ? "Edit override" : "Add override"}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!ok} onClick={submit} loading={save.isPending}>Save weights</Button></>}>
      <div className="space-y-4">
        {state?.override && (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Department">
              <Select value={dept} disabled={existing} onChange={(e) => setDept(e.target.value)}>
                <option value="">Any</option>
                {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
            <Field label="Designation">
              <Select value={desig} disabled={existing} onChange={(e) => setDesig(e.target.value)}>
                <option value="">Any</option>
                {desigs.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
          </div>
        )}
        <div className="space-y-2">
          {COMPONENTS.map(([k, l]) => (
            <div key={k} className="flex items-center justify-between gap-3">
              <span className="text-sm text-slate-700">{l}</span>
              <div className="flex items-center gap-1.5">
                <Input className="w-24 text-right" type="number" min={0} max={100} step={0.5} value={w[k]} aria-label={`${l} weight`}
                  onChange={(e) => setW({ ...w, [k]: e.target.value })} />
                <span className="text-xs text-slate-500">%</span>
              </div>
            </div>
          ))}
          <div className={cn("flex items-center justify-between border-t border-slate-200 pt-2 text-sm font-semibold", ok ? "text-emerald-700" : "text-red-700")}>
            <span>Total</span><span className="tabular-nums">{Number.isInteger(t) ? t : t.toFixed(2)}% {ok ? "" : "(must be 100%)"}</span>
          </div>
        </div>
        {err && <InlineError error={err} />}
        <InlineError error={save.error} />
      </div>
    </Dialog>
  );
}
