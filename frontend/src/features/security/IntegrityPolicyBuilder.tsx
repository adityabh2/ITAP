/**
 * Integrity policy builder (GET/PUT /assessments/{id}/integrity-policy). Pick an assessment, edit its policy with
 * client validation that mirrors the server, reset to the organisation defaults, save. Changes apply to attempts
 * started afterwards; running attempts keep the snapshot they started with.
 */
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Camera, Mic, RotateCcw, Save, ShieldCheck } from "lucide-react";
import {
  Button, Card, Checkbox, ChoiceCard, ChoiceGroup, EmptyState, ErrorBox, Field, Input, Loading, PageHeader, SearchSelect, Select,
} from "@/components/ui";
import { useAuth } from "@/contexts/AuthContext";
import { useListParams } from "@/hooks/useListParams";
import { ApiError } from "@/services/api-client";
import { cn } from "@/utils";
import { useAssessmentOptions, useAssessmentPolicy, usePolicyDefaults, useSavePolicy } from "./api";
import { Panel, SignalsNote } from "./components";
import {
  INTERRUPTION_OPTIONS, SNAPSHOT_EVENTS, humanize, serverFieldErrors, validatePolicy, withMode, type PolicyErrors,
} from "./helpers";
import type { IntegrityPolicy, Steps } from "./types";

export default function IntegrityPolicyBuilder() {
  const lp = useListParams();
  const { can } = useAuth();
  const asmts = useAssessmentOptions();
  const assessmentId = Number(lp.get("assessment_id")) || null;
  const canEdit = can("assessments.manage") && can("integrity.manage");
  const canPick = can("assessments.manage", "assessments.results");

  return (
    <div>
      <PageHeader title="Integrity policies" description="How each exam reacts to integrity signals: device checks, warning steps, snapshots and review routing." />
      <SignalsNote className="mb-4">
        Flags are signals for human review, not proof of misconduct, and browser monitoring cannot detect every method. Prefer warnings and review over
        automatic submission, and keep thresholds generous enough to absorb ordinary technical problems.
      </SignalsNote>
      <Card className="mb-4 p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-[minmax(0,420px)_1fr] md:items-end">
          <div>
            <label className="label" htmlFor="policy-assessment">Assessment</label>
            {canPick ? (
              <SearchSelect id="policy-assessment" placeholder={asmts.isLoading ? "Loading…" : "Choose an assessment"} allowEmpty={false}
                options={(asmts.data ?? []).map((a) => ({ value: a.id, label: a.name, hint: `${a.mode === "proctored" ? "Proctored" : "Normal"}${a.department ? ` · ${a.department}` : ""}` }))}
                value={assessmentId} onChange={(v) => lp.set({ assessment_id: v ?? "" })} />
            ) : (
              <Input id="policy-assessment" type="number" min={1} placeholder="Assessment ID" defaultValue={assessmentId ?? ""}
                onBlur={(e) => lp.set({ assessment_id: e.target.value })} />
            )}
          </div>
          <p className="text-xs text-slate-500">Changes apply to new attempts only. Attempts already running keep the policy they started with.</p>
        </div>
        {asmts.error ? <div className="mt-3"><ErrorBox error={asmts.error} onRetry={() => asmts.refetch()} /></div> : null}
      </Card>
      {assessmentId ? <PolicyEditor key={assessmentId} assessmentId={assessmentId} canEdit={canEdit} /> : (
        <Card><EmptyState icon={<ShieldCheck />} title="Choose an assessment" description="Its current integrity policy opens here for editing." /></Card>
      )}
    </div>
  );
}

