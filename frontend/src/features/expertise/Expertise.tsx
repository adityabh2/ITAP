/**
 * My Expertise: the technologies, tools and topics a person works with. One compact card with chips and one action
 * that opens a search-and-pick panel. The level is the person's own word and needs no approval. A topic is what someone says they work
 * with; it is never a verified skill and it assigns no examination.
 *
 *  - MyExpertiseCard         the signed-in person's own list (dashboard and profile)
 *  - EmployeeExpertiseCard   a person's list on their admin page (editable with employees.manage)
 *  - AssignTopicsButton      add topics to chosen people or a whole department
 *  - TopicCatalogButton      the organisation's suggestions: add, mark, remove
 *  - ExamTopics             topics an examination covers, and the people who list them (create-exam wizard)
 *  - TopicFilter             "people who list this topic" filter for the employee list
 */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Check, Pencil, Plus, Search, Sparkles, Star, Tags, Trash2, X } from "lucide-react";
import { Badge, Button, Card, CardHeader, ConfirmButton, Dialog, ErrorBox, Input, Select, SkeletonText } from "@/components/ui";
import { del, get, patch, post, put, qs } from "@/services/api-client";
import { useAction, useDepartments, useEmployeeOptions } from "@/hooks/useApi";
import { cn } from "@/utils";
import { hasTopic, LEVELS, levelLabel, levelsFor, levelsOf, sameTopics, tidyTopic, toggleTopic, topicProblem, type Levels, type Topic } from "./topics";

type Suggestions = { role: Topic[]; popular: Topic[]; department: Topic[]; recent: Topic[]; results: Topic[]; exact: boolean };
const KEYS = [["my-expertise"], ["employee-expertise"], ["expertise-suggestions"], ["expertise-topics"], ["employees"]];

function useDebounced<T>(value: T, ms = 220): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

export function TopicChip({ name, onRemove, muted, level }: { name: string; onRemove?: () => void; muted?: boolean; level?: number | null }) {
  return (
    <span className={cn("inline-flex max-w-full items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
      muted ? "border-slate-200 bg-slate-50 text-slate-600" : "border-accent-200 bg-accent-50 text-accent-800")}>
      <span className="truncate">{name}</span>{levelLabel(level) && <span className="font-normal opacity-75">· {levelLabel(level)}</span>}
      {onRemove && (
        <button type="button" onClick={onRemove} aria-label={`Remove ${name}`}
          className="-mr-1 grid h-4 w-4 shrink-0 place-items-center rounded-full text-accent-600 transition-colors hover:bg-accent-200 hover:text-accent-900">
          <X className="h-3 w-3" aria-hidden />
        </button>
      )}
    </span>
  );
}

function Pickable({ name, on, people, onClick }: { name: string; on: boolean; people?: number; onClick: () => void }) {
  return (
    <button type="button" aria-pressed={on} onClick={onClick} title={people ? `${people} ${people === 1 ? "person lists" : "people list"} this` : undefined}
      className={cn("inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-all duration-150 active:scale-95",
        on ? "border-accent-600 bg-accent-600 text-white shadow-sm" : "border-slate-200 bg-white text-slate-700 hover:border-accent-300 hover:bg-accent-50")}>
      {on ? <Check className="h-3 w-3" aria-hidden /> : <Plus className="h-3 w-3 text-slate-400" aria-hidden />}
      {name}
    </button>
  );
}

function Group({ title, topics, selected, onToggle }: { title: string; topics: Topic[]; selected: string[]; onToggle: (n: string) => void }) {
  if (!topics.length) return null;
  return (
    <div>
      <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{title}</p>
      <div className="flex flex-wrap gap-1.5">
        {topics.map((t) => <Pickable key={t.id} name={t.name} people={t.people} on={hasTopic(selected, t.name)} onClick={() => onToggle(t.name)} />)}
      </div>
    </div>
  );
}

