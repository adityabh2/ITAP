import { Link, useNavigate } from "react-router-dom";
import { Badge, StatusBadge, TBody, Td, Th, THead, Table, type Tone } from "@/components/ui";
import { fmtDateTime } from "@/utils";
import { AiFlagNote, REVIEW_TYPES } from "@/components/shared/assessment";

const TYPE_TONE: Record<string, Tone> = { proctoring_flag: "amber", auto_termination: "red", ai_flag: "amber", question_dispute: "blue", scoring: "teal" };

export function ReviewItemsTable({ items, showType = true }: { items: any[]; showType?: boolean }) {
  const nav = useNavigate();
  return (
    <Table>
      <THead>{showType && <Th>Type</Th>}<Th>Employee</Th><Th>Assessment</Th><Th>Summary</Th><Th>Priority</Th><Th>Status</Th><Th>Assigned to</Th><Th>Raised</Th></THead>
      <TBody>
        {items.map((it) => (
          <tr key={it.id} className={it.attempt_id ? "cursor-pointer hover:bg-slate-50/60" : ""} onClick={() => it.attempt_id && nav(`/admin/attempts/${it.attempt_id}`)}>
            {showType && (
              <Td className="whitespace-nowrap">
                <Badge tone={TYPE_TONE[it.item_type] ?? "slate"}>{REVIEW_TYPES[it.item_type] ?? it.item_type}</Badge>
                {it.item_type === "ai_flag" && <div className="mt-1 max-w-[12rem] whitespace-normal"><AiFlagNote /></div>}
              </Td>
            )}
            <Td>{it.employee ?? "—"}</Td>
            <Td>{it.attempt_id ? <Link to={`/admin/attempts/${it.attempt_id}`} className="text-accent-700 hover:underline" onClick={(e) => e.stopPropagation()}>{it.assessment}</Link> : "—"}</Td>
            <Td className="max-w-md"><div className="line-clamp-3 whitespace-pre-line text-xs text-slate-600">{it.summary}</div></Td>
            <Td>{it.priority === "high" ? <Badge tone="red">High</Badge> : <span className="text-xs text-slate-500">{it.priority}</span>}</Td>
            <Td><StatusBadge status={it.status} /></Td>
            <Td className="text-xs">{it.assigned_to_name ?? <span className="text-slate-400">Unassigned</span>}</Td>
            <Td className="whitespace-nowrap text-xs text-slate-500">{fmtDateTime(it.created_at)}</Td>
          </tr>
        ))}
      </TBody>
    </Table>
  );
}