function PolicyEditor({ assessmentId, canEdit }: { assessmentId: number; canEdit: boolean }) {
  const q = useAssessmentPolicy(assessmentId);
  const defaults = usePolicyDefaults();
  const save = useSavePolicy(assessmentId);
  const [draft, setDraft] = useState<IntegrityPolicy | null>(null);
  const [showErrors, setShowErrors] = useState(false);
  const [serverErrs, setServerErrs] = useState<PolicyErrors>({});

  useEffect(() => { if (q.data) setDraft(q.data); }, [q.data]);
  const clientErrs = useMemo(() => (draft ? validatePolicy(draft) : {}), [draft]);
  const errs: PolicyErrors = { ...(showErrors ? clientErrs : {}), ...serverErrs };
  const dirty = !!draft && !!q.data && JSON.stringify(draft) !== JSON.stringify(q.data);

  if (q.isLoading) return <Loading label="Loading policy…" />;
  if (q.error) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  if (!draft) return null;

  const update = (patch: Partial<IntegrityPolicy>) => { setDraft((d) => (d ? { ...d, ...patch } : d)); setServerErrs({}); };
  const normal = draft.mode === "normal";
  const ro = !canEdit;

  const submit = () => {
    setShowErrors(true);
    if (Object.keys(clientErrs).length) return;
    save.mutate(draft, {
      onSuccess: (p) => { setDraft(p); setShowErrors(false); },
      onError: (e) => setServerErrs(e instanceof ApiError ? serverFieldErrors(e.detail) : {}),
    });
  };

  return (
    <div className="space-y-4">
      {ro && <p className="rounded-control bg-slate-50 px-4 py-2 text-xs text-slate-600">Read only. Editing needs both the assessment and integrity management permissions.</p>}
      {save.error && !Object.keys(serverErrs).length && <ErrorBox error={save.error} />}
      {showErrors && Object.keys(clientErrs).length > 0 && (
        <p role="alert" className="rounded-control bg-rose-50 px-4 py-2 text-xs font-medium text-rose-700">Fix the highlighted fields before saving.</p>
      )}

      <Panel i={0} title="Mode" subtitle="Normal exams use browser signals only. Proctored exams can also require camera and microphone.">
        <ChoiceGroup label="Exam mode" className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <ChoiceCard selected={normal} disabled={ro} onClick={() => setDraft(withMode(draft, "normal"))} title="Normal">
            Tab switches, focus loss and full-screen exits are recorded. No device checks.
          </ChoiceCard>
          <ChoiceCard selected={!normal} disabled={ro} onClick={() => setDraft(withMode(draft, "proctored"))} title="Proctored">
            Adds camera and microphone checks, grace periods and snapshots.
          </ChoiceCard>
        </ChoiceGroup>
        <div className="mt-4 flex flex-wrap gap-x-6 gap-y-2">
          <Checkbox label={<span className="inline-flex items-center gap-1.5"><Camera className="h-3.5 w-3.5" /> Require camera</span>} disabled={ro || normal}
            checked={draft.require_camera} onChange={(v) => update({ require_camera: v })} />
          <Checkbox label={<span className="inline-flex items-center gap-1.5"><Mic className="h-3.5 w-3.5" /> Require microphone</span>} disabled={ro || normal}
            checked={draft.require_microphone} onChange={(v) => update({ require_microphone: v })} />
          <Checkbox label="Require full screen" disabled={ro} checked={draft.require_fullscreen} onChange={(v) => update({ require_fullscreen: v })} />
        </div>
        {normal && <p className="mt-2 text-xs text-slate-500">Device options are off in normal mode; the server never asks for the camera or microphone.</p>}
        <Err e={errs.mode ?? errs.require_camera ?? errs.require_microphone} />
      </Panel>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel i={1} title="Tab switches" subtitle="Counted each time the candidate leaves the exam tab.">
          <StepsEditor prefix="tab_switch" value={draft.tab_switch} errs={errs} ro={ro} onChange={(tab_switch) => update({ tab_switch })} />
        </Panel>
        <Panel i={2} title="Focus loss" subtitle="Counted when the exam window loses focus (another app or window).">
          <StepsEditor prefix="focus_loss" value={draft.focus_loss} errs={errs} ro={ro} onChange={(focus_loss) => update({ focus_loss })} />
        </Panel>
      </div>

      <Panel i={3} title="Device interruptions" subtitle={normal ? "Applies to proctored exams only." : "What happens when the camera or microphone stops during the exam."}
        className={cn(normal && "opacity-60")}>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {(["camera", "microphone"] as const).map((dev) => (
            <div key={dev} className="grid grid-cols-2 gap-3">
              <Field label={`${humanize(dev)} grace (seconds)`} error={errs[`grace_seconds.${dev}`]} hint="5–300">
                <NumInput value={draft.grace_seconds[dev]} disabled={ro || normal} min={5} max={300}
                  onChange={(v) => update({ grace_seconds: { ...draft.grace_seconds, [dev]: v ?? 0 } })} />
              </Field>
              <Field label={`If the ${dev} stops`} error={errs[`${dev}_interruption`]}>
                <Select value={draft[`${dev}_interruption`]} disabled={ro || normal}
                  onChange={(e) => update({ [`${dev}_interruption`]: e.target.value } as Partial<IntegrityPolicy>)}>
                  {INTERRUPTION_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </Select>
              </Field>
            </div>
          ))}
        </div>
      </Panel>

      <Panel i={4} title="Snapshots" subtitle="A camera still is stored only for the events you pick, no more often than the interval.">
        <Checkbox label="Capture snapshots on selected events" disabled={ro || normal} checked={draft.snapshots.enabled && !normal}
          onChange={(v) => update({ snapshots: { ...draft.snapshots, enabled: v } })} />
        {draft.snapshots.enabled && !normal && (
          <div className="mt-3 space-y-3">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4" role="group" aria-label="Snapshot events">
              {Array.from(new Set([...SNAPSHOT_EVENTS, ...draft.snapshots.on_events])).map((ev) => (
                <Checkbox key={ev} label={humanize(ev)} disabled={ro} checked={draft.snapshots.on_events.includes(ev)}
                  onChange={(v) => update({ snapshots: { ...draft.snapshots, on_events: v ? [...draft.snapshots.on_events, ev] : draft.snapshots.on_events.filter((x) => x !== ev) } })} />
              ))}
            </div>
            <Err e={errs["snapshots.on_events"]} />
            <Field label="Minimum interval (seconds)" hint="5–600" error={errs["snapshots.min_interval_seconds"]} className="max-w-[220px]">
              <NumInput value={draft.snapshots.min_interval_seconds} disabled={ro} min={5} max={600}
                onChange={(v) => update({ snapshots: { ...draft.snapshots, min_interval_seconds: v ?? 0 } })} />
            </Field>
          </div>
        )}
      </Panel>

      <Panel i={5} title="Submission and review" subtitle="How signals turn into actions and who looks at them.">
        <div className="space-y-3">
          <Checkbox label="Allow automatic submission (when off, every “submit” step becomes a final warning plus a review)" disabled={ro}
            checked={draft.auto_submit} onChange={(v) => update({ auto_submit: v })} />
          <Checkbox label="Require a manual review before results are released for any proctored attempt with a warning" disabled={ro}
            checked={draft.manual_review_required} onChange={(v) => update({ manual_review_required: v })} />
          <Field label="Risk score that routes an attempt to review" hint="1–100. The score never penalises on its own." error={errs.risk_review_threshold} className="max-w-[260px]">
            <NumInput value={draft.risk_review_threshold} disabled={ro} min={1} max={100} onChange={(v) => update({ risk_review_threshold: v ?? 0 })} />
          </Field>
        </div>
      </Panel>

      {canEdit && (
        <div className="sticky bottom-0 z-10 -mx-1 flex flex-wrap items-center justify-between gap-3 rounded-control border border-slate-200 bg-white/95 px-4 py-3 shadow-raised backdrop-blur">
          <span className="text-xs text-slate-500">{dirty ? "Unsaved changes. Saving affects new attempts only." : "No unsaved changes."}</span>
          <div className="flex gap-2">
            <Button variant="ghost" disabled={!defaults.data} onClick={() => { if (defaults.data) { setDraft(defaults.data); setServerErrs({}); } }}
              title={defaults.error ? "Defaults are unavailable" : undefined}>
              <RotateCcw className="h-4 w-4" /> Use defaults
            </Button>
            <Button variant="secondary" disabled={!dirty} onClick={() => { setDraft(q.data!); setServerErrs({}); setShowErrors(false); }}>Discard</Button>
            <Button onClick={submit} loading={save.isPending} disabled={!dirty}><Save className="h-4 w-4" /> Save policy</Button>
          </div>
        </div>
      )}
    </div>
  );
}

function StepsEditor({ prefix, value, errs, ro, onChange }: {
  prefix: string; value: Steps; errs: PolicyErrors; ro: boolean; onChange: (s: Steps) => void;
}) {
  return (
    <div className="grid grid-cols-3 gap-3">
      <Field label="Warn after" error={errs[`${prefix}.warn_after`]}>
        <NumInput value={value.warn_after} min={1} disabled={ro} onChange={(v) => onChange({ ...value, warn_after: v ?? 0 })} />
      </Field>
      <Field label="Final warning after" error={errs[`${prefix}.final_warn_after`]}>
        <NumInput value={value.final_warn_after} min={1} disabled={ro} onChange={(v) => onChange({ ...value, final_warn_after: v ?? 0 })} />
      </Field>
      <Field label="Submit after" hint="Empty: never" error={errs[`${prefix}.submit_after`]}>
        <NumInput value={value.submit_after} min={1} disabled={ro} nullable onChange={(v) => onChange({ ...value, submit_after: v })} />
      </Field>
    </div>
  );
}

/** Integer input; empty means null when `nullable`, otherwise NaN-free 0 so validation catches it. */
function NumInput({ value, onChange, min, max, disabled, nullable }: {
  value: number | null; onChange: (v: number | null) => void; min?: number; max?: number; disabled?: boolean; nullable?: boolean;
}) {
  return (
    <Input type="number" inputMode="numeric" step={1} min={min} max={max} disabled={disabled} className="figure"
      value={value ?? ""} placeholder={nullable ? "Never" : undefined}
      onChange={(e) => {
        const raw = e.target.value;
        if (raw === "") return onChange(nullable ? null : 0);
        const n = Number(raw);
        onChange(Number.isFinite(n) ? n : 0);
      }} />
  );
}

function Err({ e }: { e?: ReactNode }) {
  return e ? <p className="mt-1 text-xs font-medium text-rose-600">{e}</p> : null;
}
