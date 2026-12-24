import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { Button, ErrorBox, Field, Loading, Select } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { Logo } from "@/components/shared/Logo";
import { TopicChooser } from "@/features/expertise/Expertise";
import { detailsFor, detailsOf, levelsFor, levelsOf, type Details, type Levels, type Topic } from "@/features/expertise/topics";

type State = {
  required: boolean; missing: string[]; department_id: number | null; designation_id: number | null;
  topics: Topic[]; departments: { id: number; name: string }[]; designations: { id: number; name: string }[];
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
  const [levels, setLevels] = useState<Levels>({});
  const [details, setDetails] = useState<Details>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!q.data) return;
    setDept(q.data.department_id ? String(q.data.department_id) : "");
    setDesig(q.data.designation_id ? String(q.data.designation_id) : "");
    setTopics(q.data.topics.map((t) => t.name));
    setLevels(levelsOf(q.data.topics));
    setDetails(detailsOf(q.data.topics));
    if (!q.data.required) void refresh();  // already complete (for example finished in another tab)
  }, [q.data, refresh]);

  const need = (k: string) => q.data?.missing.includes(k) ?? false;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const er: Record<string, string> = {};
    if (need("department") && !dept) er.dept = "Choose your department";
    if (need("designation") && !desig) er.desig = "Choose your designation";
    if (!topics.length) er.topics = "Choose at least one skill you work with";
    setErrors(er);
    if (Object.keys(er).length) return;
    setBusy(true);
    setError(null);
    try {
      await post("/me/onboarding", { department_id: dept ? Number(dept) : null, designation_id: desig ? Number(desig) : null, topics, levels: levelsFor(topics, levels), details: detailsFor(topics, details) });
      await refresh();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const fixed = q.data && !need("department") && !need("designation");
  const named = (list: { id: number; name: string }[], id: number | null) => list.find((x) => x.id === id)?.name;

  return (
    <div className="min-h-screen px-4 py-8 sm:py-12">
      <div className="mx-auto max-w-3xl">
        <div className="mb-6 flex items-center justify-between gap-4">
          <Logo tone="light" />
          <button type="button" onClick={() => logout()} className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"><LogOut aria-hidden className="h-4 w-4" /> Sign out</button>
        </div>
        <main className="card p-6 sm:p-8">
          <h1 className="text-slate-900">What do you work with{me ? `, ${me.user.full_name.split(" ")[0]}` : ""}?</h1>
          <p className="mt-1.5 text-sm text-slate-600">Choose your skills so your assessments fit your job. It takes a minute, and you can change them later under My Skills.</p>
          {q.isLoading ? <Loading /> : q.error ? <div className="mt-6"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : q.data && (
            <form onSubmit={submit} className="mt-6 space-y-6" noValidate>
              {fixed ? (q.data.department_id || q.data.designation_id) && (
                <p className="rounded-control bg-slate-50 px-3 py-2 text-sm text-slate-700">{[named(q.data.designations, q.data.designation_id), named(q.data.departments, q.data.department_id)].filter(Boolean).join(", ")}</p>
              ) : (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Department" error={errors.dept}>
                    <Select value={dept} onChange={(e) => setDept(e.target.value)} disabled={!need("department")} aria-label="Department">
                      <option value="">Choose your department</option>
                      {q.data.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                    </Select>
                  </Field>
                  <Field label="Designation" error={errors.desig}>
                    <Select value={desig} onChange={(e) => setDesig(e.target.value)} disabled={!need("designation")} aria-label="Designation">
                      <option value="">Choose your designation</option>
                      {q.data.designations.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
                    </Select>
                  </Field>
                </div>
              )}
              <TopicChooser selected={topics} onChange={setTopics} levels={levels} onLevels={setLevels} details={details} onDetails={setDetails} role={{ department_id: dept || undefined, designation_id: desig || undefined }} />
              {errors.topics && <p role="alert" className="text-sm font-medium text-red-600">{errors.topics}</p>}
              {error ? <ErrorBox error={error} /> : null}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-5">
                <p className="text-xs text-slate-500">{topics.length ? `${topics.length} selected. Level, years and notes are optional.` : "Choose at least one skill."}</p>
                <Button type="submit" loading={busy}>Save and continue</Button>
              </div>
            </form>
          )}
        </main>
      </div>
    </div>
  );
}
