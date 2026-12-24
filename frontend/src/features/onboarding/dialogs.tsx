/** Ways to add people: one by one, many resumes, or an employee list. None of them creates an account; approval does. */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Download, Upload } from "lucide-react";
import { Badge, Button, Dialog, DialogClose, Field, Input, MoreOptions, SearchSelect, Select, Table, TBody, Td, Textarea, Th, THead, type Tone } from "@/components/ui";
import { api, download, post } from "@/services/api-client";
import { useAction, useDepartments, useDesignations, useEmployeeOptions } from "@/hooks/useApi";
import { fileProblem, RESUME_TYPES, type OnboardingRecord } from "./model";
import { ResumeUpload } from "./ResumeUpload";

export const ONBOARDING = [["onboarding"]];

export type Draft = {
  full_name: string; email: string; employee_code: string; phone: string; department_id: string; designation_id: string; manager_id: number | null; joining_date: string;
};
export const EMPTY: Draft = { full_name: "", email: "", employee_code: "", phone: "", department_id: "", designation_id: "", manager_id: null, joining_date: "" };
export const draftOf = (r: OnboardingRecord): Draft => ({
  full_name: r.full_name ?? "", email: r.email ?? "", employee_code: r.employee_code ?? "", phone: r.phone ?? "", department_id: r.department_id ? String(r.department_id) : "",
  designation_id: r.designation_id ? String(r.designation_id) : "", manager_id: r.manager_id, joining_date: r.joining_date ?? "",
});
export const bodyOf = (d: Draft) => ({
  full_name: d.full_name || null, email: d.email || null, employee_code: d.employee_code || null, phone: d.phone || null, manager_id: d.manager_id,
  department_id: d.department_id ? Number(d.department_id) : null, designation_id: d.designation_id ? Number(d.designation_id) : null, joining_date: d.joining_date || null,
});

export function PersonFields({ value, onChange }: { value: Draft; onChange: (d: Draft) => void }) {
  const set = (patch: Partial<Draft>) => onChange({ ...value, ...patch });
  const depts = useDepartments();
  const desigs = useDesignations(value.department_id ? Number(value.department_id) : null);
  const people = useEmployeeOptions();
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Full name"><Input value={value.full_name} onChange={(e) => set({ full_name: e.target.value })} autoComplete="off" /></Field>
        <Field label="Work e-mail"><Input type="email" value={value.email} onChange={(e) => set({ email: e.target.value })} autoComplete="off" /></Field>
        <Field label="Department">
          <Select value={value.department_id} onChange={(e) => set({ department_id: e.target.value, designation_id: "" })}>
            <option value="">Choose…</option>{depts.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Designation">
          <Select value={value.designation_id} onChange={(e) => set({ designation_id: e.target.value })}>
            <option value="">Choose…</option>{desigs.data?.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </Select>
        </Field>
        <Field label="Employee code" hint="Leave empty if it is not known yet"><Input value={value.employee_code} onChange={(e) => set({ employee_code: e.target.value })} /></Field>
      </div>
      <MoreOptions label="More details" open={!!(value.phone || value.joining_date || value.manager_id)}>
        <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Manager"><SearchSelect aria-label="Manager" options={(people.data ?? []).map((p) => ({ value: p.id, label: p.full_name, hint: p.email }))} value={value.manager_id} onChange={(v) => set({ manager_id: v })} /></Field>
          <Field label="Joining date"><Input type="date" value={value.joining_date} onChange={(e) => set({ joining_date: e.target.value })} /></Field>
          <Field label="Phone"><Input type="tel" value={value.phone} onChange={(e) => set({ phone: e.target.value })} /></Field>
        </div>
      </MoreOptions>
    </div>
  );
}

export function AddPersonDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const nav = useNavigate();
  const [draft, setDraft] = useState(EMPTY);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = () => { setDraft(EMPTY); setFile(null); setError(null); onClose(); };
  const save = useAction(async () => {
    const r = await post<OnboardingRecord>("/onboarding/records", bodyOf(draft));
    if (file) {
      const form = new FormData();
      form.append("files", file);
      form.append("record_id", String(r.id));
      const out = await api<{ files: { result: string; message: string | null }[] }>("/onboarding/resumes", { form });
      if (out.files[0].result !== "uploaded") throw new Error(`${draft.full_name || "The person"} was added, but the resume was not: ${out.files[0].message}`);
    }
    return r;
  }, { success: "Added. No account exists until someone approves it.", invalidate: ONBOARDING, onSuccess: (r) => { close(); nav(`/admin/onboarding/${r.id}`); } });
  const dirty = !!file || JSON.stringify(draft) !== JSON.stringify(EMPTY);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()} wide dirty={dirty} title="Add employee" description="Attach the resume and TALVO finds the skills; there is no need to type them."
      footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
        <Button loading={save.isPending} onClick={() => {
          if (!draft.full_name.trim() && !draft.email.trim() && !file) return setError("Enter a name or an e-mail, or attach the resume");
          save.mutate(undefined);
        }}>Add employee</Button></>}>
      <div className="space-y-4">
        <PersonFields value={draft} onChange={(d) => { setDraft(d); setError(null); }} />
        <Field label="Resume" hint="PDF, DOCX or TXT, up to 10 MB">
          <Input type="file" accept={RESUME_TYPES} className="h-auto py-1.5" onChange={(e) => {
            const f = e.target.files?.[0] ?? null;
            const why = f && fileProblem(f);
            setError(why);
            setFile(why ? null : f);
          }} />
        </Field>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      </div>
    </Dialog>
  );
}

