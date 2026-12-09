/**
 * One-screen module creation: name (required), description, files (drag-and-drop, several at once) and skills.
 * Owner, objectives and questions-on-approval sit under "More options". Topics are not asked for: they are suggested
 * later from the files' headings. Saving creates the module, uploads each file with its own progress bar and opens the
 * module's page, where reading the files continues.
 */
import { useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, X } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Button, Checkbox, Dialog, Field, Input, Select, Textarea } from "@/components/ui";
import { post, put } from "@/services/api-client";
import { useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { fmtBytes } from "@/features/modules/api";
import { FileDrop, UploadList, useUploads } from "@/features/modules/FileDrop";
import { fileProblem, modulePageHref } from "@/features/modules/helpers";
import { TopicInput, type WorkModule } from "@/features/modules/components";

export function CreateModuleDialog({ onClose, forOthers, invalidate }: { onClose: () => void; forOthers?: boolean; invalidate: unknown[][] }) {
  const skills = useSkills();
  const people = useEmployeeOptions();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const uploads = useUploads();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [skillIds, setSkillIds] = useState<number[]>([]);
  const [skillFilter, setSkillFilter] = useState("");
  const [more, setMore] = useState(false);
  const [owner, setOwner] = useState("");
  const [objectives, setObjectives] = useState<string[]>([]);
  const [auto, setAuto] = useState(forOthers ? "10" : "0");
  const [busy, setBusy] = useState(false);

  const addFiles = (list: File[]) => setFiles((cur) => [...cur, ...list.filter((f) => !cur.some((c) => c.name === f.name && c.size === f.size))]);
  const problems = files.map(fileProblem).filter(Boolean) as string[];
  const valid = name.trim().length > 0 && !problems.length;

  const save = async () => {
    setBusy(true);
    try {
      const m = await post<WorkModule>("/modules", {
        name: name.trim(), description: description.trim() || null, skill_ids: skillIds,
        ...(forOthers && owner ? { user_id: Number(owner) } : {}),
        ...(forOthers ? { auto_generate: Math.max(0, Math.min(50, Number(auto) || 0)) } : {}),
      });
      if (objectives.length) await put(`/modules/${m.id}`, { objectives_list: objectives });
      if (files.length) await uploads.run(m.id, files);
      invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k as any }));
      toast.success("Module created — reading its files now");
      onClose();
      if (forOthers) navigate(modulePageHref(m.id));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const shownSkills = (skills.data ?? []).filter((s: any) => s.name.toLowerCase().includes(skillFilter.toLowerCase()));
  return (
    <Dialog open wide onOpenChange={(o) => !o && !busy && onClose()} title="Create a module"
      description="Give it a name and drop in its documents. Topics are suggested from the documents' headings once they are read."
      footer={<>
        <Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button>
        <Button disabled={!valid} loading={busy} onClick={save}>{files.length ? `Create and upload ${files.length} file${files.length === 1 ? "" : "s"}` : "Create module"}</Button>
      </>}>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="space-y-4">
          <Field label="Module name *"><Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Refund handling" maxLength={200} /></Field>
          <Field label="Description (optional)"><Textarea value={description} onChange={(e) => setDescription(e.target.value)} placeholder="One or two sentences about what it covers." maxLength={5000} /></Field>
          <Field label="Skills (optional)" hint={skillIds.length ? `${skillIds.length} chosen` : "What someone learns from it."}>
            <div>
              <Input value={skillFilter} onChange={(e) => setSkillFilter(e.target.value)} placeholder="Find a skill" aria-label="Find a skill" className="mb-1.5" />
              <div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-slate-200 p-2">
                {shownSkills.map((s: any) => (
                  <div key={s.id}><Checkbox label={s.name} checked={skillIds.includes(s.id)}
                    onChange={(v) => setSkillIds(v ? [...skillIds, s.id] : skillIds.filter((x) => x !== s.id))} /></div>
                ))}
                {!shownSkills.length && <p className="text-xs text-slate-500">{skills.isLoading ? "Loading…" : "No skills match."}</p>}
              </div>
            </div>
          </Field>
          <button type="button" className="flex items-center gap-1 text-sm font-medium text-slate-600 hover:text-slate-900" onClick={() => setMore((v) => !v)} aria-expanded={more}>
            {more ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />} More options
          </button>
          {more && (
            <div className="space-y-4 rounded-lg border border-slate-200 p-3">
              {forOthers && (
                <Field label="Owner" hint="Leave as you to own it yourself.">
                  <Select value={owner} onChange={(e) => setOwner(e.target.value)}>
                    <option value="">Me</option>
                    {people.data?.map((p: any) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
                  </Select>
                </Field>
              )}
              <Field label="Learning objectives" hint="Press Enter after each one.">
                <TopicInput value={objectives} onChange={setObjectives} maxLength={200} placeholder="e.g. Explain the 30-day refund rule" ariaLabel="Add a learning objective" />
              </Field>
              {forOthers && (
                <Field label="Draft questions on approval" hint="0 = none. They wait for review.">
                  <Input type="number" min={0} max={50} value={auto} onChange={(e) => setAuto(e.target.value)} />
                </Field>
              )}
            </div>
          )}
        </div>
        <div>
          <span className="label">Files (optional)</span>
          <FileDrop onFiles={addFiles} disabled={busy} />
          {files.length > 0 && !uploads.rows.length && (
            <ul className="mt-3 space-y-1.5" aria-label="Files to upload">
              {files.map((f) => {
                const p = fileProblem(f);
                return (
                  <li key={`${f.name}-${f.size}`} className="flex items-start justify-between gap-2 rounded-md bg-white px-2.5 py-1.5 text-sm ring-1 ring-slate-200">
                    <div className="min-w-0">
                      <div className="truncate text-slate-800">{f.name}</div>
                      <div className={p ? "text-xs text-red-600" : "text-xs text-slate-500"}>{p ?? fmtBytes(f.size)}</div>
                    </div>
                    <button type="button" aria-label={`Remove ${f.name}`} className="mt-0.5 text-slate-400 hover:text-red-600" onClick={() => setFiles(files.filter((x) => x !== f))}><X className="h-4 w-4" /></button>
                  </li>
                );
              })}
            </ul>
          )}
          <UploadList rows={uploads.rows} />
          {problems.length > 0 && <p className="mt-2 text-xs text-red-600">Remove the files marked in red to continue.</p>}
        </div>
      </div>
    </Dialog>
  );
}