/** The chosen topics, each with an optional "how well do you know it". */
function SelectedLevels({ selected, levels, onLevels, onRemove }: { selected: string[]; levels: Levels; onLevels: (l: Levels) => void; onRemove: (n: string) => void }) {
  return (
    <ul className="divide-y divide-slate-100 rounded-control border border-slate-200">
      {selected.map((n) => (
        <li key={n.toLowerCase()} className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 py-2">
          <span className="min-w-[7rem] flex-1 truncate text-sm font-medium text-slate-900">{n}</span>
          <span role="radiogroup" aria-label={`How well do you know ${n}?`} className="inline-flex rounded-control border border-slate-200 p-0.5">
            {LEVELS.map((l) => (
              <button key={l.value} type="button" role="radio" aria-checked={levels[n] === l.value} onClick={() => onLevels({ ...levels, [n]: levels[n] === l.value ? null : l.value })}
                className={cn("rounded px-2.5 py-1 text-xs font-medium transition-colors", levels[n] === l.value ? "bg-accent-600 text-white" : "text-slate-600 hover:bg-slate-100")}>{l.label}</button>
            ))}
          </span>
          <button type="button" onClick={() => onRemove(n)} aria-label={`Remove ${n}`} className="grid h-7 w-7 place-items-center rounded-control text-slate-500 hover:bg-slate-100 hover:text-slate-900"><X aria-hidden className="h-4 w-4" /></button>
        </li>
      ))}
    </ul>
  );
}

/** Search, suggestions and the current selection. Used by every topic dialog. With `onLevels` the person also says how
 *  well they know each one; `role` names a department and designation chosen on the same form but not saved yet. */
export function TopicChooser({ selected, onChange, userId, levels, onLevels, role }: {
  selected: string[]; onChange: (names: string[]) => void; userId?: number; levels?: Levels; onLevels?: (l: Levels) => void;
  role?: { department_id?: string; designation_id?: string };
}) {
  const [text, setText] = useState("");
  const q = useDebounced(tidyTopic(text));
  const s = useQuery({
    queryKey: ["expertise-suggestions", userId ?? "me", q, role],
    queryFn: () => get<Suggestions>(`/expertise/suggestions${qs({ q: q || undefined, user_id: userId, ...role })}`),
    placeholderData: keepPreviousData, staleTime: 30_000,
  });
  const toggle = (name: string) => { if (!topicProblem(selected, name)) onChange(toggleTopic(selected, name)); };
  const typed = tidyTopic(text);
  const problem = typed ? topicProblem(selected, typed) : null;
  const canAddNew = !!typed && typed === q && !!s.data && !s.data.exact && !hasTopic(selected, typed) && !problem;
  const addTyped = () => {
    if (!typed || problem) return;
    const match = s.data?.results.find((t) => t.name.toLowerCase() === typed.toLowerCase());
    if (!hasTopic(selected, typed)) onChange([...selected, match?.name ?? typed]);
    setText("");
  };
  const d = s.data;
  const needed = d?.role ?? [];
  // Each topic is offered once: under the role first, then the department, then the rest.
  const inRole = new Set(needed.map((t) => t.name));
  const inDept = (d?.department ?? []).filter((t) => !inRole.has(t.name));
  const others = (d?.popular ?? []).filter((t) => !inRole.has(t.name) && !inDept.some((x) => x.name === t.name)).slice(0, needed.length ? 8 : 12);
  const nothing = d && !q && !needed.length && !d.popular.length && !d.department.length && !d.recent.length;
  return (
    <div className="space-y-4">
      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" aria-hidden />
        <Input autoFocus className="pl-8" placeholder="Search or type a topic, e.g. Docker" value={text} maxLength={80} aria-label="Search topics"
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addTyped(); } }} />
      </div>
      {problem && <p className="text-xs text-red-600" role="alert">{problem}</p>}
      <div className="min-h-[2rem]">
        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Selected{selected.length ? ` (${selected.length})` : ""}</p>
        {selected.length && levels && onLevels ? <SelectedLevels selected={selected} levels={levels} onLevels={onLevels} onRemove={(n) => onChange(toggleTopic(selected, n))} /> : selected.length ? (
          <div className="flex flex-wrap gap-1.5">{selected.map((n) => <TopicChip key={n.toLowerCase()} name={n} onRemove={() => onChange(toggleTopic(selected, n))} />)}</div>
        ) : <p className="text-xs text-slate-500">Nothing selected yet. Pick from the suggestions or type your own.</p>}
      </div>
      {s.error ? <ErrorBox error={s.error} onRetry={() => s.refetch()} /> : !d ? <SkeletonText lines={3} /> : q ? (
        <div className="space-y-3">
          <Group title="Matching topics" topics={d.results} selected={selected} onToggle={toggle} />
          {canAddNew && (
            <button type="button" onClick={addTyped}
              className="flex w-full items-center gap-2 rounded-control border border-dashed border-accent-300 bg-accent-50/50 px-3 py-2 text-left text-sm text-accent-800 transition-colors hover:bg-accent-50">
              <Plus className="h-4 w-4 shrink-0" aria-hidden /> Add <span className="font-semibold">“{typed}”</span> as a new topic
            </button>
          )}
          {!d.results.length && !canAddNew && <p className="text-xs text-slate-500">No topic matches yet.</p>}
        </div>
      ) : nothing ? (
        <p className="rounded-control border border-dashed border-slate-200 px-3 py-3 text-xs text-slate-500">No suggestions yet. Type a topic above and press Enter to add it.</p>
      ) : (
        <div className="space-y-3">
          <Group title="Required for this role" topics={needed} selected={selected} onToggle={toggle} />
          <Group title="Common in this department" topics={inDept} selected={selected} onToggle={toggle} />
          <Group title="Other skills" topics={others} selected={selected} onToggle={toggle} />
        </div>
      )}
    </div>
  );
}

