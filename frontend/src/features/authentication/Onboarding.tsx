import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { Button, ErrorBox, Field, Loading, Select } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import AuthShell from "@/features/authentication/AuthShell";
import { TopicChip, TopicChooser } from "@/features/expertise/Expertise";

type State = {
  required: boolean; missing: string[]; department_id: number | null; designation_id: number | null;
  topics: { name: string }[]; departments: { id: number; name: string }[]; designations: { id: number; name: string }[];
};

/**
 * Shown in place of the application after sign-in while the employee's profile has no department, designation or
 * topics (`me.onboarding_required`). It cannot be skipped; signing out is always possible. What an administrator
 * already set is shown but not changed here. Saving opens the application and the form does not come back unless the
 * profile becomes incomplete again.
 */
export default function Onboarding() {
  const { me, refresh, logout } = useAuth();
  const q = useQuery({ queryKey: ["me-onboarding"], queryFn: () => get<State>("/me/onboarding") });
  const [dept, setDept] = useState("");
  const [desig, setDesig] = useState("");
  const [topics, setTopics] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!q.data) return;
    setDept(q.data.department_id ? String(q.data.department_id) : "");
    setDesig(q.data.designation_id ? String(q.data.designation_id) : "");
    setTopics(q.data.topics.map((t) => t.name));
    if (!q.data.required) void refresh();  // already complete (for example finished in another tab)
  }, [q.data, refresh]);

  const need = (k: string) => q.data?.missing.includes(k) ?? false;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const er: Record<string, string> = {};
    if (need("department") && !dept) er.dept = "Choose your department";
    if (need("designation") && !desig) er.desig = "Choose your designation";
    if (!topics.length) er.topics = "Add at least one topic you work with";
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    setError(null);
    try {
      await post("/me/onboarding", { department_id: dept ? Number(dept) : null, designation_id: desig ? Number(desig) : null, topics });
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Tell us what you work on"
      subtitle="Add your designation and the technologies or skills you work with. TALVO will use this information to prepare relevant assessments for you."
      footer={<button type="button" onClick={() => logout()} className="inline-flex items-center gap-1.5 font-medium text-accent-700 hover:underline"><LogOut className="h-3.5 w-3.5" /> Sign out{me ? ` (${me.user.email})` : ""}</button>}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} onRetry={() => q.refetch()} /> : q.data && (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {(need("department") || q.data.department_id) && (
            <Field label="Department" error={errors.dept}>
              <Select value={dept} onChange={(e) => setDept(e.target.value)} disabled={!need("department")} aria-label="Department">
                <option value="">Choose your department</option>
                {q.data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
          )}
          {(need("designation") || q.data.designation_id) && (
            <Field label="Designation" error={errors.desig}>
              <Select value={desig} onChange={(e) => setDesig(e.target.value)} disabled={!need("designation")} aria-label="Designation">
                <option value="">Choose your designation</option>
                {q.data.designations.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            </Field>
          )}
          <div>
            <div className="label">What you work with</div>
            {topics.length > 0 && (
              <div className="mb-2 flex flex-wrap gap-1.5">
                {topics.map((t) => <TopicChip key={t} name={t} onRemove={() => setTopics(topics.filter((x) => x !== t))} />)}
              </div>
            )}
            <div className="max-h-64 overflow-y-auto rounded-xl border border-slate-200 p-3">
              <TopicChooser selected={topics} onChange={setTopics} />
            </div>
            {errors.topics && <p className="mt-1 text-xs font-medium text-red-600">{errors.topics}</p>}
          </div>
          {error ? <ErrorBox error={error} /> : null}
          <Button type="submit" className="w-full" loading={busy}>Save and continue</Button>
        </form>
      )}
    </AuthShell>
  );
}
