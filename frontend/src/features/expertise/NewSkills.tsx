/** Skills employees wrote themselves that the catalogue does not know. Somebody decides once: add it, say which skill it is, or leave it out. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Card, CardHeader, Button, ErrorBox, Select } from "@/components/ui";
import { InlineError } from "@/components/shared/organization";
import { useAction } from "@/hooks/useApi";
import { get, post } from "@/services/api-client";

type NewSkill = { id: number; name: string; people?: number; similar: { skill_id: number; name: string } | null };
const KEYS = [["new-skills"], ["skills"], ["expertise-topics"], ["employee-expertise"], ["registrations"]];

export function NewSkills({ enabled = true }: { enabled?: boolean }) {
  const q = useQuery({ queryKey: ["new-skills"], queryFn: () => get<NewSkill[]>("/expertise/new-skills"), enabled });
  const [same, setSame] = useState<Record<number, string>>({});
  const act = useAction(({ id, path, body }: { id: number; path: string; body?: unknown }) => post(`/expertise/topics/${id}/${path}`, body), { success: "Saved", invalidate: KEYS });
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!q.data?.length) return null;  // nothing to decide: no empty box
  return (
    <Card className="mb-5">
      <CardHeader title={`${q.data.length} new ${q.data.length === 1 ? "skill" : "skills"} to decide on`} description="Employees added these themselves. Nothing enters the catalogue without you." />
      <ul className="max-h-[26rem] divide-y divide-slate-100 overflow-y-auto">{q.data.map((s) => {
        const busy = act.isPending && act.variables?.id === s.id;
        return (
          <li key={s.id} className="flex flex-wrap items-center gap-2 px-5 py-3 text-sm">
            <span className="min-w-[10rem] flex-1"><b className="font-medium text-slate-900">{s.name}</b><span className="ml-2 text-xs text-slate-500">{s.people ?? 0} {s.people === 1 ? "person" : "people"}</span></span>
            {s.similar && <Select className="w-56" aria-label={`${s.name} is the same as`} value={same[s.id] ?? ""} onChange={(e) => setSame({ ...same, [s.id]: e.target.value })}>
              <option value="">A new skill</option><option value={s.similar.skill_id}>Same as {s.similar.name}</option></Select>}
            <Button size="sm" loading={busy} onClick={() => act.mutate({ id: s.id, path: "catalogue", body: { skill_id: same[s.id] ? Number(same[s.id]) : null } })}>{same[s.id] ? "Merge" : "Add to catalogue"}</Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => act.mutate({ id: s.id, path: "keep-out" })}>Leave out</Button>
          </li>);
      })}</ul>
      <InlineError error={act.error} />
    </Card>
  );
}
