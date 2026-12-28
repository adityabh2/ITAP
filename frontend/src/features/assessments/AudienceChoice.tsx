/** Who takes it: everyone, whole departments or designations, or people by name. One kind at a time. */
import { ChoiceCard, ChoiceGroup, Field } from "@/components/ui";
import { MultiPicker } from "@/components/shared/assessment";
import { useDepartments, useDesignations, useExamCandidates } from "@/hooks/useApi";
import type { AudiencePick, Who } from "./quick";

const WHO: { key: Who; label: string }[] = [{ key: "all", label: "Everyone" }, { key: "department", label: "Departments" }, { key: "designation", label: "Designations" }, { key: "people", label: "Chosen people" }];

/** `later` adds a card for not choosing anybody yet. */
export function AudienceChoice({ value, onChange, later }: { value: AudiencePick; onChange: (p: Partial<AudiencePick>) => void; later?: { selected: boolean; onSelect: () => void } }) {
  const depts = useDepartments(), desigs = useDesignations(), people = useExamCandidates();
  const who = later?.selected ? null : value.who;
  return (
    <div className="space-y-6">
      <ChoiceGroup label="Who takes it" className={later ? "grid grid-cols-2 gap-2 sm:grid-cols-3" : "grid grid-cols-2 gap-2 sm:grid-cols-4"}>
        {later && <ChoiceCard title="Choose each time" selected={later.selected} onClick={later.onSelect} />}
        {WHO.map((w) => <ChoiceCard key={w.key} title={w.label} selected={who === w.key} onClick={() => onChange({ who: w.key })} />)}
      </ChoiceGroup>
      {who === "department" && <Field label="Departments"><MultiPicker loading={depts.isLoading} error={depts.error} items={depts.data} value={value.department_ids} onChange={(v) => onChange({ department_ids: v })} getLabel={(x: any) => x.name} placeholder="Search departments…" /></Field>}
      {who === "designation" && <Field label="Designations"><MultiPicker loading={desigs.isLoading} error={desigs.error} items={desigs.data} value={value.designation_ids} onChange={(v) => onChange({ designation_ids: v })} getLabel={(x: any) => x.name} placeholder="Search designations…" /></Field>}
      {who === "people" && <Field label="People"><MultiPicker loading={people.isLoading} error={people.error} items={people.data} value={value.user_ids} onChange={(v) => onChange({ user_ids: v })} getLabel={(u) => u.full_name} getSub={(u) => u.email} placeholder="Search employees…" /></Field>}
    </div>
  );
}
