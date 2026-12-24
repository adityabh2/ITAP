/**
 * Candidate sign-in details. The server keeps only a hash, and shows a password here only when no mail server is
 * set up: once, after creating an assessment or giving one candidate a new sign-in.
 */
import { Copy, Download } from "lucide-react";
import { toast } from "sonner";
import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import { type Campaign } from "@/components/shared/CampaignProgress";
import { InlineError } from "@/components/shared/organization";
import { useAction } from "@/hooks/useApi";
import { post } from "@/services/api-client";
import { downloadCsv } from "@/components/dashboard/csv";
import { fmtDateTime } from "@/utils";
import { ACCESS_LABELS, accessTone, credentialText, type Credential } from "./model";

export function AccessBadge({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-xs text-slate-400">—</span>;
  return <Badge tone={accessTone(status)}>{ACCESS_LABELS[status] ?? status}</Badge>;
}

function copy(text: string, what: string) {
  if (!navigator.clipboard) { toast.error("Copying is not available in this browser. Select the text instead."); return; }
  navigator.clipboard.writeText(text).then(() => toast.success(`${what} copied`)).catch(() => toast.error("Could not copy. Select the text instead."));
}

export function CredentialList({ items }: { items: Credential[] }) {
  const link = items[0]?.method === "link";
  return (
    <div>
      <div className="overflow-x-auto rounded-xl border border-slate-200">
        <table className="w-full text-sm">
          <thead><tr className="bg-slate-50 text-left text-xs text-slate-500">
            <th scope="col" className="px-3 py-2 font-medium">Candidate</th>
            <th scope="col" className="px-3 py-2 font-medium">{link ? "Personal link" : items[0]?.method === "code" ? "Access code" : "One-time password"}</th><th scope="col" className="px-3 py-2"><span className="sr-only">Copy</span></th></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {items.map((c) => (
              <tr key={c.username}>
                <td className="px-3 py-2"><div className="font-medium text-slate-900">{c.candidate}</div><div className="text-xs text-slate-500">{c.email}</div></td>
                <td className="max-w-[22rem] select-all break-all px-3 py-2 font-mono text-[13px] text-slate-900">{link ? c.login_url : c.password}</td>
                <td className="px-3 py-2 text-right"><Button size="sm" variant="ghost" aria-label={`Copy the sign-in details of ${c.candidate}`}
                  onClick={() => copy(credentialText(c), "Sign-in details")}><Copy className="h-3.5 w-3.5" /> Copy</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        {items.length > 1 && (
          <Button size="sm" variant="secondary" onClick={() => downloadCsv("candidate-sign-in-details", items.map((c) => ({
            Candidate: c.candidate, "E-mail": c.email, ...(link ? {} : { "One-time password or code": c.password }), [link ? "Personal link" : "Sign in at"]: c.login_url, "Works until": fmtDateTime(c.expires_at ?? c.closes_at) })))}>
            <Download className="h-3.5 w-3.5" /> Download all
          </Button>
        )}
        <p className="text-xs text-slate-500">{!link && <>They sign in at {items[0]?.login_url} with their e-mail address. </>}Each works once, until {fmtDateTime(items[0]?.expires_at ?? items[0]?.closes_at)}. Send each person only their own.</p>
      </div>
    </div>
  );
}

/** For a large assessment that could not be e-mailed: hand the sign-in details over once, after which they are gone. */
export function CollectCredentials({ campaign: c }: { campaign: Campaign }) {
  const [items, setItems] = useState<Credential[] | null>(null);
  const take = useAction(() => post<{ credentials: Credential[] }>(`/campaigns/${c.id}/credentials`), {
    invalidate: [["campaigns"], ["campaign", c.id]], onSuccess: (r: { credentials: Credential[] }) => setItems(r.credentials) });
  if (items) return <CredentialList items={items} />;
  if (c.status !== "done" || !c.details_waiting) return null;
  return (
    <div className="rounded-control border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <p>E-mail delivery is not set up, so nothing was sent. The sign-in details can be shown once; download them and pass them on. They are deleted after a day.</p>
      <Button className="mt-2" size="sm" loading={take.isPending} onClick={() => take.mutate(undefined)}>Show the sign-in details</Button>
      <InlineError error={take.error} />
    </div>
  );
}
