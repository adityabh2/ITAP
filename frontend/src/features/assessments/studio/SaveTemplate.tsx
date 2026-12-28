/** Keep a configured examination as a reusable template: its settings and skills, never its people or dates. */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button, Dialog, ErrorBox, Field, Input, Select } from "@/components/ui";
import { post } from "@/services/api-client";
import { cfgBody, templatesKey, type Cfg, type Template } from "./api";

export function SaveTemplateDialog({ name: start, cfg, skillIds, kind, from, onClose }: { name: string; cfg: Cfg; skillIds: number[]; kind?: string; from: Pick<Template, "key" | "name">; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(start);
  const [scope, setScope] = useState<"organization" | "personal">("organization");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function save() {
    setBusy(true); setError(null);
    try {
      const t = await post<Template>("/assessment-templates", { ...cfgBody({ ...cfg, skill_ids: skillIds }), kind, name: name.trim(), scope, copy_from: from.key, description: `Based on “${from.name}”.` });
      toast.success(`Template “${t.name}” is saved`);
      await qc.invalidateQueries({ queryKey: templatesKey });
      onClose();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose(); }} title="Save as a template" description="Keeps the settings and skills. People and dates are chosen again each time, and this examination is not created by saving."
      footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={!name.trim()} onClick={save}>Save template</Button></>}>
      <div className="space-y-4">
        <Field label="Template name"><Input autoFocus maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Who can use it"><Select value={scope} onChange={(e) => setScope(e.target.value as typeof scope)}>
          <option value="organization">Everyone who manages examinations</option><option value="personal">Only me</option></Select></Field>
        <ErrorBox error={error} />
      </div>
    </Dialog>
  );
}
