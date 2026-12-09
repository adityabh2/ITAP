/**
 * Delete an exam. The server decides what deletion means (GET /assessments/{id}/delete-preview):
 * - nobody has taken it → removed for good with its sessions and schedules;
 * - people have results → retired: hidden everywhere, open/future sessions cancelled, past results kept;
 * - someone is taking it now → blocked until they finish.
 * The user must type the exam name to confirm (also checked by the server).
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button, Dialog, ErrorBox, Input, Loading } from "@/components/ui";
import { del, get, qs } from "@/services/api-client";

type Preview = { assessment_id: number; name: string; mode: "remove" | "retire"; attempts: number; in_progress: number; sessions: number; open_sessions: number };

export function DeleteExamDialog({ id, name, open, onOpenChange, onDeleted }: {
  id: number; name: string; open: boolean; onOpenChange: (o: boolean) => void; onDeleted?: () => void;
}) {
  const qc = useQueryClient();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const pv = useQuery({ queryKey: ["assessment-delete-preview", id], queryFn: () => get<Preview>(`/assessments/${id}/delete-preview`), enabled: open, staleTime: 0 });
  const p = pv.data;
  const match = typed.trim().toLowerCase() === name.trim().toLowerCase();

  async function remove() {
    setBusy(true);
    try {
      await del(`/assessments/${id}${qs({ confirm_name: typed.trim() })}`);
      toast.success(p?.mode === "retire" ? "Exam deleted; past results are kept" : "Exam deleted");
      qc.invalidateQueries({ queryKey: ["assessments"] });
      qc.invalidateQueries({ queryKey: ["instances"] });
      qc.invalidateQueries({ queryKey: ["dashboard-kpis"] });
      onOpenChange(false);
      setTyped("");
      onDeleted?.();
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => { onOpenChange(o); if (!o) setTyped(""); }} title="Delete exam"
      description={<span>This deletes <b className="text-slate-900">{name}</b>. It cannot be undone.</span>}
      footer={<>
        <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant="danger" loading={busy} disabled={!p || !!p.in_progress || !match} onClick={remove}><Trash2 className="h-4 w-4" /> Delete exam</Button>
      </>}>
      {pv.isLoading ? <Loading label="Checking this exam…" /> : pv.error ? <ErrorBox error={pv.error} onRetry={() => pv.refetch()} /> : p && (
        <div className="space-y-4 text-sm">
          {p.in_progress > 0 ? (
            <div className="flex gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-800">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <p><b>{p.in_progress} {p.in_progress === 1 ? "person is" : "people are"} taking this exam right now.</b> Wait for them to finish, or force-submit their attempts from Security › Live monitor, then delete.</p>
            </div>
          ) : p.mode === "remove" ? (
            <p className="text-slate-600">Nobody has taken this exam yet. It will be removed completely together with its {p.sessions} session{p.sessions === 1 ? "" : "s"}, schedules and versions.</p>
          ) : (
            <div className="space-y-2 text-slate-600">
              <p><b className="text-slate-900">{p.attempts} attempt{p.attempts === 1 ? "" : "s"}</b> already exist, so their results and any proctoring evidence are kept for history and audit.</p>
              <ul className="list-disc space-y-1 pl-5">
                <li>The exam disappears from every list and nobody can start it again.</li>
                <li>All schedules stop{p.open_sessions ? `, and ${p.open_sessions} open or upcoming session${p.open_sessions === 1 ? " is" : "s are"} cancelled` : ""}.</li>
                <li>Past results stay visible to the people who took it.</li>
              </ul>
            </div>
          )}
          {!p.in_progress && (
            <label className="block">
              <span className="label">Type the exam name to confirm</span>
              <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={name} autoFocus aria-invalid={typed.length > 0 && !match} />
            </label>
          )}
        </div>
      )}
    </Dialog>
  );
}
