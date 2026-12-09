/** Assessment kinds and the derived lifecycle state (computed by the backend; spec §6). */
import { Badge, type Tone } from "@/components/ui";

/** Every assessment type the backend accepts (one_time kept for existing data). */
export const ASSESSMENT_KINDS = [
  "daily", "weekly", "monthly", "technical", "department", "individual", "onboarding", "skill", "training", "custom", "one_time",
];

export const LIFECYCLE: Record<string, { label: string; tone: Tone; help: string }> = {
  draft: { label: "Draft", tone: "slate", help: "Being prepared; not published." },
  validation: { label: "Needs attention", tone: "amber", help: "The question pool or unique-paper capacity check is failing." },
  scheduled: { label: "Scheduled", tone: "blue", help: "Sessions exist but are not yet visible to employees." },
  published: { label: "Published", tone: "teal", help: "Visible to employees; not open yet." },
  active: { label: "Active", tone: "green", help: "A session is open now." },
  completed: { label: "Completed", tone: "slate", help: "All sessions have closed." },
  cancelled: { label: "Cancelled", tone: "slate", help: "Cancelled before opening." },
  archived: { label: "Archived", tone: "slate", help: "Archived; kept for history." },
};

export function LifecycleBadge({ state }: { state?: string | null }) {
  if (!state) return <span className="text-slate-400">—</span>;
  const l = LIFECYCLE[state] ?? { label: state, tone: "slate" as Tone, help: "" };
  return (
    <span title={l.help}>
      <Badge tone={l.tone} className="gap-1.5"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current opacity-70" />{l.label}</Badge>
    </span>
  );
}