export function UploadDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} title="Upload resumes" description="Each resume becomes one record to review. A resume of someone already on your list joins that record."
      footer={<DialogClose asChild><Button>Done</Button></DialogClose>}>
      <ResumeUpload url="/onboarding/resumes" onDone={onDone} />
    </Dialog>
  );
}

type ImportOut = { rows: { row: number; name: string | null; result: string; message: string | null }[]; added: number; matched: number; incomplete: number; duplicate: number; failed: number };
const RESULT: Record<string, [string, Tone]> = { added: ["Added", "green"], matched: ["Matched to a resume", "green"], incomplete: ["Incomplete", "amber"], duplicate: ["Already here", "slate"], failed: ["Not added", "red"] };

export function ImportDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [out, setOut] = useState<ImportOut | null>(null);
  const send = useAction(() => {
    const form = new FormData();
    form.append("file", file as File);
    return api<ImportOut>("/onboarding/import", { form });
  }, { onSuccess: (r) => { setOut(r); onDone(); } });
  const close = () => { setFile(null); setOut(null); onClose(); };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()} wide title="Import an employee list"
      description="CSV or XLSX with one person per row. Rows are matched to the resumes you uploaded; nobody is added twice."
      footer={out ? <Button onClick={close}>Done</Button> : <><Button variant="secondary" onClick={close}>Cancel</Button>
        <Button disabled={!file} loading={send.isPending} onClick={() => send.mutate(undefined)}><Upload className="h-4 w-4" /> Import</Button></>}>
      {!out ? (
        <div className="space-y-4">
          <Field label="Employee list"><Input type="file" accept=".csv,.xlsx" className="h-auto py-1.5" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          <p className="text-sm text-slate-600">Columns: name, e-mail, employee code, department, designation, phone, manager e-mail, joining date and resume file name. Only a name or an e-mail is needed; anything missing is marked for you to complete.</p>
          <Button size="sm" variant="secondary" onClick={() => download("/onboarding/import/template", "onboarding-list.csv")}><Download className="h-3.5 w-3.5" /> Template</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <p role="status" className="text-sm text-slate-700">{out.added} added, {out.matched} matched to a resume, {out.incomplete} incomplete, {out.duplicate} already here, {out.failed} not added.</p>
          <Table sticky className="max-h-80 rounded-control border border-slate-200">
            <THead><Th>Row</Th><Th>Person</Th><Th>Result</Th></THead>
            <TBody>{out.rows.map((r) => (
              <tr key={r.row}><Td className="tabular-nums">{r.row}</Td><Td>{r.name ?? "—"}</Td>
                <Td><Badge tone={RESULT[r.result]?.[1] ?? "slate"}>{RESULT[r.result]?.[0] ?? r.result}</Badge>{r.message && <div className="mt-1 text-xs text-slate-500">{r.message}</div>}</Td></tr>
            ))}</TBody>
          </Table>
        </div>
      )}
    </Dialog>
  );
}