function TopicDialog({ title, description, initial, initialLevels, userId, saving, onSave, onClose }: {
  title: string; description: ReactNode; initial: string[]; initialLevels?: Levels; userId?: number; saving: boolean;
  onSave: (names: string[], levels: Levels) => void; onClose: () => void;
}) {
  const [sel, setSel] = useState(initial);
  const [levels, setLevels] = useState<Levels>(initialLevels ?? {});
  const dirty = !sameTopics(sel, initial) || sel.some((n) => (levels[n] ?? null) !== (initialLevels?.[n] ?? null));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={title} description={description} dirty={dirty}
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!dirty} loading={saving} onClick={() => onSave(sel, levels)}>Save</Button></>}>
      <TopicChooser selected={sel} onChange={setSel} userId={userId} levels={initialLevels && levels} onLevels={initialLevels && setLevels} />
    </Dialog>
  );
}

function Chips({ topics, empty }: { topics: Topic[]; empty: ReactNode }) {
  if (!topics.length) return <>{empty}</>;
  return <div className="flex flex-wrap gap-1.5">{topics.map((t) => <TopicChip key={t.id} name={t.name} level={t.level} />)}</div>;
}

/** The signed-in person's own topics. */
export function MyExpertiseCard({ className }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["my-expertise"], queryFn: () => get<{ topics: Topic[] }>("/me/expertise"), staleTime: 60_000 });
  const save = useAction((b: { topics: string[]; levels: Levels }) => put("/me/expertise", b), {
    success: "Your expertise is updated", invalidate: KEYS, onSuccess: () => setOpen(false),
  });
  const topics = q.data?.topics ?? [];
  return (
    <Card className={className}>
      <CardHeader icon={<Sparkles />} title="My Expertise"
        description="The skills you say you work with. Your assessments use them; they are not a verified level."
        actions={topics.length ? <Button size="sm" variant="secondary" onClick={() => setOpen(true)}><Pencil className="h-4 w-4" /> Update</Button> : undefined} />
      <div className="p-5">
        {q.isLoading ? <SkeletonText lines={2} /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
          <Chips topics={topics} empty={(
            <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm font-semibold text-slate-900">Build your expertise profile</p>
                <p className="mt-0.5 text-xs text-slate-500">Tell us what you work with, so your assessments fit your job.</p>
              </div>
              <Button onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Add skills</Button>
            </div>
          )} />
        )}
      </div>
      {open && <TopicDialog title="My Expertise" description="Pick what you work with and say how well you know it. You can change this at any time." initial={topics.map((t) => t.name)} initialLevels={levelsOf(topics)}
        saving={save.isPending} onSave={(n, l) => save.mutate({ topics: n, levels: { ...Object.fromEntries(n.map((x) => [x, null])), ...levelsFor(n, l) } })} onClose={() => setOpen(false)} />}
    </Card>
  );
}

