/** Drag-and-drop (or browse) for several documents at once, and the per-file upload queue with progress bars. */
import { UploadCloud } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { ProgressBar } from "@/components/ui";
import { cn } from "@/utils";
import { uploadMaterial, type Material } from "@/features/modules/api";
import { ACCEPTED, fileProblem } from "@/features/modules/helpers";

export function FileDrop({ onFiles, disabled, compact }: { onFiles: (files: File[]) => void; disabled?: boolean; compact?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    if (!disabled && e.dataTransfer.files?.length) onFiles(Array.from(e.dataTransfer.files));
  };
  return (
    <div
      onDragOver={(e) => { e.preventDefault(); if (!disabled) setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
      className={cn("rounded-xl border-2 border-dashed text-center transition-colors", compact ? "p-3" : "p-6",
        over ? "border-accent-500 bg-accent-50" : "border-slate-300 bg-slate-50/50", disabled && "opacity-60")}>
      <UploadCloud className={cn("mx-auto text-slate-400", compact ? "h-5 w-5" : "h-7 w-7")} aria-hidden />
      <p className="mt-1 text-sm text-slate-700">
        Drop files here or{" "}
        <button type="button" disabled={disabled} className="font-semibold text-accent-700 underline-offset-2 hover:underline"
          onClick={() => ref.current?.click()}>browse</button>
      </p>
      <p className="text-xs text-slate-500">PDF, DOCX, TXT or MD · up to 20 MB each · several at once</p>
      <input ref={ref} type="file" multiple accept={ACCEPTED.join(",")} className="hidden" tabIndex={-1} aria-label="Files to add"
        onChange={(e) => { if (e.target.files?.length) onFiles(Array.from(e.target.files)); e.target.value = ""; }} />
    </div>
  );
}

export type UploadRow = { key: string; name: string; pct: number; error?: string; done?: boolean };

/** Upload files one after another to a module; each row shows its own progress or its error. */
export function useUploads() {
  const [rows, setRows] = useState<UploadRow[]>([]);
  const patch = (key: string, p: Partial<UploadRow>) => setRows((r) => r.map((x) => (x.key === key ? { ...x, ...p } : x)));
  const run = async (mid: number, files: File[], replaceId?: number): Promise<Material[]> => {
    const added: UploadRow[] = files.map((f, i) => ({ key: `${Date.now()}-${i}-${f.name}`, name: f.name, pct: 0, error: fileProblem(f) ?? undefined }));
    setRows((r) => [...added, ...r]);
    const out: Material[] = [];
    for (let i = 0; i < files.length; i++) {
      const row = added[i];
      if (row.error) continue;
      try {
        out.push(await uploadMaterial(mid, files[i], null, (pct) => patch(row.key, { pct }), replaceId));
        patch(row.key, { pct: 100, done: true });
      } catch (e) {
        patch(row.key, { error: e instanceof Error ? e.message : String(e) });
      }
    }
    return out;
  };
  return { rows, run, clear: () => setRows([]) };
}

export function UploadList({ rows }: { rows: UploadRow[] }) {
  if (!rows.length) return null;
  return (
    <ul className="mt-3 space-y-2" aria-label="Uploads">
      {rows.map((u) => (
        <li key={u.key} className="text-xs">
          <div className="flex justify-between gap-2">
            <span className="truncate text-slate-700">{u.name}</span>
            <span className="tabular-nums text-slate-500">{u.error ? "not added" : u.done ? "uploaded — reading…" : `${u.pct}%`}</span>
          </div>
          {!u.error && <div className="mt-1"><ProgressBar value={u.pct} /></div>}
          {u.error && <p className="mt-1 text-red-600">{u.error}</p>}
        </li>
      ))}
    </ul>
  );
}
