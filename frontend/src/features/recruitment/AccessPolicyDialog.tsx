/** How candidates sign in, for invitations sent from now on. Whatever is chosen works once and is stored only as a hash. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Dialog, ErrorBox, Field, Loading, Select } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { useAction } from "@/hooks/useApi";
import { get, put } from "@/services/api-client";
import { cn } from "@/utils";
import { METHODS, RECRUITMENT_KEYS, type AccessPolicy } from "./model";

const HOURS: [number | null, string][] = [[null, "Until the examination closes"], [24, "24 hours"], [48, "2 days"], [72, "3 days"], [168, "7 days"]];

export function AccessPolicyDialog({ onClose }: { onClose: () => void }) {
  const q = useQuery({ queryKey: ["recruitment", "access-policy"], queryFn: () => get<AccessPolicy>("/recruitment/access-policy") });
  const [edit, setEdit] = useState<AccessPolicy | null>(null);
  const p = edit ?? q.data;
  const save = useAction((b: AccessPolicy) => put("/recruitment/access-policy", b), { success: "Saved for new invitations", invalidate: RECRUITMENT_KEYS, onSuccess: onClose });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="How candidates sign in" description="Every sign-in works once, for one examination. Invitations already sent stay as they are."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button disabled={!edit} loading={save.isPending} onClick={() => edit && save.mutate(edit)}>Save</Button></>}>
      {q.isLoading ? <Loading /> : q.error || !p ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : (
        <div className="space-y-5">
          <div role="radiogroup" aria-label="Way to sign in" className="space-y-2">
            {METHODS.map((m) => (
              <button key={m.key} type="button" role="radio" aria-checked={p.method === m.key} onClick={() => setEdit({ ...p, method: m.key })}
                className={cn("flex w-full items-start gap-3 rounded-control border px-4 py-3 text-left transition-colors", p.method === m.key ? "border-accent-600 bg-accent-50" : "border-slate-200 hover:border-slate-300")}>
                <span aria-hidden className={cn("mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full border", p.method === m.key ? "border-accent-600" : "border-slate-400")}>{p.method === m.key && <span className="h-2 w-2 rounded-full bg-accent-600" />}</span>
                <span><span className="block text-sm font-medium text-slate-900">{m.label}</span><span className="block text-xs text-slate-500">{m.hint}</span></span>
              </button>))}
          </div>
          <Field label="Works for" hint="Counted from the invitation, or from the opening when that is later.">
            <Select value={p.valid_hours ?? ""} onChange={(e) => setEdit({ ...p, valid_hours: e.target.value ? Number(e.target.value) : null })}>
              {[...HOURS, ...(p.valid_hours && !HOURS.some(([h]) => h === p.valid_hours) ? [[p.valid_hours, `${p.valid_hours} hours`] as [number, string]] : [])].map(([h, l]) => <option key={l} value={h ?? ""}>{l}</option>)}</Select>
          </Field>
          <InlineError error={save.error} />
        </div>
      )}
    </Dialog>
  );
}
