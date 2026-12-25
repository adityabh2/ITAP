/**
 * Many resumes at once. Files are sent one after another, so a large batch shows real progress, never exceeds the size of one
 * request, and one refused file does not stop the others. Used for new employees and for the candidates of a job.
 */
import { useRef, useState, type DragEvent } from "react";
import { CheckCircle2, CopyMinus, FileText, UploadCloud, XCircle } from "lucide-react";
import { Button, ProgressBar } from "@/components/ui";
import { api } from "@/services/api-client";
import { cn } from "@/utils";
import { fileProblem, RESUME_TYPES, type UploadResult } from "./model";

const ICON = { uploaded: <CheckCircle2 className="h-4 w-4 text-emerald-600" />, duplicate: <CopyMinus className="h-4 w-4 text-amber-600" />, refused: <XCircle className="h-4 w-4 text-red-600" /> };

/** `brief`: the caller shows the files itself (see `onFile`), so only those that were not accepted are listed here. */
export function ResumeUpload({ url, onDone, onFile, brief }: { url: string; onDone?: (results: UploadResult[]) => void; onFile?: (r: UploadResult) => void; brief?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [total, setTotal] = useState(0);
  const [results, setResults] = useState<UploadResult[]>([]);
  const busy = total > 0 && results.length < total;

  async function send(files: File[]) {
    if (!files.length || busy) return;
    setTotal(files.length);
    const done: UploadResult[] = [];
    setResults(done);
    for (const f of files) {
      let r: UploadResult = { filename: f.name, result: "refused", message: fileProblem(f) };
      if (!r.message) {
        try {
          const form = new FormData();
          form.append("files", f);
          r = { ...(await api<{ files: UploadResult[] }>(url, { form })).files[0], filename: f.name };
        } catch (e) {
          r.message = e instanceof Error ? e.message : "The upload did not finish";
        }
      }
      done.push(r);
      setResults([...done]);
      onFile?.(r);
    }
    onDone?.(done);
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); void send(Array.from(e.dataTransfer.files)); };
  const listed = brief ? results.filter((r) => r.result === "refused") : results;
  const small = brief && total > 0;
  const n = (k: UploadResult["result"]) => results.filter((r) => r.result === k).length;

  return (
    <div className="space-y-4">
      <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={cn("drop-zone flex", small ? "items-center gap-3 px-4 py-3" : "flex-col items-center px-6 py-7 text-center")} data-small={small || undefined} data-over={over || undefined}>
        <span aria-hidden className="drop-icon"><UploadCloud /></span>
        <div className={small ? "min-w-0 flex-1" : "mb-3"}><p className="text-sm font-medium text-slate-900">{small ? "Drop more resumes here" : "Drop resumes here"}</p>
        <p className="mt-0.5 text-xs text-slate-500">PDF, DOCX or TXT, up to 10 MB each. Add as many as you like.</p></div>
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => input.current?.click()}>Choose files</Button>
        <input ref={input} type="file" multiple accept={RESUME_TYPES} className="hidden" tabIndex={-1} aria-label="Resumes to upload"
          onChange={(e) => { const files = Array.from(e.target.files ?? []); e.target.value = ""; void send(files); }} />
      </div>
      {total > 0 && (!brief || busy || listed.length > 0) && (
        <div>
          <div className="mb-1.5 flex justify-between text-xs text-slate-600" role="status">
            <span>{busy ? `Uploading ${results.length + 1} of ${total}` : `${n("uploaded")} uploaded${n("duplicate") ? `, ${n("duplicate")} already here` : ""}${n("refused") ? `, ${n("refused")} not accepted` : ""}`}</span>
            <span className="tabular-nums">{results.length} / {total}</span>
          </div>
          <ProgressBar value={Math.round((100 * results.length) / total)} />
          {listed.length > 0 && <ul className="mt-3 max-h-56 divide-y divide-slate-100 overflow-y-auto rounded-control border border-slate-200 text-sm">
            {listed.map((r, i) => (
              <li key={i} className="flex items-start gap-2.5 px-3 py-2">
                <span className="mt-0.5 shrink-0" aria-hidden>{ICON[r.result] ?? <FileText className="h-4 w-4" />}</span>
                <span className="min-w-0"><span className="block truncate text-slate-800">{r.filename}</span>
                  {r.message && <span className="block text-xs text-slate-500">{r.message}</span>}</span>
              </li>
            ))}
          </ul>}
        </div>
      )}
    </div>
  );
}
