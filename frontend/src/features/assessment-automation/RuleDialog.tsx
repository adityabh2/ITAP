/** Create or change one rule. The everyday choices are visible; the rest has safe defaults behind "More options". */
import { useState } from "react";
import { MultiPicker } from "@/components/shared/assessment";
import { Button, Checkbox, ChoiceCard, ChoiceGroup, Dialog, Field, Input, MoreOptions, Select } from "@/components/ui";
import { cleanTargets, hasTargets, useAudiencePreview } from "@/features/assessments/studio/Audience";
import { useTemplateList } from "@/features/assessments/studio/api";
import { useAction, useDepartments, useDesignations, useEmployeeOptions, useSkills } from "@/hooks/useApi";
import { post, put } from "@/services/api-client";
import { DAYS, draftFrom, NEW_RULE, REMINDERS, ruleProblem, TRIGGERS, type Rule, type RuleDraft } from "./model";
import { UpcomingDates } from "./UpcomingDates";

const numberOr = (v: string) => (v === "" ? null : Number(v));

export function RuleDialog({ rule, onClose }: { rule: Rule | "new"; onClose: () => void }) {
  const start = rule === "new" ? NEW_RULE : draftFrom(rule);
  const [d, setD] = useState<RuleDraft>(start);
  const [error, setError] = useState<string | null>(null);
  const set = (p: Partial<RuleDraft>) => { setD((x) => ({ ...x, ...p })); setError(null); };
  const depts = useDepartments(), desigs = useDesignations(), people = useEmployeeOptions(), skills = useSkills(), templates = useTemplateList();
  const preview = useAudiencePreview(d);
  const template = templates.data?.find((t) => t.key === d.template);
  const save = useAction(() => {
    const { department_ids, designation_ids, user_ids, all_employees, exclude_user_ids, ...rest } = d;
    const body = { ...rest, name: d.name.trim(), ...cleanTargets({ department_ids, designation_ids, user_ids, all_employees, exclude_user_ids }) };
    return rule === "new" ? post("/assessment-automation/rules", body) : put(`/assessment-automation/rules/${rule.id}`, body);
  }, { success: "Saved", invalidate: [["assessment-automation"]], onSuccess: onClose });
  const submit = () => { const why = ruleProblem(d); if (why) setError(why); else save.mutate(undefined); };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} wide dirty={JSON.stringify(d) !== JSON.stringify(start)} title={rule === "new" ? "New automation rule" : "Edit rule"}
      description="TALVO prepares the examination and checks the questions. It is published only as you decide below."
      footer={<>{error && <p role="alert" className="mr-auto self-center text-sm text-red-600">{error}</p>}<Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={save.isPending} onClick={submit}>Save rule</Button></>}>
      <div className="space-y-6">
        <Field label="Name" hint="Employees see this as the examination's name"><Input value={d.name} maxLength={150} onChange={(e) => set({ name: e.target.value })} placeholder="Monthly skills check" /></Field>

        <fieldset className="space-y-3">
          <legend className="mb-2 text-sm font-semibold text-slate-900">When</legend>
          <ChoiceGroup label="When" className="grid gap-2 sm:grid-cols-2">
            {TRIGGERS.map((t) => <ChoiceCard key={t.key} title={t.label} selected={d.trigger === t.key} onClick={() => set({ trigger: t.key })}>{t.hint}</ChoiceCard>)}
          </ChoiceGroup>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {d.trigger === "weekly" && <Field label="Weekday"><Select value={d.weekday} onChange={(e) => set({ weekday: Number(e.target.value) })}>{DAYS.map((x, i) => <option key={x} value={i}>{x}</option>)}</Select></Field>}
            {d.trigger === "monthly" && <Field label="Day of the month" hint={d.month_day > 28 ? "Shorter months use their last day" : undefined}><Select value={d.month_day} onChange={(e) => set({ month_day: Number(e.target.value) })}>{Array.from({ length: 31 }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}</Select></Field>}
            {d.trigger !== "joining" && <Field label="First date" hint={d.trigger === "fortnightly" ? "The 14 days are counted from here" : "Empty: from now on"}><Input type="date" value={d.starts_on ?? ""} onChange={(e) => set({ starts_on: e.target.value || null })} /></Field>}
            {d.trigger !== "joining" && <Field label="Last date" hint="Empty: no end"><Input type="date" min={d.starts_on ?? undefined} value={d.ends_on ?? ""} onChange={(e) => set({ ends_on: e.target.value || null })} /></Field>}
            {d.trigger === "joining" && <Field label="Days after joining"><Input type="number" min={0} max={60} value={d.open_after_days} onChange={(e) => set({ open_after_days: Number(e.target.value) })} /></Field>}
            <Field label="Opens at"><Input type="time" value={d.time} onChange={(e) => e.target.value && set({ time: e.target.value })} /></Field>
            <Field label="Stays open (hours)"><Input type="number" min={1} max={336} value={d.window_hours} onChange={(e) => set({ window_hours: Number(e.target.value) })} /></Field>
          </div>
          {d.trigger !== "joining" && <UpcomingDates when={(d.trigger === "fortnightly" && !d.starts_on) || (d.starts_on && d.ends_on && d.ends_on < d.starts_on) ? null
            : { trigger: d.trigger, weekday: d.weekday, month_day: d.month_day, time: d.time, starts_on: d.starts_on, ends_on: d.ends_on }} />}
        </fieldset>

        <fieldset className="space-y-3">
          <legend className="mb-2 text-sm font-semibold text-slate-900">Who</legend>
          <Checkbox label="Everyone in the organisation" checked={d.all_employees} onChange={(v) => set({ all_employees: v })} />
          {!d.all_employees && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Departments"><MultiPicker loading={depts.isLoading} error={depts.error} items={depts.data} value={d.department_ids} onChange={(v) => set({ department_ids: v })} getLabel={(x: any) => x.name} placeholder="Search departments…" /></Field>
              <Field label="Designations"><MultiPicker loading={desigs.isLoading} error={desigs.error} items={desigs.data} value={d.designation_ids} onChange={(v) => set({ designation_ids: v })} getLabel={(x: any) => x.name} placeholder="Search designations…" /></Field>
            </div>
          )}
          <p role="status" className="text-xs text-slate-600">
            {!hasTargets(d) ? "Choose at least one department, designation or person." : preview.data ? `${preview.data.total} ${preview.data.total === 1 ? "person matches" : "people match"} today. Later changes to teams are followed.` : "Counting…"}
          </p>
        </fieldset>

        <fieldset className="space-y-3">
          <legend className="mb-2 text-sm font-semibold text-slate-900">Examination</legend>
          <Field label="Skills" hint={d.skill_ids.length ? "Everyone is asked about these skills" : "Left empty, each person is asked about their own required and HR-approved skills"}>
            <MultiPicker loading={skills.isLoading} error={skills.error} items={skills.data} value={d.skill_ids} onChange={(v) => set({ skill_ids: v.slice(0, 20) })} getLabel={(x: any) => x.name} placeholder="Search skills…" />
          </Field>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Field label="Template"><Select value={d.template} onChange={(e) => set({ template: e.target.value })}>{!template && <option value={d.template}>Custom</option>}{templates.data?.map((t) => <option key={t.key} value={t.key}>{t.name}</option>)}</Select></Field>
            <Field label="Questions"><Input type="number" min={1} max={100} value={d.questions ?? ""} placeholder={template ? String(template.questions) : "Template"} onChange={(e) => set({ questions: numberOr(e.target.value) })} /></Field>
            <Field label="Minutes"><Input type="number" min={5} max={480} value={d.duration_minutes ?? ""} placeholder={template ? String(template.duration_minutes) : "Template"} onChange={(e) => set({ duration_minutes: numberOr(e.target.value) })} /></Field>
            <Field label="Mode"><Select value={d.mode} onChange={(e) => set({ mode: e.target.value as RuleDraft["mode"] })}><option value="proctored">Proctored</option><option value="normal">Normal</option></Select></Field>
          </div>
        </fieldset>

        <fieldset>
          <legend className="mb-2 text-sm font-semibold text-slate-900">Publishing</legend>
          <ChoiceGroup label="Publishing" className="grid gap-2 sm:grid-cols-2">
            <ChoiceCard title="Ask me first" selected={d.needs_approval} onClick={() => set({ needs_approval: true })}>You see who is included and approve before anyone is told</ChoiceCard>
            <ChoiceCard title="Publish by itself" selected={!d.needs_approval} onClick={() => set({ needs_approval: false })}>Only when everyone can get a full paper; otherwise it waits for you</ChoiceCard>
          </ChoiceGroup>
        </fieldset>

        <MoreOptions>
          <div className="mt-3 space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Results"><Select value={d.result_policy ?? ""} onChange={(e) => set({ result_policy: (e.target.value || null) as RuleDraft["result_policy"] })}>
                <option value="">As in the template</option><option value="immediate">Straight after submitting</option><option value="after_close">When the examination closes</option><option value="manual">When someone releases them</option></Select></Field>
              {d.trigger !== "joining" && <Field label="Prepare (days before)" hint="Time for you to look at it"><Input type="number" min={0} max={14} value={d.prepare_days} onChange={(e) => set({ prepare_days: Number(e.target.value) })} /></Field>}
              {!d.all_employees && <Field label="Also these people"><MultiPicker loading={people.isLoading} error={people.error} items={people.data} value={d.user_ids} onChange={(v) => set({ user_ids: v })} getLabel={(u) => u.full_name} getSub={(u) => u.email} placeholder="Search employees…" /></Field>}
              <Field label="Leave out"><MultiPicker loading={people.isLoading} error={people.error} items={people.data} value={d.exclude_user_ids} onChange={(v) => set({ exclude_user_ids: v })} getLabel={(u) => u.full_name} getSub={(u) => u.email} placeholder="Search employees…" /></Field>
            </div>
            <div><div className="mb-1.5 text-xs font-medium text-slate-700">Reminders</div><div className="flex flex-wrap gap-x-5 gap-y-2">
              {REMINDERS.map((r) => <Checkbox key={r.minutes} label={r.label} checked={d.reminders_minutes.includes(r.minutes)} onChange={(on) => set({ reminders_minutes: on ? [...d.reminders_minutes, r.minutes] : d.reminders_minutes.filter((m) => m !== r.minutes) })} />)}</div></div>
            <div className="flex flex-col gap-2">
              <Checkbox label="Give each person different questions" checked={d.unique_papers} onChange={(v) => set({ unique_papers: v })} />
              <Checkbox label="Allow questions a person has already seen" checked={d.allow_repeats} onChange={(v) => set({ allow_repeats: v })} />
            </div>
          </div>
        </MoreOptions>
      </div>
    </Dialog>
  );
}
