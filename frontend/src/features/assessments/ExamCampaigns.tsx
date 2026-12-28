/** Campaigns: a name and the people it is for, kept so that the next examination can start from it. */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Archive, ArchiveRestore, FolderPlus, Megaphone, Pencil, Plus, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { Button, Card, ConfirmButton, Dialog, DialogClose, EmptyState, ErrorBox, Field, Input, Loading, Select, TBody, Td, Textarea, Th, THead, Table } from "@/components/ui";
import { del, get, post, put } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { isDirty } from "@/hooks/useUnsavedGuard";
import { fmtDateTime, pct } from "@/utils";
import { AudienceChoice } from "./AudienceChoice";
import { audienceProblem, audienceTargets, emptyAudience, pickOf, type AudiencePick } from "./quick";
import { hasTargets, type Targets } from "./studio/Audience";

export type ExamCampaign = {
  id: number; name: string; description: string | null; audience: Targets; people: number | null; archived: boolean; exams: number; assigned: number;
  completed: number; average_percent: number | null; created_by: string | null; created_at: string;
};
const KEY = ["exam-campaigns"];
export const useExamCampaigns = (archived = false, enabled = true) =>
  useQuery({ enabled, queryKey: [...KEY, archived], queryFn: () => get<ExamCampaign[]>(`/exam-campaigns${archived ? "?archived=true" : ""}`), staleTime: 30_000 });

/** Make or change a campaign. `start` is the audience already chosen on the page it was opened from. */
export function CampaignDialog({ campaign, start, onClose, onSaved }: { campaign?: ExamCampaign; start?: AudiencePick; onClose: () => void; onSaved?: (c: ExamCampaign) => void }) {
  const kept = campaign && hasTargets(campaign.audience) ? pickOf(campaign.audience) : null;
  const mixed = !!campaign && hasTargets(campaign.audience) && !kept;  // made through the API: shown, and kept unless changed
  const [f, setF] = useState(() => ({ name: campaign?.name ?? "", description: campaign?.description ?? "", later: campaign ? !kept : !start || !!audienceProblem(start), pick: kept ?? start ?? emptyAudience() }));
  const [base] = useState(f);
  const [touched, setTouched] = useState(false);
  const [tried, setTried] = useState(false);
  const save = useAction((b: unknown) => (campaign ? put<ExamCampaign>(`/exam-campaigns/${campaign.id}`, b) : post<ExamCampaign>("/exam-campaigns", b)), {
    success: campaign ? "Campaign saved" : "Campaign created", invalidate: [KEY], onSuccess: (c: ExamCampaign) => { onSaved?.(c); onClose(); } });
  const noName = !f.name.trim() ? "Give the campaign a name" : null;
  const noPeople = f.later ? null : audienceProblem(f.pick);
  const submit = () => {
    setTried(true);
    if (noName || noPeople) return;
    save.mutate({ name: f.name.trim(), description: f.description.trim() || null, audience: mixed && !touched ? campaign!.audience : f.later ? {} : audienceTargets(f.pick) });
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }} wide title={campaign ? "Edit campaign" : "New campaign"} dirty={!save.isSuccess && isDirty(base, f)}
      description={campaign ? "Examinations that already exist keep the people they were made for." : "Examinations you put in it start with these people, and their results are counted together."}
      footer={<><DialogClose asChild><Button variant="secondary">Cancel</Button></DialogClose><Button loading={save.isPending} onClick={submit}>{campaign ? "Save" : "Create campaign"}</Button></>}>
      <div className="space-y-5">
        <Field label="Name" error={tried ? noName ?? undefined : undefined}><Input autoFocus maxLength={150} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="January skills campaign" /></Field>
        <Field label="Description (optional)"><Textarea className="min-h-[60px]" maxLength={1000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
        <div>
          <div className="label mb-2">Who is it for?</div>
          {mixed && !touched && <p className="mb-2 text-sm text-slate-600">{campaign!.people} people, chosen in more than one way. Pick below only to replace them.</p>}
          <AudienceChoice value={f.pick} onChange={(p) => { setTouched(true); setF({ ...f, later: false, pick: { ...f.pick, ...p } }); }}
            later={{ selected: f.later && !(mixed && !touched), onSelect: () => { setTouched(true); setF({ ...f, later: true }); } }} />
          {tried && noPeople && <p role="alert" className="mt-2 text-sm font-medium text-red-700">{noPeople}</p>}
        </div>
      </div>
    </Dialog>
  );
}

