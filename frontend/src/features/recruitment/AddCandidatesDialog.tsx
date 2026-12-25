/** The one place candidates are added: drop their resumes and see who fits, or type names and e-mail addresses. */
import { useEffect, useState, type ClipboardEvent } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FileUp, Keyboard, UserPlus, X } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Dialog, DialogClose, Field, Input, Select, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { downloadCsv } from "@/components/dashboard/csv";
import { ConfirmReady } from "./JobResumes";
import { ResumeDrop, useDropped } from "./ResumeDrop";
import { CSV_TEMPLATE, isReading, parseCandidates, RECRUITMENT_KEYS as INV, resumeStep, type CheckedRow, type Job, type RowProblem } from "./model";

type Person = { full_name: string; email: string; phone: string };
const EMPTY: Person = { full_name: "", email: "", phone: "" };
const VALID = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const SHOWN = 50, MOST = 500;
const people = (n: number) => `${n || ""} ${n === 1 ? "candidate" : "candidates"}`.trim();

export function AddCandidatesDialog({ open, jobId, onClose }: { open: boolean; jobId?: number; onClose: () => void }) {
  return open ? <Adding jobId={jobId} onClose={onClose} /> : null;
}

function Adding({ jobId, onClose }: { jobId?: number; onClose: () => void }) {
  const jobs = useQuery({ queryKey: ["recruitment", "jobs", ""], queryFn: () => get<Job[]>("/recruitment/jobs") });
  const choices = (jobs.data ?? []).filter((j) => j.status !== "closed");
  const [chosen, setChosen] = useState<number | null>(null);
  const id = chosen ?? jobId ?? (choices.length === 1 ? choices[0].id : null);
  const job = choices.find((j) => j.id === id);
  const [tab, setTab] = useState("resumes");
  const [ids, setIds] = useState<number[]>([]);
  const [skipped, setSkipped] = useState<number[]>([]);
  const dropped = useDropped(id, ids);
  const typed = useTyped(id, onClose);
  const choose = (v: string) => { setChosen(Number(v) || null); setIds([]); setSkipped([]); };

  const ready = dropped.rows.filter((r) => resumeStep(r).can === "confirm" && !r.candidate_id && !skipped.includes(r.id)).map((r) => r.id);
  const open = dropped.rows.filter((r) => !r.candidate_id && !ready.includes(r.id));  // still being read, or something is missing
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} icon={<UserPlus />} title={job && jobId ? `Add candidates to ${job.title}` : "Add candidates"} dirty={typed.filled.length > 0}
      description="Drop their resumes to see who fits, or type their details. Nobody is contacted."
      footer={<><DialogClose asChild><Button variant="secondary">{dropped.rows.some((r) => r.candidate_id) ? "Done" : "Cancel"}</Button></DialogClose>
        {tab === "resumes" ? (ready.length ? <ConfirmReady size="md" verb="Add" ids={ready} onDone={() => { if (!open.length) onClose(); }} /> : <Button disabled>{dropped.rows.some(isReading) ? "Reading" : "Add candidates"}</Button>)
          : <Button disabled={!id || !typed.ready.length || typed.ready.length > MOST || typed.checking} loading={typed.save.isPending} onClick={() => typed.save.mutate(typed.ready)}>Add {people(typed.ready.length)}</Button>}</>}>
      {!jobId && <Field label="Job" className="mb-4"><Select value={id ?? ""} onChange={(e) => choose(e.target.value)}><option value="">Choose the job they applied for</option>{choices.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}</Select></Field>}
      <InlineError error={jobs.error} />
      {!id ? <p className="text-sm text-slate-500">{jobs.isLoading ? "Loading jobs" : choices.length ? "Choose a job first." : <>There is no open job yet. <Link className="font-medium text-accent-700 hover:underline" to="/admin/recruitment/jobs?new=1">Create a job</Link></>}</p> : (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList variant="segmented"><TabsTrigger value="resumes"><FileUp aria-hidden className="hidden sm:block" /> Upload resumes</TabsTrigger><TabsTrigger value="typed"><Keyboard aria-hidden className="hidden sm:block" /> Type details</TabsTrigger></TabsList>
          <TabsContent value="resumes">
            {job && (job.skills.length ? (
              <p className="mb-3 flex flex-wrap items-center gap-1.5 text-xs text-slate-500"><span className="mr-0.5">Matched with</span>{job.skills.map((s) => <Badge key={s.skill_id} tone={s.importance === "required" ? "blue" : "slate"}>{s.skill}</Badge>)}</p>
            ) : <p className="mb-3 rounded-control border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">This job lists no skills yet, so no match can be worked out. <Link className="font-medium underline" to={`/admin/recruitment/jobs/${job.id}`}>Choose its skills</Link></p>)}
            <ResumeDrop key={id} jobId={id} rows={dropped.rows} error={dropped.error} skipped={skipped} onAdded={(more) => setIds((old) => [...new Set([...old, ...more])])}
              onSkip={(x) => setSkipped((old) => (old.includes(x) ? old.filter((y) => y !== x) : [...old, x]))} />
          </TabsContent>
          <TabsContent value="typed"><TypeDetails jobId={id} {...typed} /></TabsContent>
        </Tabs>
      )}
    </Dialog>
  );
}

