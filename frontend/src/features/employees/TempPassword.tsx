/**
 * Temporary passwords, for administrators. `TempPasswordField` is the optional field in the add-person form;
 * `TempPasswordReveal` shows one with a copy button; `TempPasswordRows` are the two rows on a person's page: look up the
 * current temporary password (GET /employees/{id}/temp-password, audited, only until the person changes it) and set a
 * new one (POST /employees/{id}/temp-password). The person must choose their own password at first sign-in, and the
 * temporary one is e-mailed to them.
 */
import { useState } from "react";
import { Copy, Eye, KeyRound, Wand2 } from "lucide-react";
import { Button, Dialog, Field, Input } from "@/components/ui";
import { get, post } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { generateTempPassword, PASSWORD_HINT, passwordProblem } from "@/features/authentication/password";

export function TempPasswordField({ value, onChange, error }: { value: string; onChange: (v: string) => void; error?: string }) {
  return (
    <Field label="Temporary password (optional)" error={error}
      hint="They sign in with it straight away and must then choose their own. It is e-mailed to them.">
      <div className="flex gap-2">
        <Input value={value} autoComplete="off" spellCheck={false} className="font-mono" placeholder="Leave empty to send an invitation link"
          onChange={(e) => onChange(e.target.value)} />
        <Button type="button" variant="secondary" onClick={() => onChange(generateTempPassword())}><Wand2 className="h-4 w-4" /> Generate</Button>
      </div>
    </Field>
  );
}

export function TempPasswordReveal({ password, who }: { password: string; who?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => { try { await navigator.clipboard.writeText(password); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* clipboard blocked: the text is selectable */ } };
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status">
      <KeyRound className="h-4 w-4 shrink-0" />
      <span>{who ? `Temporary password for ${who}:` : "Temporary password:"}</span>
      <code className="select-all rounded bg-white/80 px-2 py-0.5 font-mono text-sm font-semibold">{password}</code>
      <Button type="button" size="sm" variant="secondary" onClick={copy}><Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy"}</Button>
    </div>
  );
}

export function TempPasswordRows({ uid, name, hasTemp, disabled }: { uid: number; name: string; hasTemp: boolean; disabled?: boolean }) {
  const [shown, setShown] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState("");
  const view = useAction(() => get<{ temp_password: string }>(`/employees/${uid}/temp-password`), {
    onSuccess: (r) => setShown(r.temp_password),
  });
  const save = useAction((p: string) => post(`/employees/${uid}/temp-password`, { temp_password: p }), {
    success: `Temporary password set for ${name} and e-mailed to them`,
    invalidate: [["employee", uid], ["employees"]],
    onSuccess: () => { setShown(pw); setOpen(false); setPw(""); },
  });
  const problem = pw ? passwordProblem(pw) : null;
  const close = () => { setOpen(false); setPw(""); };
  return (
    <>
      {(hasTemp || shown) && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-slate-500">{name} has not replaced their temporary password yet.</span>
            {!shown && <Button size="sm" variant="secondary" loading={view.isPending} onClick={() => view.mutate(undefined)}><Eye className="h-4 w-4" /> Show</Button>}
          </div>
          {shown && <TempPasswordReveal password={shown} />}
        </div>
      )}
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <span className="min-w-[140px] flex-1 text-xs text-slate-500">Give a temporary password. They must choose their own at next sign-in.</span>
        <Button size="sm" variant="secondary" disabled={disabled} onClick={() => setOpen(true)}>Set temporary password</Button>
      </div>
      {open && (
        <Dialog open onOpenChange={(o) => !o && close()} title="Set a temporary password"
          description={`${name} is signed out everywhere, can sign in with this password, and is asked to choose their own. It is e-mailed to them.`}
          footer={<><Button variant="secondary" onClick={close}>Cancel</Button>
            <Button disabled={!pw || !!problem} loading={save.isPending} onClick={() => save.mutate(pw)}>Set password</Button></>}>
          <Field label="Temporary password" error={problem ?? undefined} hint={PASSWORD_HINT}>
            <div className="flex gap-2">
              <Input value={pw} autoFocus autoComplete="off" spellCheck={false} className="font-mono" onChange={(e) => setPw(e.target.value)} />
              <Button type="button" variant="secondary" onClick={() => setPw(generateTempPassword())}><Wand2 className="h-4 w-4" /> Generate</Button>
            </div>
          </Field>
        </Dialog>
      )}
    </>
  );
}
