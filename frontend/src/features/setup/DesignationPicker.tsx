/**
 * Designation dropdown filtered to one department, with "+ New designation" inline: the name is added to that
 * department (POST /departments/{id}/designations: creates it, or links the organisation's existing one) and selected.
 */
import { useState } from "react";
import { Plus } from "lucide-react";
import { Button, Input, SearchSelect } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction, useDesignations } from "@/hooks/useApi";
import { ORG_KEYS } from "./api";

export function DesignationPicker({ departmentId, value, onChange, id, invalid }: {
  departmentId: number | null; value: number | null; onChange: (v: number | null) => void; id?: string; invalid?: boolean;
}) {
  const { can } = useAuth();
  const list = useDesignations(departmentId);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const create = useAction((n: string) => post(`/departments/${departmentId}/designations`, { name: n }), {
    success: (d: any) => `${d.name} added`, invalidate: ORG_KEYS,
    onSuccess: (d: any) => { onChange(d.id); setAdding(false); setName(""); },
  });
  const add = () => { if (name.trim()) create.mutate(name.trim()); };
  if (!departmentId) return <SearchSelect id={id} options={[]} value={null} onChange={() => {}} disabled placeholder="Pick a department first" aria-invalid={invalid} />;
  return (
    <div className="space-y-1.5">
      {adding ? (
        <div className="flex gap-1.5">
          <Input id={id} autoFocus placeholder="New designation name" value={name} onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } if (e.key === "Escape") setAdding(false); }} />
          <Button size="sm" className="h-control" onClick={add} loading={create.isPending}>Add</Button>
          <Button size="sm" variant="ghost" className="h-control" onClick={() => setAdding(false)}>Cancel</Button>
        </div>
      ) : (
        <SearchSelect id={id} allowEmpty={false} aria-invalid={invalid}
          options={(list.data ?? []).map((d) => ({ value: d.id, label: d.name }))} value={value} onChange={onChange}
          placeholder={list.data && !list.data.length ? "No designations yet" : "Select…"} />
      )}
      {!adding && can("designations.manage") && (
        <button type="button" className="inline-flex items-center gap-1 text-xs font-semibold text-accent-700 hover:underline" onClick={() => setAdding(true)}>
          <Plus className="h-3 w-3" aria-hidden /> New designation
        </button>
      )}
    </div>
  );
}
