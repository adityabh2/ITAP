/** One line per job opening for a period: applications, how far they came, scores and outcomes. */
import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BarChart3, Download } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, Card, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, TBody, Td, Th, THead, Table } from "@/components/ui";
import { downloadCsv } from "@/components/dashboard/csv";
import { get, qs } from "@/services/api-client";
import { pct } from "@/utils";
import type { ReportRow } from "./model";

const COLS = [["applications", "Applications"], ["invited", "Invited"], ["completed", "Completed"], ["shortlisted", "Shortlisted"], ["interview", "At interview"], ["hired", "Hired"], ["rejected", "Rejected"]] as const;

export default function RecruitmentReports() {
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const wrong = !!start && !!end && start > end;
  const q = useQuery({ queryKey: ["recruitment", "report", start, end], enabled: !wrong, placeholderData: keepPreviousData,
    queryFn: () => get<ReportRow[]>(`/recruitment/report${qs({ start: start || undefined, end: end || undefined })}`) });
  const rows = q.data ?? [];
  return (
    <div>
      <PageHeader title="Reports" description="Applications received in the period and what became of them. Shortlisted includes everyone who went further." />
      <Card>
        <div className="flex flex-wrap items-end gap-3 border-b border-slate-100 p-3">
          <Field label="Applied from"><Input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
          <Field label="Applied until" error={wrong ? "Must not be before the first date" : undefined}><Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
          <Button className="ml-auto" variant="secondary" disabled={!rows.length} onClick={() => downloadCsv("recruitment-report", rows.map((r) => ({
            Job: r.job, Status: r.status, Openings: r.openings, ...Object.fromEntries(COLS.map(([k, l]) => [l, r[k]])), "Average %": r.average })))}><Download className="h-4 w-4" /> Export CSV</Button>
        </div>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !rows.length ? (
          <EmptyState icon={<BarChart3 />} title="No job openings yet" description="Create a job opening to report on it." />
        ) : (
          <Table><THead><Th>Job opening</Th><Th className="text-right">Openings</Th>{COLS.map(([k, l]) => <Th key={k} className="text-right">{l}</Th>)}<Th className="text-right">Average</Th></THead>
            <TBody>{rows.map((r) => (
              <tr key={r.job_id}><Td><Link to={`/admin/recruitment/jobs/${r.job_id}`} className="font-medium text-slate-900 hover:text-accent-700">{r.job}</Link></Td><Td className="figure text-right">{r.openings}</Td>
                {COLS.map(([k]) => <Td key={k} className="figure text-right">{r[k]}</Td>)}<Td className="figure text-right">{r.average == null ? "—" : pct(r.average)}</Td></tr>))}</TBody></Table>
        )}
      </Card>
    </div>
  );
}