function useTyped(jobId: number | null, onDone: () => void) {
  const [rows, setRows] = useState<Person[]>([EMPTY]);
  const [bad, setBad] = useState<RowProblem[]>([]);
  const filled = rows.filter((r) => r.full_name.trim() || r.email.trim() || r.phone.trim());
  const seen = new Set<string>();
  const whole = filled.map((r) => ({ full_name: r.full_name.trim(), email: r.email.trim(), phone: r.phone.trim() || undefined }))
    .filter((r) => { const k = r.email.toLowerCase(); if (!r.full_name || !VALID.test(k) || seen.has(k)) return false; seen.add(k); return true; });
  // Compared with everyone already known, a moment after typing stops. Nothing is saved by this.
  const text = whole.map((r) => `${r.full_name}\n${r.email}`).join("\n");
  const [settled, setSettled] = useState("");
  useEffect(() => { const t = setTimeout(() => setSettled(text), 400); return () => clearTimeout(t); }, [text]);
  const check = useQuery({ queryKey: ["recruitment", "check", jobId, settled], enabled: !!jobId && !!settled && settled === text && whole.length <= MOST, placeholderData: keepPreviousData,
    queryFn: () => post<{ rows: CheckedRow[] }>(`/recruitment/jobs/${jobId}/candidates/check`, { candidates: whole.map(({ full_name, email }) => ({ full_name, email })) }) });
  const known = new Map((settled === text && !check.isPlaceholderData ? check.data?.rows ?? [] : []).map((r) => [r.email.toLowerCase(), r]));
  const ready = whole.filter((r) => !["on_job", "employee", "invalid"].includes(known.get(r.email.toLowerCase())?.status ?? ""));
  const save = useAction((candidates: unknown[]) => post<{ added: number; already: number }>(`/recruitment/jobs/${jobId}/candidates`, { candidates }), {
    success: (r) => `${r.added} added${r.already ? `, ${r.already} already on this job` : ""}`, invalidate: INV, onSuccess: onDone });
  /** Rows from a file, a paste or an earlier application go before the empty line that is always there. */
  const put = (more: Person[], problems: RowProblem[] = []) => { setRows([...filled, ...more, EMPTY]); setBad(problems); };
  const read = (t: string) => { const p = parseCandidates(t); put(p.rows.map((r) => ({ ...EMPTY, ...r })), p.bad); };
  const edit = (i: number, part: Partial<Person>) => setRows((old) => {
    const next = old.map((r, n) => (n === i ? { ...r, ...part } : r)), last = next[next.length - 1];
    return last.full_name || last.email || last.phone ? [...next, EMPTY] : next;
  });
  const drop = (i: number) => setRows((old) => { const next = old.filter((_, n) => n !== i); return next.length ? next : [EMPTY]; });
  return { rows, bad, filled, known, ready, checking: settled !== text || check.isFetching, checkError: check.error, save, put, read, edit, drop };
}

