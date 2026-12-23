/** The Create Exam flow: five steps on the standard examination template. */
export const STEPS = [
  { title: "Information", hint: "Name, type and what it covers" },
  { title: "Audience", hint: "Departments, designations or people" },
  { title: "Questions & settings", hint: "Mix, coverage and types" },
  { title: "Schedule", hint: "When it opens, and reminders" },
  { title: "Review & publish", hint: "Check everything, then release" },
] as const;
export const LAST_STEP = STEPS.length - 1;

export type Errors = Partial<Record<"name" | "skills" | "people" | "pool" | "opens" | "closes" | "until", string>>;

/** The first step that still has a problem (the review step when there is none). */
export function stepForErrors(e: Errors): number {
  if (e.name || e.skills) return 0;
  if (e.people) return 1;
  if (e.pool) return 2;
  if (e.opens || e.closes || e.until) return 3;
  return LAST_STEP;
}

/** Drafts saved by the earlier three-step builder (basics, questions, schedule) reopen on the matching step. */
export const fromThreeSteps = (step: number) => [0, 2, 3][step] ?? 0;
