import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { Button, Card, CardHeader, Checkbox, EmptyState, ErrorBox, Field, Input, Loading, PageHeader } from "@/components/ui";
import { get, put } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { useAction } from "@/hooks/useApi";
import { setOrgTimezone } from "@/utils";

export default function Organization() {
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["organization"], queryFn: () => get("/organization") });

  return (
    <div>
      <PageHeader title="Organization" description="Organization profile, time zone and self-registration policy." />
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : q.data && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <ProfileCard org={q.data.organization} editable={can("org.manage")} />
          {q.data.settings ? <SettingsCard s={q.data.settings} editable={can("settings.manage")} />
            : <Card><EmptyState icon={<Lock />} title="Settings unavailable" description="You do not have permission to view organization settings." /></Card>}
        </div>
      )}
    </div>
  );
}

function ProfileCard({ org, editable }: { org: any; editable: boolean }) {
  const { refresh } = useAuth();
  const [name, setName] = useState(org?.name ?? "");
  const [tz, setTz] = useState(org?.timezone ?? "");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { setName(org?.name ?? ""); setTz(org?.timezone ?? ""); }, [org]);
  const zones = useMemo<string[]>(() => {
    try { return (Intl as any).supportedValuesOf?.("timeZone") ?? []; } catch { return []; }
  }, []);
  const save = useAction((b: any) => put("/organization", b), {
    success: "Organization updated", invalidate: [["organization"]],
    onSuccess: (r: any) => { setOrgTimezone(r?.timezone); refresh(); },
  });
  const submit = () => {
    if (!name.trim()) return setErr("Name is required");
    if (!tz.trim()) return setErr("Time zone is required");
    setErr(null);
    save.mutate({ name: name.trim(), timezone: tz.trim() });
  };
  return (
    <Card>
      <CardHeader title="Profile" description="All dates and times across TALVO display in this time zone." />
      <div className="space-y-4 p-5">
        <Field label="Organization name" error={err && !name.trim() ? err : undefined}>
          <Input value={name} onChange={(e) => setName(e.target.value)} disabled={!editable} />
        </Field>
        <Field label="Time zone" hint="IANA name, e.g. Asia/Kolkata or Europe/London" error={err && name.trim() ? err : undefined}>
          <Input list="tz-list" value={tz} onChange={(e) => setTz(e.target.value)} disabled={!editable} />
          <datalist id="tz-list">{zones.map((z) => <option key={z} value={z} />)}</datalist>
        </Field>
        {editable && <div className="flex justify-end"><Button onClick={submit} loading={save.isPending}>Save profile</Button></div>}
      </div>
    </Card>
  );
}

function SettingsCard({ s, editable }: { s: any; editable: boolean }) {
  const init = () => ({
    allow_self_registration: !!s.allow_self_registration,
    registration_code: s.registration_code ?? "",
    require_registration_code: !!s.require_registration_code,
    require_employee_id: !!s.require_employee_id,
    require_email_verification: !!s.require_email_verification,
    auto_approve_registrations: !!s.auto_approve_registrations,
    unique_papers_default: s.unique_papers_default !== false,
    evidence_retention_days: String(s.evidence_retention_days ?? ""),
    exam_reminder_minutes: (s.exam_reminder_minutes ?? []).join(", "),
  });
  const [f, setF] = useState(init);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setF(init()), [s]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (patch: Partial<ReturnType<typeof init>>) => setF((x) => ({ ...x, ...patch }));
  const save = useAction((b: any) => put("/organization/settings", b), { success: "Settings saved", invalidate: [["organization"]] });

  const submit = () => {
    const days = Number(f.evidence_retention_days);
    if (!Number.isInteger(days) || days < 1 || days > 3650) return setErr("Evidence retention must be a whole number of days between 1 and 3650");
    const parts = f.exam_reminder_minutes.split(",").map((x: string) => x.trim()).filter(Boolean);
    const mins = parts.map(Number);
    if (mins.some((m: number) => !Number.isInteger(m) || m <= 0)) return setErr("Reminder minutes must be positive whole numbers separated by commas");
    if (f.require_registration_code && !f.registration_code.trim()) return setErr("Enter a registration code or turn off the requirement");
    setErr(null);
    save.mutate({
      allow_self_registration: f.allow_self_registration,
      registration_code: f.registration_code.trim() || null,
      require_registration_code: f.require_registration_code,
      require_employee_id: f.require_employee_id,
      require_email_verification: f.require_email_verification,
      auto_approve_registrations: f.auto_approve_registrations,
      unique_papers_default: f.unique_papers_default,
      evidence_retention_days: days,
      exam_reminder_minutes: [...new Set<number>(mins)].sort((a, b) => b - a),
    });
  };
  const dis = !editable;
  return (
    <Card>
      <CardHeader title="Registration & examinations" description="How people join, how papers are made, and how long proctoring evidence is kept." />
      <div className="space-y-4 p-5">
        <div className="space-y-2.5">
          <Checkbox label="Allow employees to self-register" checked={f.allow_self_registration} disabled={dis} onChange={(v) => set({ allow_self_registration: v })} />
          <Checkbox label="Require a registration code" checked={f.require_registration_code} disabled={dis || !f.allow_self_registration} onChange={(v) => set({ require_registration_code: v })} />
          {f.require_registration_code && (
            <Field label="Registration code" className="pl-6">
              <Input value={f.registration_code} disabled={dis} onChange={(e) => set({ registration_code: e.target.value })} />
            </Field>
          )}
          <Checkbox label="Require an employee ID at registration" checked={f.require_employee_id} disabled={dis || !f.allow_self_registration} onChange={(v) => set({ require_employee_id: v })} />
          <Checkbox label="Require e-mail verification" checked={f.require_email_verification} disabled={dis || !f.allow_self_registration} onChange={(v) => set({ require_email_verification: v })} />
          <Checkbox label="Automatically approve verified registrations" checked={f.auto_approve_registrations} disabled={dis || !f.allow_self_registration} onChange={(v) => set({ auto_approve_registrations: v })} />
        </div>
        <div className="border-t border-slate-100 pt-4">
          <Checkbox label="Never give the same question to two people in one examination" checked={f.unique_papers_default} disabled={dis} onChange={(v) => set({ unique_papers_default: v })} />
          <p className="mt-1 pl-6 text-xs text-slate-500">The default for new examinations. Publishing stops when the bank has too few questions; the number of questions is never lowered on its own.</p>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <Field label="Evidence retention (days)" hint="Proctoring evidence older than this is purged">
            <Input type="number" min={1} max={3650} value={f.evidence_retention_days} disabled={dis} onChange={(e) => set({ evidence_retention_days: e.target.value })} />
          </Field>
          <Field label="Exam reminders (minutes before)" hint="Comma-separated, e.g. 1440, 60, 15">
            <Input value={f.exam_reminder_minutes} disabled={dis} onChange={(e) => set({ exam_reminder_minutes: e.target.value })} />
          </Field>
        </div>
        {err && <ErrorBox error={err} />}
        {editable && <div className="flex justify-end"><Button onClick={submit} loading={save.isPending}>Save settings</Button></div>}
      </div>
    </Card>
  );
}