/** A person's topics on their admin page. */
export function EmployeeExpertiseCard({ uid, name, canManage }: { uid: number; name: string; canManage: boolean }) {
  const [open, setOpen] = useState(false);
  const q = useQuery({ queryKey: ["employee-expertise", uid], queryFn: () => get<{ topics: Topic[] }>(`/employees/${uid}/expertise`) });
  const save = useAction((names: string[]) => put(`/employees/${uid}/expertise`, { topics: names }), {
    success: `Expertise updated for ${name}`, invalidate: KEYS, onSuccess: () => setOpen(false),
  });
  const topics = q.data?.topics ?? [];
  return (
    <Card>
      <CardHeader icon={<Sparkles />} title="Expertise" description="What this person says they work with. Not a verified level."
        actions={canManage ? <Button size="sm" variant="secondary" onClick={() => setOpen(true)}><Tags className="h-4 w-4" /> {topics.length ? "Edit topics" : "Add topics"}</Button> : undefined} />
      <div className="p-5">
        {q.isLoading ? <SkeletonText lines={2} /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} />
          : <Chips topics={topics} empty={<p className="text-sm text-slate-500">No topics added yet.</p>} />}
      </div>
      {open && <TopicDialog title={`Expertise: ${name}`} description="Add or remove topics for this person. They can change the list themselves too."
        initial={topics.map((t) => t.name)} userId={uid} saving={save.isPending} onSave={(n) => save.mutate(n)} onClose={() => setOpen(false)} />}
    </Card>
  );
}

/** Add topics to several people or a whole department in one go. Never removes a topic. */
export function AssignTopicsButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}><Tags className="h-4 w-4" /> Add skills to employees</Button>
      {open && <AssignDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function AssignDialog({ onClose }: { onClose: () => void }) {
  const [sel, setSel] = useState<string[]>([]);
  const [who, setWho] = useState<"department" | "people">("department");
  const [dept, setDept] = useState("");
  const [ids, setIds] = useState<number[]>([]);
  const [find, setFind] = useState("");
  const depts = useDepartments();
  const people = useEmployeeOptions();
  const shown = useMemo(() => {
    const f = find.trim().toLowerCase();
    return (people.data ?? []).filter((p) => !f || p.full_name.toLowerCase().includes(f) || p.email.toLowerCase().includes(f)).slice(0, 100);
  }, [people.data, find]);
  const save = useAction(() => post<{ people: number; added: number }>("/expertise/assign",
    { topics: sel, user_ids: who === "people" ? ids : [], department_id: who === "department" && dept ? Number(dept) : null }), {
    success: (r) => r.added ? `Added to ${r.people} ${r.people === 1 ? "person" : "people"}` : "They already had these topics",
    invalidate: KEYS, onSuccess: onClose,
  });
  const ready = sel.length > 0 && (who === "department" ? !!dept : ids.length > 0);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Add skills to employees" dirty={sel.length > 0 || ids.length > 0} wide
      description="Adds the topics to each person's expertise. Nothing is removed, and no examination is assigned."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!ready} loading={save.isPending} onClick={() => save.mutate(undefined)}>Add topics</Button></>}>
      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <div>
          <p className="mb-2 text-sm font-semibold text-slate-900">1. Topics</p>
          <TopicChooser selected={sel} onChange={setSel} />
        </div>
        <div>
          <p className="mb-2 text-sm font-semibold text-slate-900">2. Who gets them</p>
          <div className="mb-3 inline-flex rounded-control border border-slate-200 p-0.5 text-xs font-medium" role="tablist">
            {(["department", "people"] as const).map((k) => (
              <button key={k} type="button" role="tab" aria-selected={who === k} onClick={() => setWho(k)}
                className={cn("rounded px-3 py-1.5 transition-colors", who === k ? "bg-accent-600 text-white" : "text-slate-600 hover:bg-slate-50")}>
                {k === "department" ? "A whole department" : "Chosen employees"}
              </button>
            ))}
          </div>
          {who === "department" ? (
            <div>
              <Select aria-label="Department" value={dept} onChange={(e) => setDept(e.target.value)}>
                <option value="">Choose a department</option>
                {depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
              <p className="mt-2 text-xs text-slate-500">Everyone in the department gets the topics now. People who join later see them as suggestions.</p>
            </div>
          ) : (
            <div>
              <Input placeholder="Search employees" value={find} onChange={(e) => setFind(e.target.value)} aria-label="Search employees" />
              <ul className="mt-2 max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-control border border-slate-200">
                {shown.map((p) => {
                  const on = ids.includes(p.id);
                  return (
                    <li key={p.id}>
                      <label className="flex cursor-pointer items-center gap-2.5 px-3 py-2 text-sm hover:bg-slate-50">
                        <input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-accent-600" checked={on}
                          onChange={() => setIds(on ? ids.filter((i) => i !== p.id) : [...ids, p.id])} />
                        <span className="min-w-0 flex-1"><span className="block truncate text-slate-900">{p.full_name}</span><span className="block truncate text-xs text-slate-500">{p.email}</span></span>
                      </label>
                    </li>
                  );
                })}
                {!shown.length && <li className="px-3 py-3 text-xs text-slate-500">{people.isLoading ? "Loading…" : "No employees match."}</li>}
              </ul>
              <p className="mt-2 text-xs text-slate-500">{ids.length} selected</p>
            </div>
          )}
        </div>
      </div>
    </Dialog>
  );
}

