/** Incident detail route (/admin/security/incidents/:id): the full case with a way back to the list. */
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { EmptyState, PageHeader } from "@/components/ui";
import { IncidentCase } from "./IncidentCase";

export default function IncidentPage() {
  const { id } = useParams();
  const n = Number(id);
  return (
    <div>
      <Link to="/admin/security/incidents" className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-accent-700">
        <ArrowLeft className="h-3.5 w-3.5" /> All incidents
      </Link>
      <PageHeader title="Incident" description="Review the signal in context before deciding. A flag is a prompt for human review, not proof." />
      {Number.isInteger(n) && n > 0 ? <IncidentCase id={n} /> : <EmptyState title="Incident not found" description="The link is not valid." />}
    </div>
  );
}
