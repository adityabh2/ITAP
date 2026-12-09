/**
 * The EFFECTIVE proctoring policy, as the backend applies it (backend/app/modules/proctoring/service.py,
 * `_policy_action`): a configured "submit" step only submits the attempt when the assessment's
 * `security.auto_submit` is true. When it is false the step is applied as a final warning and the attempt is flagged
 * for human review; nothing is submitted automatically.
 *
 * `autoSubmit` is tri-state because older servers do not send the flag with the briefing:
 *   true  -> "submit" really submits
 *   false -> "submit" is a final warning, flagged for review
 *   undefined -> not told; never promise either outcome
 */
export type AutoSubmit = boolean | undefined;

const WARNING_ACTIONS = new Set(["warn", "final_warn"]);
const FLAGGED = "Final warning (flagged for review)";

/** Read the flag from wherever the server put it (`security.auto_submit`, or top-level `auto_submit`). */
export function readAutoSubmit(source: { security?: { auto_submit?: unknown } | null; auto_submit?: unknown } | null | undefined): AutoSubmit {
  const v = source?.security?.auto_submit ?? source?.auto_submit;
  return typeof v === "boolean" ? v : undefined;
}

/** Human label of one configured step under the effective policy. */
export function stepLabel(step: string, autoSubmit: AutoSubmit): string {
  switch (step) {
    case "log": case "logged": return "Logged";
    case "warn": return "Warning";
    case "final_warn": return "Final warning";
    case "submit": return autoSubmit === true ? "Submit" : autoSubmit === false ? FLAGGED : "Final warning or automatic submission, as set for this assessment";
    default: return step.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  }
}

/** "Warning → Final warning → Submit", or "… → Final warning (flagged for review)" when auto-submit is off. */
export function policySentence(steps: string[] | null | undefined, autoSubmit: AutoSubmit): string {
  // The strictest rule, said plainly: the very first occurrence ends the exam.
  if (autoSubmit === true && steps?.[0] === "submit") return "the first time ends your exam immediately and submits your saved answers";
  const labels = (steps ?? []).map((s) => stepLabel(s, autoSubmit));
  // Without auto-submit a trailing "final_warn, submit" is two final warnings in a row: say it once.
  if (autoSubmit === false) {
    const last = (steps ?? []).lastIndexOf("submit");
    if (last > 0 && steps![last - 1] === "final_warn") labels.splice(last - 1, 1);
  }
  return labels.join(" → ");
}

/** The step the server applies at the n-th occurrence (the last step repeats). */
const stepAt = (steps: string[], n: number) => (steps.length ? steps[Math.min(Math.max(n, 1), steps.length) - 1] : undefined);

/**
 * Title and body of the in-exam warning dialog for a "warn" / "final_warn" action returned by the server.
 * "Warning n of N" counts the steps that are warnings under the effective policy.
 */
export function warningCopy({ action, occurrence, steps, autoSubmit, eventLabel }: {
  action: string; occurrence?: number | null; steps: string[] | null | undefined; autoSubmit: AutoSubmit; eventLabel: string;
}): { title: string; body: string } {
  const all = steps ?? [];
  const n = Math.max(1, occurrence ?? 1);
  // The server answering "final_warn" where the policy says "submit" proves auto-submit is off.
  const auto: AutoSubmit = autoSubmit ?? (action === "final_warn" && stepAt(all, n) === "submit" ? false : undefined);
  const total = all.filter((s) => WARNING_ACTIONS.has(s) || (s === "submit" && auto === false)).length;
  const counted = total > 0 && !(auto === undefined && all.includes("submit") && n > total);
  const title = `${action === "final_warn" ? "Final warning" : "Warning"}${counted ? ` ${Math.min(n, total)} of ${total}` : ""}`;
  let body = `${eventLabel} was recorded.`;
  if (all.length) body += ` Policy for this assessment: ${policySentence(all, auto)}.`;
  const next = stepAt(all, n + 1);
  if (next === "submit" && auto === true) body += " The next occurrence submits your examination automatically.";
  else if (next === "submit" && auto === undefined) body += " A further occurrence may submit your examination automatically.";
  else if (action === "final_warn") body += " This attempt is flagged for review by a person; further occurrences are recorded.";
  return { title, body };
}
