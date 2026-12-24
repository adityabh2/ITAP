/** Bulk actions for the selected questions (design 2026-12-08). The bar always says what the selection covers —
 *  picked rows or every question matching the filters — and every action reports what was done and what was skipped. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, CheckCircle2, Download, FolderInput, Power, PowerOff, X, XCircle } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { Button, ConfirmButton, Dialog, Field, SearchSelect } from "@/components/ui";
import { ApiError, api, get, post } from "@/services/api-client";

export type BulkResult = { done: number; skipped: { id: number; reason: string }[]; total: number };
type Body = { ids: number[]; filter: Record<string, string> } | { filter: Record<string, string>; expected_total: number; exclude_ids?: number[] };

/** The server acts on at most this many questions per call. */
export const MAX_BULK = 5000;

const LABEL: Record<string, string> = {
  approve: "Approved", reject: "Rejected", archive: "Deleted (archived)", activate: "Activated", deactivate: "Deactivated", assign_module: "Moved",
};

export function BulkBar({ count, all, total, pageFull, body, onSelectAll, onClear, onDone }: {
  count: number; all: boolean; total: number; pageFull: boolean; body: () => Body;
  onSelectAll: () => void; onClear: () => void; onDone: (r: BulkResult) => void;
}) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [moveOpen, setMoveOpen] = useState(false);
  if (!count) return null;

  /** The list changed under an "all matching" selection: drop the selection and reload, instead of retrying blind. */
  function failed(e: unknown) {
    if (e instanceof ApiError && e.status === 409) {
      toast.error("The list changed since you selected. It has been refreshed — select again.");
      onClear();
      qc.invalidateQueries({ queryKey: ["questions"] });
    } else toast.error((e as Error).message);
  }

  async function run(action: string, extra: Record<string, unknown> = {}) {
    setBusy(action);
    try {
      const r = await post<BulkResult>("/questions/bulk-action", { action, ...body(), ...extra });
      const msg = `${LABEL[action]}: ${r.done} of ${r.total}${r.skipped.length ? ` · ${r.skipped.length} skipped` : ""}`;
      (r.done ? toast.success : toast.warning)(msg);
      onDone(r);
      qc.invalidateQueries({ queryKey: ["questions"] });
    } catch (e) {
      failed(e);
    } finally {
      setBusy(null);
    }
  }

  async function exportCsv() {
    setBusy("export");
    try {
      const res = await api<Response>("/questions/export", { method: "POST", body: body(), raw: true });
      const url = URL.createObjectURL(await res.blob());
      const a = document.createElement("a");
      a.href = url; a.download = "questions.csv"; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      failed(e);
    } finally {
      setBusy(null);
    }
  }

  const what = all ? `${count === total ? "all " : ""}${count.toLocaleString("en-IN")} matching questions` : `${count} question${count === 1 ? "" : "s"}`;
  const disabled = busy !== null;
  return (
    <div role="region" aria-label="Bulk actions" className="sticky top-14 z-10 flex flex-wrap items-center gap-2 border-b px-4 py-2.5 animate-fade"
      style={{ background: "var(--brand-soft)", borderColor: "var(--line)" }}>
      <span className="text-sm font-semibold text-slate-900" aria-live="polite">
        {all ? count === total ? `All ${total.toLocaleString("en-IN")} matching questions selected` : `${count.toLocaleString("en-IN")} of ${total.toLocaleString("en-IN")} matching questions selected` : `${count} selected`}
      </span>
      {!all && pageFull && total > count && total > MAX_BULK && (
        <span className="text-sm text-slate-600">{total.toLocaleString("en-IN")} match — narrow the filters to act on all of them (at most {MAX_BULK.toLocaleString("en-IN")} at a time).</span>
      )}
      {!all && pageFull && total > count && total <= MAX_BULK && (
        <button type="button" onClick={onSelectAll} className="text-sm font-semibold text-accent-700 hover:underline">
          Select all {total.toLocaleString("en-IN")} matching questions
        </button>
      )}
      <button type="button" onClick={onClear} className="inline-flex items-center gap-1 text-sm text-slate-600 hover:text-slate-900">
        <X className="h-3.5 w-3.5" /> Deselect all
      </button>
      <div className="ml-auto flex flex-wrap items-center gap-1.5">
        <Button size="sm" variant="secondary" disabled={disabled} loading={busy === "approve"} onClick={() => run("approve")}><CheckCircle2 className="h-3.5 w-3.5" /> Approve</Button>
        <ConfirmButton title={`Reject ${what}?`} confirmLabel="Reject" variant="secondary" disabled={disabled}
          message="Only drafts are rejected; other questions are skipped. Rejected drafts are never used and cannot be approved later."
          onConfirm={() => run("reject")}><XCircle className="h-3.5 w-3.5" /> Reject</ConfirmButton>
        <Button size="sm" variant="secondary" disabled={disabled} loading={busy === "activate"} onClick={() => run("activate")}><Power className="h-3.5 w-3.5" /> Activate</Button>
        <Button size="sm" variant="secondary" disabled={disabled} loading={busy === "deactivate"} onClick={() => run("deactivate")}><PowerOff className="h-3.5 w-3.5" /> Deactivate</Button>
        <Button size="sm" variant="secondary" disabled={disabled} onClick={() => setMoveOpen(true)}><FolderInput className="h-3.5 w-3.5" /> Move to module</Button>
        <Button size="sm" variant="secondary" disabled={disabled} loading={busy === "export"} onClick={exportCsv}><Download className="h-3.5 w-3.5" /> Export</Button>
        <ConfirmButton title={`Delete ${what}?`} confirmLabel="Delete" variant="danger" disabled={disabled}
          message="The questions are archived: they leave the bank and every list, and are never used in new exams. Past exams and results keep their copies, and you can restore them from the Archived filter."
          onConfirm={() => run("archive")}><Archive className="h-3.5 w-3.5" /> Delete</ConfirmButton>
      </div>
      <MoveDialog open={moveOpen} onOpenChange={setMoveOpen} what={what} onMove={async (mid) => { await run("assign_module", { module_id: mid }); setMoveOpen(false); }} />
    </div>
  );
}

