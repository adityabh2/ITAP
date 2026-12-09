/**
 * Evidence (GET /security/evidence): snapshots and recordings in scope, with retention dates. Items are opened only
 * through POST /security/evidence/{kind}/{id}/link (short-lived, audited); this list never loads the files themselves.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { Lock, Search } from "lucide-react";
import { Button, Card, DataPagination, EmptyState, Field, PageHeader, Select, Table, TBody, Td, Th, THead } from "@/components/ui";
import { useListParams } from "@/hooks/useListParams";
import { cn, fmtDate, fmtDateTime } from "@/utils";
import { useEvidence } from "./api";
import { EvidenceKindIcon, EvidenceViewerDialog, FilterBar, IncludeDeleted, QueryState } from "./components";
import { buildQuery, humanize } from "./helpers";
import type { EvidenceRow } from "./types";

const KEYS = ["kind", "attempt_id", "user_id", "assessment_id", "department_id", "start", "end", "include_deleted"] as const;

export default function EvidenceViewer() {
  const lp = useListParams();
  const q = useEvidence(buildQuery(lp.query, KEYS, { paged: true }));
  const [open, setOpen] = useState<EvidenceRow | null>(null);
  const filtered = KEYS.some((k) => lp.get(k));
  return (
    <div>
      <PageHeader title="Evidence" description="Snapshots and recordings captured during proctored exams. Each view issues a one-minute link and is recorded in the audit log." />
      <Card>
        <FilterBar lp={lp} show={["dates", "department", "employee", "assessment"]}
          extra={<>
            <Field label="Type">
              <Select value={lp.get("kind")} onChange={(e) => lp.set({ kind: e.target.value })}>
                <option value="">Snapshots and recordings</option><option value="snapshot">Snapshots</option><option value="recording">Recordings</option>
              </Select>
            </Field>
            <IncludeDeleted lp={lp} />
          </>} />
        {lp.get("attempt_id") && (
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2 text-xs text-slate-500">
            <span>Showing evidence for attempt #{lp.get("attempt_id")}</span>
            <Button size="sm" variant="ghost" onClick={() => lp.set({ attempt_id: "" })}>Show all</Button>
          </div>
        )}
        <QueryState q={q} isEmpty={!q.data?.items.length}
          empty={filtered
            ? <EmptyState icon={<Search />} title="No evidence matches these filters" />
            : <EmptyState icon={<Lock />} title="No evidence stored" description="Snapshots are captured only for the events an exam's integrity policy names." />}>
          <div className={cn("transition-opacity", q.isPlaceholderData && "opacity-60")}>
            <Table>
              <THead><Th>Item</Th><Th>Employee</Th><Th>Exam</Th><Th>Signal</Th><Th>Captured</Th><Th>Retention</Th><Th><span className="sr-only">Open</span></Th></THead>
              <TBody>
                {q.data?.items.map((e) => (
                  <tr key={`${e.kind}-${e.id}`} className={cn(e.deleted && "text-slate-400")}>
                    <Td><span className="inline-flex items-center gap-2 font-medium"><EvidenceKindIcon kind={e.kind} />{humanize(e.kind)}</span>
                      <div className="text-[11px] text-slate-500">
                        <Link to={`/admin/attempts/${e.attempt_id}`} className="hover:text-accent-700 hover:underline">Attempt #{e.attempt_id}</Link>
                      </div></Td>
                    <Td>{e.employee ?? "—"}</Td>
                    <Td><div className="max-w-[200px] truncate">{e.assessment ?? "—"}</div></Td>
                    <Td className="text-xs">{e.event_type ? humanize(e.event_type) : "—"}</Td>
                    <Td className="figure whitespace-nowrap text-xs">{fmtDateTime(e.captured_at, { timeStyle: "medium" })}</Td>
                    <Td className="whitespace-nowrap text-xs">
                      {e.deleted ? <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-500">Deleted</span>
                        : e.delete_after ? <>Until {fmtDate(e.delete_after)}</> : <span className="text-slate-400">Kept</span>}
                    </Td>
                    <Td className="text-right">
                      {!e.deleted && <Button size="sm" variant="secondary" onClick={() => setOpen(e)}>View</Button>}
                    </Td>
                  </tr>
                ))}
              </TBody>
            </Table>
          </div>
        </QueryState>
        {!q.isLoading && !q.error && <DataPagination {...lp.pager(q.data?.total ?? 0)} noun="items" />}
      </Card>
      <EvidenceViewerDialog onClose={() => setOpen(null)}
        item={open && { kind: open.kind, id: open.id, captured_at: open.captured_at, title: `${humanize(open.kind)} · ${open.employee ?? `attempt #${open.attempt_id}`}` }} />
    </div>
  );
}
