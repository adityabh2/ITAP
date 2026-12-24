/** Employees who asked for access, on the dashboard of people who decide. The full list is under People & Onboarding. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { UserCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { get } from "@/services/api-client";
import { PersonAvatar } from "@/features/employees/PersonAvatar";
import { recordCheck, ReviewDialog, type AccessRequest } from "@/features/onboarding/AccessRequests";

export function PendingRegistrationsCard() {
  const q = useQuery({ queryKey: ["registrations", "dashboard"], refetchInterval: 60_000, queryFn: () => get<{ items: AccessRequest[]; total: number }>("/registrations?status=open&page=1&page_size=5") });
  const [open, setOpen] = useState<AccessRequest | null>(null);
  if (!q.data?.total) return null;  // nothing waiting (or still loading): the dashboard stays as it is
  return (
    <Card>
      <CardHeader icon={<UserCheck />} title="New enrollments" description="These employees cannot sign in until you approve them."
        actions={<><Badge tone="amber">{q.data.total} waiting</Badge><Link to="/admin/onboarding?view=requests" className="text-xs font-semibold text-accent-700 hover:underline">All enrollments</Link></>} />
      <ul className="divide-y divide-slate-100">
        {q.data.items.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
            <PersonAvatar name={r.full_name} seed={r.user_id} size="sm" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-slate-900">{r.full_name}</div>
              <div className="truncate text-xs text-slate-500">{[r.employee_code, r.requested_department, recordCheck(r).text].filter(Boolean).join(" · ")}</div>
            </div>
            <Button size="sm" variant="secondary" aria-label={`Review the request of ${r.full_name}`} onClick={() => setOpen(r)}>Review</Button>
          </li>
        ))}
      </ul>
      <ReviewDialog key={open?.id ?? 0} req={open} onClose={() => setOpen(null)} />
    </Card>
  );
}