function TypeDetails({ jobId, rows, bad, filled, known, ready, checkError, save, put, read, edit, drop }: ReturnType<typeof useTyped> & { jobId: number }) {
  const [fileErr, setFileErr] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const found = useQuery({ queryKey: ["recruitment", "find", jobId, find.trim()], enabled: find.trim().length > 1,
    queryFn: () => get<{ id: number; full_name: string; email: string; phone: string | null }[]>(`/recruitment/candidates${qs({ q: find.trim(), not_on_job: jobId })}`) });
  const paste = (e: ClipboardEvent) => { const t = e.clipboardData.getData("text"); if (/[\n\t]|,.*@/.test(t.trim())) { e.preventDefault(); read(t); } };
  return (
    <div>
      <ul className="space-y-2" onPaste={paste}>
        {rows.slice(0, SHOWN).map((r, i) => {
          const last = i === rows.length - 1, n = i + 1;
          return (
            <li key={i} className="grid grid-cols-[minmax(0,1fr)_32px] items-center gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_minmax(0,.8fr)_32px]">
              <Input className="col-span-2 sm:col-span-1" value={r.full_name} onChange={(e) => edit(i, { full_name: e.target.value })} placeholder="Full name" aria-label={`Name ${n}`} autoFocus={i === 0} />
              <Input className="col-span-2 sm:col-span-1" type="email" value={r.email} onChange={(e) => edit(i, { email: e.target.value })} placeholder="E-mail" aria-label={`E-mail ${n}`} />
              <Input value={r.phone} onChange={(e) => edit(i, { phone: e.target.value })} placeholder="Phone (optional)" aria-label={`Phone ${n}`} />
              {last ? <span /> : <button type="button" aria-label={`Remove line ${n}`} onClick={() => drop(i)} className="grid h-8 w-8 place-items-center rounded-control text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X className="h-4 w-4" /></button>}
              <Note r={r} known={known.get(r.email.trim().toLowerCase())} />
            </li>);
        })}
      </ul>
      {rows.length > SHOWN && <p className="mt-2 text-xs text-slate-500">and {rows.length - SHOWN - 1} more</p>}
      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-slate-500">
        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-control border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-800 focus-within:ring-2 focus-within:ring-accent-500 hover:bg-slate-50">
          <FileUp aria-hidden className="h-3.5 w-3.5" /> Import a CSV file
          <input type="file" accept=".csv,.txt,text/csv,text/plain" className="sr-only"
            onChange={async (e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
              if (file.size > 1_000_000) return setFileErr("That file is larger than 1 MB. Split it and import it in parts.");
              setFileErr(null); read(await file.text()); }} />
        </label>
        <button type="button" className="font-medium text-accent-700 hover:underline" onClick={() => downloadCsv("candidates-template", CSV_TEMPLATE)}>Template</button>
        <span>You can also paste rows from a spreadsheet.</span>
        {filled.length > 0 && <span role="status" className="ml-auto font-medium text-slate-700">{ready.length} of {filled.length} ready to add</span>}
      </div>
      {ready.length > MOST && <p className="mt-2 text-xs text-red-600">At most {MOST} at a time: import the rest in a second go.</p>}
      <InlineError error={fileErr ?? save.error ?? checkError} />
      {bad.length > 0 && (
        <div className="mt-3 rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800" role="status">
          <p className="font-medium">{bad.length} {bad.length === 1 ? "line was" : "lines were"} left out:</p>
          <ul className="mt-1 max-h-28 space-y-0.5 overflow-y-auto">{bad.map((b) => <li key={b.line}>Line {b.line}: {b.reason} ({b.text})</li>)}</ul>
        </div>)}
      <div className="mt-4 border-t border-slate-100 pt-4">
        <Field label="Applied before?"><Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search an earlier candidate by name or e-mail" /></Field>
        <ul className="mt-1 max-h-36 overflow-y-auto">{found.data?.map((p) => (
          <li key={p.id} className="flex items-center gap-2 py-1 text-sm"><span className="min-w-0 flex-1 truncate text-slate-800">{p.full_name} <span className="text-xs text-slate-500">{p.email}</span></span>
            <Button size="sm" variant="ghost" disabled={filled.some((r) => r.email.toLowerCase() === p.email)} aria-label={`Add ${p.full_name}`} onClick={() => put([{ full_name: p.full_name, email: p.email, phone: p.phone ?? "" }])}>Add</Button></li>))}
          {found.data && !found.data.length && <li className="py-1 text-xs text-slate-500">Nobody found who is not already on this job</li>}</ul>
      </div>
    </div>
  );
}

/** What stops a line, or what is already known about the person. Nothing is said while a line is still being typed. */
function Note({ r, known }: { r: Person; known?: CheckedRow }) {
  const text = !r.full_name.trim() && VALID.test(r.email.trim()) ? "Type a name" : known && known.status !== "new" ? known.note ?? (known.status === "known" ? "Already known" : "Left out") : null;
  if (!text) return null;
  return <p className={`col-span-full -mt-1 text-xs ${known?.status === "known" ? "text-slate-500" : "text-amber-700"}`}>{text}</p>;
}
