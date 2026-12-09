/** Pure helpers for the module screens (kept out of components so they are unit-tested). */
import type { Tone } from "@/components/ui/feedback";

export type MaterialStatus = "queued" | "processing" | "ready" | "failed";

export const ACCEPTED = [".pdf", ".docx", ".txt", ".md"];
export const MAX_FILE_BYTES = 20 * 1024 * 1024;

/** The chip for a file: what is honestly true about it right now. `busy` = still being read (poll). */
export function statusLabel(x: { kind: "file" | "url"; status?: MaterialStatus | string | null }): { label: string; tone: Tone; busy: boolean } {
  if (x.kind === "url") return { label: "Link", tone: "slate", busy: false };
  switch (x.status) {
    case "ready": return { label: "Ready", tone: "green", busy: false };
    case "failed": return { label: "Failed", tone: "red", busy: false };
    case "processing": return { label: "Reading…", tone: "blue", busy: true };
    default: return { label: "Waiting", tone: "slate", busy: true };
  }
}

/** Why a picked file cannot be uploaded, or null. Mirrors the server, which checks again (type sniffing, size). */
export function fileProblem(file: Pick<File, "name" | "size">): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED.some((e) => name.endsWith(e))) return `${file.name}: only PDF, DOCX, TXT and MD files can be added`;
  if (file.size === 0) return `${file.name} is empty`;
  if (file.size > MAX_FILE_BYTES) return `${file.name} is larger than 20 MB`;
  return null;
}

type CardModule = {
  files_ready?: number; files_total?: number; topics: string[]; skills?: { id: number; name: string }[];
  people_count?: number; question_counts: { active: number; draft: number; total: number };
};

/** The numbers on a module card, in display order. */
export function cardCounts(m: CardModule): { key: string; label: string; value: string }[] {
  return [
    { key: "files", label: "Files", value: `${m.files_ready ?? 0}/${m.files_total ?? 0}` },
    { key: "topics", label: "Topics", value: String(m.topics.length) },
    { key: "skills", label: "Skills", value: String(m.skills?.length ?? 0) },
    { key: "people", label: "People", value: String(m.people_count ?? 0) },
    { key: "questions", label: "Approved questions", value: String(m.question_counts.active) },
  ];
}

/** Where "Create assessment" goes: the Exam Studio builder, pre-filled for this module. */
export const createAssessmentHref = (moduleId: number) => `/admin/assess/create?template=module_completion&module_id=${moduleId}`;
export const modulePageHref = (moduleId: number) => `/admin/assess/modules/${moduleId}`;