export function BulkEditDialog({ ids, onClose, onDone }: { ids: number[]; onClose: () => void; onDone: () => void }) {
  const [d, setD] = useState({ department_id: "", designation_id: "", manager_id: null as number | null, joining_date: "" });
  const depts = useDepartments();
  const desigs = useDesignations(d.department_id ? Number(d.department_id) : null);
  const people = useEmployeeOptions();
  const body = {
    ...(d.department_id && { department_id: Number(d.department_id) }), ...(d.designation_id && { designation_id: Number(d.designation_id) }),
    ...(d.manager_id && { manager_id: d.manager_id }), ...(d.joining_date && { joining_date: d.joining_date }),
  };
  const save = useAction(() => post<{ changed: number; skipped: unknown[] }>("/onboarding/bulk-edit", { ids, ...body }), {
    success: (r) => `${r.changed} changed${r.skipped.length ? `, ${r.skipped.length} skipped: already sent for approval` : ""}`, invalidate: ONBOARDING, onSuccess: onDone,
  });
  return (
    <Dialog open={ids.length > 0} onOpenChange={(o) => !o && onClose()} title={`Set details for ${ids.length} ${ids.length === 1 ? "person" : "people"}`} description="Only what you fill in here changes."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!Object.keys(body).length} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button></>}>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Field label="Department"><Select value={d.department_id} onChange={(e) => setD({ ...d, department_id: e.target.value, designation_id: "" })}><option value="">Leave as it is</option>{depts.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
        <Field label="Designation"><Select value={d.designation_id} onChange={(e) => setD({ ...d, designation_id: e.target.value })}><option value="">Leave as it is</option>{desigs.data?.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
        <Field label="Manager"><SearchSelect aria-label="Manager" emptyLabel="Leave as it is" placeholder="Leave as it is" options={(people.data ?? []).map((p) => ({ value: p.id, label: p.full_name, hint: p.email }))} value={d.manager_id} onChange={(v) => setD({ ...d, manager_id: v })} /></Field>
        <Field label="Joining date"><Input type="date" value={d.joining_date} onChange={(e) => setD({ ...d, joining_date: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}

/** Send back or reject, always with a reason the person who prepared the record can read. */
export function ReasonDialog({ kind, record, onClose }: { kind: "send-back" | "reject" | null; record: OnboardingRecord; onClose: () => void }) {
  const [reason, setReason] = useState("");
  const close = () => { setReason(""); onClose(); };
  const save = useAction(() => post(`/onboarding/records/${record.id}/${kind}`, { reason: reason.trim() }), {
    success: kind === "reject" ? "Rejected. No account was created." : "Sent back", invalidate: ONBOARDING, onSuccess: close,
  });
  const name = record.full_name ?? "this person";
  return (
    <Dialog open={!!kind} onOpenChange={(o) => !o && close()} title={kind === "reject" ? `Reject ${name}` : `Send ${name} back`}
      description={kind === "reject" ? "No account is created. The record and its resume stay on the list of rejected people." : "The record returns to the review list with your reason."}
      footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
        <Button variant={kind === "reject" ? "danger" : "primary"} disabled={reason.trim().length < 3} loading={save.isPending} onClick={() => save.mutate(undefined)}>{kind === "reject" ? "Reject" : "Send back"}</Button></>}>
      <Field label="Reason"><Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} autoFocus /></Field>
    </Dialog>
  );
}