function MoveDialog({ open, onOpenChange, what, onMove }: { open: boolean; onOpenChange: (o: boolean) => void; what: string; onMove: (id: number | null) => Promise<void> }) {
  const [mid, setMid] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const mods = useQuery({ queryKey: ["opt-modules"], queryFn: () => get<any>("/modules?page_size=200"), enabled: open, staleTime: 60_000 });
  const rows: any[] = Array.isArray(mods.data) ? mods.data : mods.data?.items ?? [];
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Move to module" description={`Set the module for ${what}.`}
      footer={<>
        <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button loading={saving} disabled={mid === null} onClick={async () => { setSaving(true); try { await onMove(mid); } finally { setSaving(false); } }}>Move</Button>
      </>}>
      <Field label="Module">
        <SearchSelect options={rows.map((m) => ({ value: m.id, label: m.name }))} value={mid} onChange={setMid} aria-label="Module"
          placeholder={mods.isLoading ? "Loading modules…" : "Search modules"} allowEmpty={false} />
      </Field>
    </Dialog>
  );
}

/** What the last bulk action skipped, with the reasons, until dismissed. */
export function BulkSummary({ result, onClose }: { result: BulkResult | null; onClose: () => void }) {
  if (!result || !result.skipped.length) return null;
  const reasons = new Map<string, number[]>();
  for (const s of result.skipped) reasons.set(s.reason, [...(reasons.get(s.reason) ?? []), s.id]);
  return (
    <div role="status" className="flex items-start gap-3 border-b px-4 py-3 text-sm" style={{ background: "var(--warning-soft)", borderColor: "var(--warning-line)" }}>
      <div className="min-w-0 flex-1">
        <p className="font-semibold text-slate-900">{result.done} done, {result.skipped.length} skipped</p>
        <ul className="mt-1 space-y-0.5 text-xs text-slate-700">
          {[...reasons].map(([r, ids]) => <li key={r}>{r}: {ids.length} ({ids.slice(0, 8).map((i) => `#${i}`).join(", ")}{ids.length > 8 ? "…" : ""})</li>)}
        </ul>
      </div>
      <button type="button" onClick={onClose} aria-label="Dismiss" className="text-slate-500 hover:text-slate-900"><X className="h-4 w-4" /></button>
    </div>
  );
}
