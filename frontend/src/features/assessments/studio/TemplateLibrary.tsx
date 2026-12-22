/** Template Library: System, Organization and My templates (plus Archived), with search, categories and every action. */
import { ArrowLeft, Archive, Building2, LibraryBig, Plus, ShieldCheck, User } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, Card, EmptyState } from "@/components/ui";
import { post } from "@/services/api-client";
import { useAuth } from "@/contexts/AuthContext";
import { cn } from "@/utils";
import { templatesKey, type Template } from "./api";
import { TemplateGrid } from "./Templates";

const TABS: { key: string; label: string; hint: string; icon: ReactNode; scope?: string; archived?: boolean }[] = [
  { key: "all", label: "All templates", hint: "Everything you can use", icon: <LibraryBig /> },
  { key: "system", label: "System", hint: "Shipped with TALVO — editable, never deleted", icon: <ShieldCheck />, scope: "system" },
  { key: "organization", label: "Organization", hint: "Shared with every exam manager", icon: <Building2 />, scope: "organization" },
  { key: "mine", label: "My templates", hint: "Only you can see these", icon: <User />, scope: "personal" },
  { key: "archived", label: "Archived", hint: "Retired templates you can restore", icon: <Archive />, archived: true },
];

export default function TemplateLibrary() {
  const { can } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [busy, setBusy] = useState(false);
  const tab = TABS.find((t) => t.key === params.get("tab")) ?? TABS[0];
  if (!can("assessments.manage")) return <Card><EmptyState title="You cannot manage exam templates" description="This needs the assessment management permission." /></Card>;

  async function newTemplate() {
    setBusy(true);
    try {
      const t = await post<Template>("/assessment-templates", { name: `New template ${new Date().toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`,
        copy_from: "custom", scope: tab.key === "mine" ? "personal" : "organization" });
      await qc.invalidateQueries({ queryKey: templatesKey });
      toast.success(`“${t.name}” created from Custom Assessment — open its menu and choose Customize to shape it.`);
      setParams({ tab: t.scope === "personal" ? "mine" : "organization" });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-7xl">
      <div className="mb-6 flex flex-wrap items-end gap-4 animate-fade-in">
        <div className="min-w-0 flex-1">
          <Link to="/admin/exams/assessments" className="mb-2 inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"><ArrowLeft className="h-3.5 w-3.5" /> Exam Studio</Link>
          <h1 className="font-display text-2xl font-semibold tracking-tight text-slate-900">Template library</h1>
          <p className="mt-1 text-sm text-slate-500">Reusable exam shapes. Editing a template never changes exams already created from it — each keeps its own copy, and every change is versioned.</p>
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" loading={busy} onClick={newTemplate}><Plus className="h-4 w-4" /> New template</Button>
          <Button onClick={() => nav("/admin/assess/create")}>Create exam</Button>
        </div>
      </div>
      <div className="mb-6 grid grid-cols-2 gap-2 md:grid-cols-5" role="tablist" aria-label="Template groups">
        {TABS.map((t) => (
          <button key={t.key} type="button" role="tab" aria-selected={tab.key === t.key} onClick={() => setParams(t.key === "all" ? {} : { tab: t.key })}
            className={cn("flex items-start gap-2.5 rounded-xl border p-3 text-left transition-all duration-200",
              tab.key === t.key ? "border-accent-500 bg-white shadow-raised ring-1 ring-accent-500" : "border-slate-200 bg-white/70 hover:bg-white")}>
            <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg [&>svg]:h-4 [&>svg]:w-4", tab.key === t.key ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-500")}>{t.icon}</span>
            <span className="min-w-0"><span className="block text-sm font-semibold text-slate-900">{t.label}</span><span className="hidden text-[11px] leading-tight text-slate-500 lg:block">{t.hint}</span></span>
          </button>
        ))}
      </div>
      <TemplateGrid key={tab.key} scope={tab.scope} showArchived={tab.archived} />
    </div>
  );
}