/** The organisation's topic list: which are offered as suggestions, how many people list each, and removal. */
export function TopicCatalogButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="ghost" onClick={() => setOpen(true)}><Star className="h-4 w-4" /> Suggested skills</Button>
      {open && <CatalogDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function CatalogDialog({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const q = useQuery({ queryKey: ["expertise-topics"], queryFn: () => get<Topic[]>("/expertise/topics") });
  const add = useAction((n: string) => post("/expertise/topics", { name: n }), { success: "Suggestion added", invalidate: KEYS, onSuccess: () => setName("") });
  const mark = useAction((t: Topic) => patch(`/expertise/topics/${t.id}`, { suggested: !t.suggested }), { invalidate: KEYS });
  const remove = useAction((t: Topic) => del(`/expertise/topics/${t.id}`), { success: "Topic removed", invalidate: KEYS });
  const typed = tidyTopic(name);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Suggested skills"
      description="Starred topics are offered to everyone when they add topics. Remove a topic that is inappropriate or a duplicate; it is taken off everyone's list."
      footer={<Button variant="secondary" onClick={onClose}>Done</Button>}>
      <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (typed) add.mutate(typed); }}>
        <Input placeholder="Add a suggested topic, e.g. Terraform" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-label="New suggested topic" />
        <Button type="submit" disabled={!typed} loading={add.isPending}><Plus className="h-4 w-4" /> Add</Button>
      </form>
      {q.isLoading ? <SkeletonText lines={4} /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : !q.data?.length ? (
        <p className="text-sm text-slate-500">No topics yet. Add the ones you want to offer, or let employees add their own.</p>
      ) : (
        <ul className="divide-y divide-slate-100 rounded-control border border-slate-200">
          {q.data.map((t) => (
            <li key={t.id} className="flex items-center gap-2 px-3 py-2">
              <button type="button" aria-pressed={!!t.suggested} aria-label={t.suggested ? `Stop suggesting ${t.name}` : `Suggest ${t.name} to everyone`}
                onClick={() => mark.mutate(t)} className="grid h-7 w-7 place-items-center rounded-full transition-colors hover:bg-slate-100">
                <Star className={cn("h-4 w-4", t.suggested ? "fill-amber-400 text-amber-500" : "text-slate-300")} aria-hidden />
              </button>
              <span className="min-w-0 flex-1 truncate text-sm text-slate-900">{t.name}</span>
              <Badge tone="slate">{t.people} {t.people === 1 ? "person" : "people"}</Badge>
              <ConfirmButton variant="ghost" title={`Remove "${t.name}"?`} confirmLabel="Remove"
                message={t.people ? `It is removed from ${t.people} ${t.people === 1 ? "person's" : "people's"} expertise as well.` : "Nobody lists this topic."}
                onConfirm={() => remove.mutateAsync(t)}><Trash2 className="h-4 w-4 text-slate-400" aria-label={`Remove ${t.name}`} /></ConfirmButton>
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

/** "People who list this topic" filter for the employee list. Hidden while there are no topics. */
export function TopicFilter({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const q = useQuery({ queryKey: ["expertise-topics"], queryFn: () => get<Topic[]>("/expertise/topics"), staleTime: 60_000 });
  const used = (q.data ?? []).filter((t) => (t.people ?? 0) > 0 || String(t.id) === value);
  if (!used.length) return null;
  return (
    <Select className="w-44" aria-label="Skill they listed" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Any listed skill</option>
      {used.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.people})</option>)}
    </Select>
  );
}

type Match = { id: number; full_name: string; department: string | null; matched: string[] };

/** Topics an examination covers. Shows who lists them so the administrator can add those people; nobody is assigned
 *  automatically. */
export function ExamTopics({ topics, onTopics, userIds, onUserIds }: {
  topics: string[]; onTopics: (names: string[]) => void; userIds: number[]; onUserIds: (ids: number[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const people = useQuery({
    queryKey: ["expertise-people", [...topics].map((t) => t.toLowerCase()).sort().join(",")], enabled: topics.length > 0,
    queryFn: () => get<Match[]>(`/expertise/people${qs({ topics: topics.join(",") })}`), placeholderData: keepPreviousData,
  });
  const matches = topics.length ? people.data ?? [] : [];
  const missing = matches.filter((m) => !userIds.includes(m.id));
  return (
    <div className="rounded-control border border-slate-200 bg-slate-50/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">Topics this examination covers</p>
          <p className="mt-0.5 text-xs text-slate-500">Optional. Used to find people who list these topics under My Expertise. Choosing a topic assigns nobody.</p>
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={() => setOpen(true)}><Tags className="h-4 w-4" /> {topics.length ? "Edit topics" : "Choose topics"}</Button>
      </div>
      {topics.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">{topics.map((n) => <TopicChip key={n.toLowerCase()} name={n} onRemove={() => onTopics(toggleTopic(topics, n))} />)}</div>
      )}
      {topics.length > 0 && (people.error ? <div className="mt-3"><ErrorBox error={people.error} onRetry={() => people.refetch()} /></div> : !people.data ? <div className="mt-3"><SkeletonText lines={2} /></div> : !matches.length ? (
        <p className="mt-3 text-xs text-slate-500">Nobody lists these topics yet.</p>
      ) : (
        <div className="mt-3">
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-medium text-slate-700">{matches.length} {matches.length === 1 ? "person lists" : "people list"} these topics</p>
            {missing.length > 0 && <Button type="button" size="sm" variant="ghost" onClick={() => onUserIds([...userIds, ...missing.map((m) => m.id)])}><Plus className="h-4 w-4" /> Add all {missing.length} to this examination</Button>}
          </div>
          <ul className="max-h-56 divide-y divide-slate-100 overflow-y-auto rounded-control border border-slate-200 bg-white">
            {matches.map((m) => {
              const on = userIds.includes(m.id);
              return (
                <li key={m.id} className="flex items-center gap-3 px-3 py-2">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm text-slate-900">{m.full_name}</span>
                    <span className="block truncate text-xs text-slate-500">{[m.department, m.matched.join(", ")].filter(Boolean).join(" · ")}</span>
                  </span>
                  {on ? <Badge tone="green">Added</Badge>
                    : <Button type="button" size="sm" variant="secondary" onClick={() => onUserIds([...userIds, m.id])}>Add</Button>}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {open && (
        <TopicDialog title="Topics this examination covers" description="Pick the topics the questions are about." initial={topics}
          saving={false} onSave={(n) => { onTopics(n); setOpen(false); }} onClose={() => setOpen(false)} />
      )}
    </div>
  );
}
