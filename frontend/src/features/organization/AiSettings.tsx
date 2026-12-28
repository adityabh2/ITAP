/** The Gemini API key: entered, replaced, tried and removed here. The server never sends a saved key back. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, TriangleAlert } from "lucide-react";
import { Badge, Button, Card, CardHeader, ConfirmButton, ErrorBox, Field, Input, KeyValue, Loading, PageHeader, Table, TBody, Td, Th, THead } from "@/components/ui";
import { del, get, post, put } from "@/services/api-client";
import { useAction } from "@/hooks/useApi";
import { fmtDateTime } from "@/utils";

type Check = { ok: boolean; message: string };
type AiState = { provider: "gemini" | "anthropic" | null; model: string | null; saved: boolean; ending: string | null; saved_at: string | null; saved_by: string | null; server_key: boolean; default_model: string; check?: Check };
const NAMES = { gemini: "Google Gemini", anthropic: "Anthropic Claude" } as const;

export default function AiSettings() {
  const q = useQuery({ queryKey: ["ai-settings"], queryFn: () => get<AiState>("/ai/settings") });
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [result, setResult] = useState<Check | null>(null);
  const s = q.data;
  useEffect(() => { if (s) setModel(s.saved && s.model !== s.default_model ? s.model ?? "" : ""); }, [s]);
  const invalidate = [["ai-settings"], ["ai-usage"]];
  const save = useAction((b: { key: string | null; model: string | null }) => put<AiState>("/ai/settings", b), {
    success: "Saved. It is used from now on", invalidate, onSuccess: (r: AiState) => { setKey(""); setResult(r.check ?? null); } });
  const test = useAction(() => post<Check>("/ai/settings/test"), { onSuccess: setResult });
  const remove = useAction(() => del("/ai/settings"), { success: "The key was removed", invalidate, onSuccess: () => { setResult(null); setModel(""); } });
  if (q.isLoading) return <Loading />;
  if (q.error || !s) return <ErrorBox error={q.error} onRetry={() => q.refetch()} />;
  const modelNow = s.saved && s.model !== s.default_model ? s.model ?? "" : "";
  const nothing = !key.trim() && (!s.saved || model.trim() === modelNow);
  return (
    <div>
      <PageHeader title="AI Settings" description="AI reads resumes and drafts questions. Everything else works without it." />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Gemini API key" description={s.saved ? "Enter a new key to replace the one in use." : "Enter your key from Google AI Studio."} />
          <form className="space-y-4 p-5" onSubmit={(e) => { e.preventDefault(); if (!nothing) { setResult(null); save.mutate({ key: key.trim() || null, model: model.trim() || null }); } }}>
            <Field label={s.saved ? "New API key" : "API key"} hint={s.saved ? `A key ending in ${s.ending} is saved. Leave this empty to keep it.` : "It is stored encrypted and never shown again."}>
              <Input type="password" value={key} onChange={(e) => setKey(e.target.value)} autoComplete="new-password" spellCheck={false} placeholder={s.saved ? `••••••••${s.ending}` : ""} />
            </Field>
            <Field label="Model (optional)" hint={`Empty: ${s.default_model}`}><Input value={model} onChange={(e) => setModel(e.target.value)} autoComplete="off" spellCheck={false} placeholder={s.default_model} /></Field>
            {result && <p role="status" className={`flex items-start gap-2 rounded-control border px-4 py-3 text-sm ${result.ok ? "border-teal-200 bg-teal-50 text-teal-900" : "border-amber-200 bg-amber-50 text-amber-900"}`}>
              {result.ok ? <CheckCircle2 aria-hidden className="mt-0.5 h-4 w-4 shrink-0" /> : <TriangleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />}{result.message}</p>}
            <ErrorBox error={save.error} />
            <div className="flex flex-wrap justify-end gap-2">
              {s.saved && <ConfirmButton size="md" variant="danger" title="Remove this key?" confirmLabel="Remove" onConfirm={() => remove.mutateAsync(undefined).catch(() => undefined)}
                message={s.server_key ? "TALVO goes back to the key set on the server." : "AI is off until you enter another key. Resumes are then read without it, and questions come from templates."}>Remove key</ConfirmButton>}
              {s.provider === "gemini" && <Button type="button" variant="secondary" loading={test.isPending} onClick={() => { setResult(null); test.mutate(undefined); }}>Test key in use</Button>}
              <Button type="submit" disabled={nothing} loading={save.isPending}>{s.saved ? "Replace" : "Save key"}</Button>
            </div>
          </form>
        </Card>
        <Card>
          <CardHeader title="In use now" actions={<Badge tone={s.provider ? "green" : "slate"}>{s.provider ? "On" : "Off"}</Badge>} />
          <div className="p-5"><KeyValue items={[
            ["AI", s.provider ? NAMES[s.provider] : "None"], ["Model", s.model ?? "—"],
            ["Key", s.saved ? `Saved here, ends in ${s.ending}` : s.server_key ? "Set on the server" : "None"],
            ...(s.saved ? [["Saved", `${fmtDateTime(s.saved_at)}${s.saved_by ? ` by ${s.saved_by}` : ""}`] as [string, string]] : []),
          ]} /></div>
        </Card>
        <AiUsage />
      </div>
    </div>
  );
}

type Usage = { days: number; last: { at: string; purpose: string; ok: boolean; error: string | null } | null; last_error: { at: string; purpose: string; error: string | null } | null;
  purposes: { purpose: string; label: string; calls: number; failed: number; average_ms: number | null; tokens: number }[] };

/** What the AI was really asked and whether it answered. */
function AiUsage() {
  const q = useQuery({ queryKey: ["ai-usage"], queryFn: () => get<Usage>("/ai/usage"), refetchInterval: 60_000 });
  const u = q.data;
  return (
    <Card className="lg:col-span-3">
      <CardHeader title="Use and errors" description={u ? `Real requests in the last ${u.days} days. What was sent is never stored.` : undefined}
        actions={u?.last && <Badge tone={u.last.ok ? "green" : "red"}>{u.last.ok ? "Last request worked" : "Last request failed"}</Badge>} />
      {q.error ? <div className="p-5"><ErrorBox error={q.error} onRetry={() => q.refetch()} /></div> : !u ? <Loading /> : !u.last ? <p className="px-5 py-5 text-sm text-slate-600">No request has been made yet, so it is not known whether the AI works. Save a key, then draft a question or upload a resume.</p> : <>
        <Table><THead><Th>For</Th><Th className="text-right">Requests</Th><Th className="text-right">Failed</Th><Th className="text-right">Average time</Th><Th className="text-right">Tokens</Th></THead>
          <TBody>{u.purposes.map((p) => <tr key={p.purpose}><Td className="font-medium text-slate-900">{p.label}</Td><Td className="text-right tabular-nums">{p.calls}</Td>
            <Td className={`text-right tabular-nums ${p.failed ? "font-semibold text-red-700" : ""}`}>{p.failed}</Td><Td className="text-right tabular-nums">{p.average_ms == null ? "—" : `${(p.average_ms / 1000).toFixed(1)} s`}</Td><Td className="text-right tabular-nums">{p.tokens.toLocaleString()}</Td></tr>)}</TBody></Table>
        {u.last_error && <p className="px-5 py-4 text-sm text-slate-600">Last error: {u.last_error.error} while {u.last_error.purpose.toLowerCase()}, {fmtDateTime(u.last_error.at)}. TALVO carried on without AI.</p>}
      </>}
    </Card>
  );
}
