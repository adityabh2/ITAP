/** Add people to a job by typing, pasting or choosing a CSV file, with a preview of who will be added. */
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Badge, Button, Dialog, Input, Textarea } from "@/components/ui";
import { get, post, qs } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { InlineError } from "@/components/shared/organization";
import { downloadCsv } from "@/components/dashboard/csv";
import { CSV_TEMPLATE, parseCandidates, RECRUITMENT_KEYS as INV, type CheckedRow, type Job } from "./model";

export function AddCandidatesDialog({ job, onClose }: { job: Job | null; onClose: () => void }) {
  const [text, setText] = useState("");
  const [fileErr, setFileErr] = useState<string | null>(null);
  const [find, setFind] = useState("");
  useEffect(() => { setText(""); setFileErr(null); setFind(""); }, [job]);
  const parsed = parseCandidates(text);
  // Compared with everyone already known, a moment after typing stops. Nothing is saved by this.
  const emails = parsed.rows.map((r) => `${r.full_name}\n${r.email}`).join("\n");
  const [settled, setSettled] = useState("");
  useEffect(() => { const t = setTimeout(() => setSettled(emails), 400); return () => clearTimeout(t); }, [emails]);
  const check = useQuery({ queryKey: ["recruitment", "check", job?.id, settled], enabled: !!job && !!settled && settled === emails, placeholderData: keepPreviousData,
    queryFn: () => post<{ rows: CheckedRow[]; ready: number }>(`/recruitment/jobs/${job?.id}/candidates/check`, { candidates: parsed.rows.map((r) => ({ full_name: r.full_name, email: r.email })) }) });
  const known = new Map((settled === emails && !check.isPlaceholderData ? check.data?.rows ?? [] : []).map((r) => [r.email.toLowerCase(), r]));
  const stop = (email: string) => ["on_job", "employee", "invalid"].includes(known.get(email.toLowerCase())?.status ?? "");
  const ready = parsed.rows.filter((r) => !stop(r.email));
  const people = useQuery({ queryKey: ["recruitment", "find", job?.id, find.trim()], enabled: !!job && find.trim().length > 1,
    queryFn: () => get<{ id: number; full_name: string; email: string; phone: string | null }[]>(`/recruitment/candidates${qs({ q: find.trim(), not_on_job: job?.id })}`) });
  const save = useAction((rows: any[]) => post<{ added: number; already: number }>(`/recruitment/jobs/${job?.id}/candidates`, { candidates: rows }), {
    success: (r: any) => `${r.added} added${r.already ? `, ${r.already} already on this job` : ""}`, invalidate: INV, onSuccess: onClose });
  return (
    <Dialog open={!!job} onOpenChange={(o) => !o && onClose()} title={`Add candidates · ${job?.title ?? ""}`} wide
      description="One person per line: Name, e-mail (and a phone number if you have one). Paste rows from a spreadsheet or a CSV file. People already on this job are not added twice."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
        <Button disabled={!ready.length || ready.length > 500 || check.isFetching} loading={save.isPending} onClick={() => save.mutate(ready)}>Add {ready.length || ""} {ready.length === 1 ? "candidate" : "candidates"}</Button></>}>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50">
          Choose a CSV file
          <input type="file" accept=".csv,.txt,text/csv,text/plain" className="sr-only"
            onChange={async (e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return;
              if (file.size > 1_000_000) return setFileErr("That file is larger than 1 MB. Split it and import it in parts.");
              setFileErr(null); setText(await file.text()); }} />
        </label>
        <Button size="sm" variant="ghost" onClick={() => downloadCsv("candidates-template", CSV_TEMPLATE)}>Download a template</Button>
        <span>or type / paste below. Columns: name, e-mail, phone (optional).</span>
      </div>
      <details className="mb-2 rounded-xl border border-slate-200 px-3 py-2 text-sm">
        <summary className="cursor-pointer font-medium text-slate-700">Find someone who applied before</summary>
        <Input className="mt-2" value={find} onChange={(e) => setFind(e.target.value)} placeholder="Search a name or e-mail" aria-label="Search earlier candidates" />
        <ul className="mt-1 max-h-40 overflow-y-auto">{people.data?.map((p) => (
          <li key={p.id} className="flex items-center gap-2 py-1"><span className="min-w-0 flex-1 truncate">{p.full_name} <span className="text-xs text-slate-500">{p.email}</span></span>
            <Button size="sm" variant="ghost" disabled={parsed.rows.some((r) => r.email.toLowerCase() === p.email)} aria-label={`Add ${p.full_name}`}
              onClick={() => setText((t) => `${t.trimEnd()}${t.trim() ? "\n" : ""}"${p.full_name.replace(/"/g, '""')}", ${p.email}${p.phone ? `, ${p.phone}` : ""}`)}>Add</Button></li>))}
          {people.data && !people.data.length && <li className="py-1 text-xs text-slate-500">Nobody found who is not already on this job</li>}</ul>
      </details>
      {fileErr && <InlineError error={fileErr} />}
      <Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Asha Rao, asha@example.org\nBen Ortiz, ben@example.org, 555-0101"} aria-label="Candidates" autoFocus />
      {parsed.rows.length > 0 && (
        <div className="mt-2 max-h-40 overflow-y-auto rounded-xl border border-slate-200">
          <table className="w-full text-xs"><thead><tr className="bg-slate-50 text-left text-slate-500"><th className="px-3 py-1.5 font-medium">Name</th><th className="px-3 py-1.5 font-medium">E-mail</th><th className="px-3 py-1.5 font-medium">Phone</th><th className="px-3 py-1.5 font-medium">Check</th></tr></thead>
            <tbody className="divide-y divide-slate-100">{parsed.rows.slice(0, 50).map((r) => <tr key={r.email}><td className="px-3 py-1">{r.full_name}</td><td className="px-3 py-1">{r.email}</td><td className="px-3 py-1">{r.phone ?? "—"}</td><td className="px-3 py-1">{status(known.get(r.email.toLowerCase()))}</td></tr>)}</tbody></table>
          {parsed.rows.length > 50 && <p className="px-3 py-1 text-xs text-slate-500">and {parsed.rows.length - 50} more</p>}
        </div>
      )}
      <p className="mt-2 text-xs text-slate-500">{ready.length} {ready.length === 1 ? "person" : "people"} ready to add.{ready.length < parsed.rows.length && ` ${parsed.rows.length - ready.length} will be left out.`}
        {ready.length > 500 && <span className="text-red-600"> At most 500 at a time: import the rest in a second go.</span>}</p>
      {parsed.bad.length > 0 && (
        <div className="mt-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900" role="status">
          <p className="font-medium">{parsed.bad.length} {parsed.bad.length === 1 ? "line" : "lines"} will not be added:</p>
          <ul className="mt-1 max-h-32 space-y-0.5 overflow-y-auto">{parsed.bad.map((b) => <li key={b.line}>Line {b.line}: {b.reason} <span className="text-amber-700">({b.text})</span></li>)}</ul>
        </div>
      )}
      <InlineError error={save.error ?? check.error} />
    </Dialog>
  );
}

function status(r?: CheckedRow) {
  if (!r) return <span className="text-slate-400">…</span>;
  if (r.status === "new") return <Badge tone="green">New</Badge>;
  return <span className="inline-flex flex-wrap items-center gap-1"><Badge tone={r.status === "known" ? "blue" : "amber"}>{r.status === "known" ? "Known" : "Left out"}</Badge> <span className="text-slate-500">{r.note}</span></span>;
}
