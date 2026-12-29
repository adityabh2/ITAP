/** What can be done with a job besides editing it: close, open again, archive, restore, delete. The server has the last word. */
import { useState } from "react";
import { Archive, ArchiveRestore, Trash2 } from "lucide-react";
import { Button, ConfirmButton, Dialog, Input } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { del, post, qs } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { RECRUITMENT_KEYS as INV, type Job } from "./model";

const DONE: Record<string, string> = { open: "The job is open again", closed: "Job closed", archived: "Job archived" };

/** onMove runs before the list is read again, so a card can leave first ("" = deleted). */
export function JobActions({ job, size = "sm", onDeleted, onMove, onSettled }: { job: Job; size?: "sm" | "md"; onDeleted?: () => void; onMove?: (to: Job["status"] | "") => Promise<void>; onSettled?: () => void }) {
  const { me } = useAuth();
  const [deleting, setDeleting] = useState(false);
  const [typed, setTyped] = useState("");
  const move = useAction((status: string) => post<Job>(`/recruitment/jobs/${job.id}/status`, { status }).then(async (j) => { await onMove?.(j.status); return j; }), {
    success: (j: Job) => (job.status === "archived" ? "Job restored. It is closed until you open it again." : DONE[j.status]), invalidate: INV });
  const remove = useAction(() => del(`/recruitment/jobs/${job.id}${qs({ confirm_name: typed.trim() })}`).then(async () => { setDeleting(false); await onMove?.(""); }), {
    success: "Job deleted", invalidate: INV, onSuccess: () => { shut(); onDeleted?.(); } });
  const shut = () => { setDeleting(false); setTyped(""); remove.reset(); };
  const to = (s: string) => move.mutateAsync(s).then(() => undefined, () => undefined).finally(() => setTimeout(() => onSettled?.(), 1500));
  const mayDelete = job.status !== "open" && (job.applications === 0 || !!me?.roles.includes("super_admin"));
  const same = typed.trim().toLowerCase() === job.title.trim().toLowerCase();
  return (
    <>
      {job.status === "open" && <ConfirmButton size={size} variant="ghost" title={`Close ${job.title}?`} confirmLabel="Close job" onConfirm={() => to("closed")}
        message="No more candidates can be added. Everything recorded stays, an examination that is running goes on, and you can open the job again.">Close job</ConfirmButton>}
      {(job.status === "closed" || job.status === "draft") && <Button size={size} variant="ghost" loading={move.isPending && move.variables === "open"} onClick={() => to("open")}>{job.status === "draft" ? "Open job" : "Open again"}</Button>}
      {job.status === "closed" && <Button size={size} variant="ghost" loading={move.isPending && move.variables === "archived"} onClick={() => to("archived")}><Archive className="h-3.5 w-3.5" /> Archive</Button>}
      {job.status === "archived" && <Button size={size} variant="secondary" loading={move.isPending} onClick={() => to("closed")}><ArchiveRestore className="h-3.5 w-3.5" /> Restore</Button>}
      {mayDelete && <Button size={size} variant="ghost" onClick={() => setDeleting(true)} aria-label={`Delete ${job.title}`}><Trash2 className="h-3.5 w-3.5" /> Delete</Button>}
      <InlineError error={move.error} />
      <Dialog open={deleting} onOpenChange={(o) => !o && shut()} title="Delete job" description={<span>This deletes <b className="text-slate-900">{job.title}</b>. It cannot be undone.</span>}
        footer={<><Button variant="secondary" onClick={shut}>Cancel</Button>
          <Button variant="danger" disabled={!same} loading={remove.isPending} onClick={() => remove.mutate(undefined)}><Trash2 className="h-4 w-4" /> Delete job</Button></>}>
        <div className="space-y-4 text-sm text-slate-600">
          {job.applications > 0
            ? <p><b className="text-slate-900">{job.applications} {job.applications === 1 ? "application goes" : "applications go"} with it</b>, including their resumes for this job, remarks and interviews. The people stay in TALVO, so you can add them to another job.</p>
            : <p>Nobody has applied for this job.</p>}
          <p>A job with an examination or a hire cannot be deleted, because those records are kept. Archive it instead.</p>
          <label className="block"><span className="label">Type the job title to confirm</span>
            <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={job.title} autoFocus /></label>
          <InlineError error={remove.error} />
        </div>
      </Dialog>
    </>
  );
}