/** Put an examination in a campaign, or make the campaign right here. */
export function CampaignField({ value, onChange, start }: { value: number | null; onChange: (c: ExamCampaign | null) => void; start?: AudiencePick }) {
  const list = useExamCampaigns();
  const [making, setMaking] = useState(false);
  const known = list.data?.some((c) => c.id === value);
  return (
    <div>
      <div className="flex flex-wrap items-end gap-2">
        <Field label="Campaign (optional)" className="min-w-0 flex-1 basis-56">
          <Select value={value ?? ""} disabled={list.isLoading} onChange={(e) => onChange(list.data?.find((c) => c.id === Number(e.target.value)) ?? null)}>
            <option value="">No campaign</option>
            {value && !known ? <option value={value}>{list.isLoading ? "Loading…" : "Archived campaign"}</option> : null}
            {list.data?.map((c) => <option key={c.id} value={c.id}>{c.name}{c.people != null ? ` · ${c.people} ${c.people === 1 ? "person" : "people"}` : ""}</option>)}
          </Select>
        </Field>
        <Button variant="secondary" onClick={() => setMaking(true)}><FolderPlus className="h-4 w-4" aria-hidden /> New campaign</Button>
      </div>
      {list.error && <p className="mt-1 text-xs text-red-700">{(list.error as Error).message}</p>}
      {making && <CampaignDialog start={start} onClose={() => setMaking(false)} onSaved={onChange} />}
    </div>
  );
}

/** The Campaigns tab. */
export function CampaignList({ onOpen }: { onOpen: (c: ExamCampaign) => void }) {
  const [archived, setArchived] = useState(false);
  const [edit, setEdit] = useState<ExamCampaign | "new" | null>(null);
  const q = useExamCampaigns(archived);
  const archive = useAction((c: ExamCampaign) => post(`/exam-campaigns/${c.id}/archive`, { archived: !c.archived }), { success: archived ? "Campaign is back in use" : "Campaign archived", invalidate: [KEY] });
  const remove = useAction((c: ExamCampaign) => del(`/exam-campaigns/${c.id}`), { success: "Campaign deleted", invalidate: [KEY] });
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">A campaign keeps a group of people and every examination made for them together.</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" onClick={() => setArchived(!archived)}>{archived ? "Show active" : "Show archived"}</Button>
          <Button onClick={() => setEdit("new")}><Plus className="h-4 w-4" aria-hidden /> New campaign</Button>
        </div>
      </div>
      <Card>
        {q.isLoading ? <Loading /> : q.error ? <div className="p-4"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !q.data?.length ? (
          <EmptyState icon={<Megaphone />} title={archived ? "Nothing archived" : "No campaigns yet"} description={archived ? "Archived campaigns are listed here." : "Name a campaign, choose who it is for, and use it for every examination you give them."}
            action={archived ? undefined : <Button onClick={() => setEdit("new")}><Plus className="h-4 w-4" aria-hidden /> New campaign</Button>} />
        ) : (
          <Table>
            <THead><Th>Campaign</Th><Th className="text-right">People</Th><Th className="text-right">Examinations</Th><Th>Completed</Th><Th className="text-right">Average</Th><Th className="text-right"><span className="sr-only">Actions</span></Th></THead>
            <TBody>{q.data.map((c) => (
              <tr key={c.id}>
                <Td><button type="button" className="text-left font-medium text-slate-900 hover:text-accent-700" onClick={() => onOpen(c)}>{c.name}</button>
                  {c.description && <div className="max-w-md truncate text-xs text-slate-600" title={c.description}>{c.description}</div>}
                  <div className="text-xs text-slate-500">{c.created_by ? `${c.created_by} · ` : ""}{fmtDateTime(c.created_at)}</div></Td>
                <Td className="text-right tabular-nums">{c.people ?? <span className="text-xs text-slate-500">Chosen each time</span>}</Td>
                <Td className="text-right tabular-nums">{c.exams}</Td>
                <Td className="tabular-nums">{c.assigned ? `${c.completed} of ${c.assigned}` : "—"}</Td>
                <Td className="text-right tabular-nums">{c.average_percent == null ? "—" : pct(c.average_percent)}</Td>
                <Td className="w-px whitespace-nowrap text-right"><span className="inline-flex items-center gap-1">
                  {!c.archived && <Button size="sm" variant="secondary" asChild><Link to={`/admin/assess/quick?campaign=${c.id}`}><Plus className="h-3.5 w-3.5" aria-hidden /> Examination</Link></Button>}
                  {!c.archived && <Button size="icon" variant="ghost" aria-label={`Edit ${c.name}`} onClick={() => setEdit(c)}><Pencil className="h-4 w-4" /></Button>}
                  <Button size="icon" variant="ghost" aria-label={`${c.archived ? "Use again" : "Archive"} ${c.name}`} disabled={archive.isPending} onClick={() => archive.mutate(c)}>{c.archived ? <ArchiveRestore className="h-4 w-4" /> : <Archive className="h-4 w-4" />}</Button>
                  {!c.exams && <ConfirmButton size="sm" variant="danger" title={`Delete “${c.name}”?`} confirmLabel="Delete" message="It holds no examinations. This cannot be undone." onConfirm={() => remove.mutateAsync(c).catch(() => undefined)}><Trash2 className="h-4 w-4" aria-hidden /><span className="sr-only">Delete {c.name}</span></ConfirmButton>}
                </span></Td>
              </tr>))}</TBody>
          </Table>
        )}
      </Card>
      {edit && <CampaignDialog key={edit === "new" ? "new" : edit.id} campaign={edit === "new" ? undefined : edit} onClose={() => setEdit(null)} />}
    </div>
  );
}
