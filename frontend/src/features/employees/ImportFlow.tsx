/**
 * Bulk import with a preview: upload -> per-row validation (POST /employees/import?dry_run=true, nothing written)
 * -> confirm -> created / failed report (dry_run=false). The CSV template comes from GET /employees/import/template.
 */
import { useMemo, useState } from "react";
import { Download, FileSpreadsheet, Upload } from "lucide-react";
import { Badge, Button, Card, CardHeader, Checkbox, EmptyState, Table, TBody, Td, Th, THead } from "@/components/ui";
import { api, download } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { ORG_KEYS, useRoleOptions } from "@/features/setup/api";
import { IMPORT_COLUMNS, importSummary, type ImportRow } from "@/features/setup/model";

type Result = { dry_run: boolean; rows: ImportRow[]; total: number; valid: number; invalid: number; created: number; failed: number };

const STATUS: Record<ImportRow["status"], { label: string; tone: "green" | "red" | "blue" | "amber" }> = {
  ready: { label: "Ready", tone: "blue" }, created: { label: "Created", tone: "green" }, invalid: { label: "Error", tone: "red" }, failed: { label: "Failed", tone: "red" },
};

function reportCsv(rows: ImportRow[]) {
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [["row", "full_name", "email", "status", "errors"].join(","),
    ...rows.map((r) => [r.row, r.full_name, r.email, r.status, r.errors.join("; ")].map(esc).join(","))];
  const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "employee-import-report.csv";
  a.click();
  URL.revokeObjectURL(url);
}

export function ImportFlow({ compact }: { compact?: boolean }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Result | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [sendInvite, setSendInvite] = useState(true);
  const roles = useRoleOptions();
  const send = (dryRun: boolean) => {
    const form = new FormData();
    form.append("file", file as File);
    return api<Result>(`/employees/import?dry_run=${dryRun}&send_invite=${sendInvite}`, { method: "POST", form });
  };
  const check = useAction(() => send(true), { onSuccess: (r) => { setPreview(r); setResult(null); } });
  const run = useAction(() => send(false), {
    success: (r: Result) => `Created ${r.created} employee(s)${r.failed ? `, ${r.failed} failed` : ""}`, invalidate: ORG_KEYS,
    onSuccess: (r) => { setResult(r); setPreview(null); setFile(null); setInputKey((k) => k + 1); },
  });
  const shown = result ?? preview;
  const rows = useMemo(() => (shown?.rows ?? []).filter((r) => !onlyProblems || r.errors.length), [shown, onlyProblems]);
  const sum = shown ? importSummary(shown.rows) : null;
  const reset = () => { setPreview(null); setResult(null); setFile(null); setInputKey((k) => k + 1); };

  return (
    <div className={compact ? "space-y-4" : "grid grid-cols-1 gap-5 lg:grid-cols-3"}>
      <Card className={compact ? "" : "lg:col-span-2"}>
        <CardHeader title="Bulk import" description="1. Download the template  2. Upload the file  3. Check every row  4. Confirm. Nothing is created until you confirm."
          actions={<Button size="sm" variant="secondary" onClick={() => download("/employees/import/template", "employee-import-template.csv")}><Download className="h-3.5 w-3.5" /> CSV template</Button>} />
        <div className="space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <input key={inputKey} type="file" aria-label="Employee import file (CSV or XLSX)" accept=".csv,.xlsx,.xlsm"
              className="text-sm text-slate-700 file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-slate-700 hover:file:bg-slate-50"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); setResult(null); }} />
            <Button variant="secondary" disabled={!file} loading={check.isPending} onClick={() => check.mutate(undefined)}>
              <Upload className="h-4 w-4" /> Check file
            </Button>
          </div>
          {preview && sum && (
            <div className="space-y-3 rounded-control border border-slate-200 bg-slate-50 px-4 py-3 text-sm">
              <p><span className="font-semibold text-success-ink">{sum.ready}</span> of {sum.total} row(s) are ready; <span className={sum.invalid ? "font-semibold text-danger-ink" : "font-semibold"}>{sum.invalid}</span> have problems and will be skipped. Fix them in the file and check again, or import the ready rows now.</p>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <Checkbox label="Send activation invitations to the new employees" checked={sendInvite} onChange={setSendInvite} />
                <div className="flex gap-2">
                  <Button variant="secondary" onClick={reset}>Start again</Button>
                  <Button disabled={!sum.ready} loading={run.isPending} onClick={() => run.mutate(undefined)}>Import {sum.ready} ready row{sum.ready === 1 ? "" : "s"}</Button>
                </div>
              </div>
            </div>
          )}
          {result && sum && (
            <div role="status" className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-success-line bg-success-soft px-4 py-3 text-sm text-success-ink">
              <span>Import finished: {sum.created} created, {sum.failed} failed, {sum.invalid} skipped with errors.</span>
              <div className="flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => reportCsv(result.rows)}><Download className="h-3.5 w-3.5" /> Report</Button>
                <Button size="sm" variant="secondary" onClick={reset}>Import another file</Button>
              </div>
            </div>
          )}
        </div>
        {shown && (shown.rows.length ? (
          <>
            <div className="border-t border-slate-100 px-5 py-2"><Checkbox label="Show only rows with problems" checked={onlyProblems} onChange={setOnlyProblems} /></div>
            <Table>
              <THead><Th>Row</Th><Th>Name</Th><Th>E-mail</Th><Th>Department</Th><Th>Designation</Th><Th>Manager</Th><Th>Result</Th></THead>
              <TBody>
                {rows.map((r) => (
                  <tr key={r.row}>
                    <Td className="tabular-nums">{r.row}</Td>
                    <Td>{r.full_name || "—"}</Td>
                    <Td>{r.email || "—"}</Td>
                    <Td>{r.department ?? "—"}</Td>
                    <Td>{r.designation ?? "—"}</Td>
                    <Td className="text-xs">{r.manager_email ?? "—"}</Td>
                    <Td>
                      <Badge tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Badge>
                      {!!r.errors.length && <ul className="mt-1 list-inside list-disc text-xs text-danger-ink">{r.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>}
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </>
        ) : <EmptyState icon={<FileSpreadsheet />} title="The file has no data rows" description="Add one row per employee below the header row." />)}
      </Card>
      <Card>
        <CardHeader title="Template columns" description="The first row must be the header. Column names are case-insensitive." />
        <dl className="divide-y divide-slate-100 text-sm">
          {IMPORT_COLUMNS.map(([c, d]) => (
            <div key={c} className="px-5 py-2">
              <dt className="font-mono text-xs font-semibold text-slate-800">{c}</dt>
              <dd className="text-xs text-slate-500">{d}</dd>
            </div>
          ))}
        </dl>
        {roles.data && (
          <div className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
            Role codes: {roles.data.map((r) => <code key={r.id} className="mr-1.5 rounded bg-slate-100 px-1 py-0.5 text-[11px] text-slate-700">{r.code}</code>)}
          </div>
        )}
      </Card>
    </div>
  );
}
