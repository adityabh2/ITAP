/**
 * Registrations waiting for approval, shown on the dashboard to people who may approve them. Approve lets the person
 * sign in straight away (with the department they asked for); Reject refuses the registration. The full list, with
 * department and designation choices, is on Employees → Registrations.
 */
import { useQuery } from "@tanstack/react-query";
import { UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, CardHeader, ConfirmButton } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { fmtDateTime } from "@/utils";

type Row = { id: number; user_id: number; full_name: string; email: string; requested_department: string | null; email_verified: boolean; created_at: string };

export function PendingRegistrationsCard() {
  const q = useQuery({
    queryKey: ["registrations", "dashboard-pending"], refetchInterval: 60_000,
    queryFn: () => get<{ items: Row[]; total: number }>("/registrations?status=pending&page=1&page_size=5"),
  });
  const inv = [["registrations"], ["employees"], ["employee-options"], ["dashboard-home"]];
  const approve = useAction((id: number) => post(`/registrations/${id}/approve`, {}), { success: "Approved: they can sign in now", invalidate: inv });
  const reject = useAction((id: number) => post(`/registrations/${id}/reject`, {}), { success: "Registration rejected", invalidate: inv });
  if (!q.data?.total) return null;  // nothing waiting (or still loading): the dashboard stays as it is
  return (
    <Card>
      <CardHeader icon={<UserCheck />} title="Registrations waiting for your approval"
        description="These people registered themselves and cannot sign in until you approve them."
        actions={<><Badge tone="amber">{q.data.total} waiting</Badge>
          <Link to="/admin/people/employees?tab=registrations" className="text-xs font-semibold text-accent-700 hover:underline">All registrations</Link></>} />
      <ul className="divide-y divide-slate-100">
        {q.data.items.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
            <PersonAvatar name={r.full_name} seed={r.user_id} size="sm" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-slate-900">{r.full_name}</div>
              <div className="truncate text-xs text-slate-500">{r.email} · {r.requested_department ?? "No department chosen"} · {fmtDateTime(r.created_at)}</div>
            </div>
            {!r.email_verified && <Badge tone="slate">E-mail not verified</Badge>}
            <div className="flex items-center gap-1.5">
              <ConfirmButton size="sm" variant="secondary" title={`Reject ${r.full_name}?`} confirmLabel="Reject"
                message="The registration is refused and this person cannot sign in." onConfirm={() => reject.mutateAsync(r.id)}>Reject</ConfirmButton>
              <Button size="sm" loading={approve.isPending && approve.variables === r.id} onClick={() => approve.mutate(r.id)}>Approve</Button>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}
