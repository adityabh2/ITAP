/** The in-app module reader's data and pure helpers. Progress moves only when a section's end is reached. */
import { get, post } from "@/services/api-client";

export type ReaderSection = { index: number; heading: string | null; topic: string | null; text: string; reached: boolean };
export type ReaderMaterial = { id: number; title: string; filename?: string | null; sections: ReaderSection[] };
export type ProgressSummary = {
  percent: number; topics_done: number; topics_total: number; materials_done: number; materials_total: number;
  passed?: boolean; status?: string; assessment?: { attempt_id: number; percent: number; passed: boolean; at: string } | null;
};
export type Reader = {
  module: { id: number; name: string; description: string | null; objectives_list: string[] };
  topics: { name: string; completed_at: string | null; sections: { material_id: number; index: number }[] }[];
  materials: ReaderMaterial[];
  links: { id: number; title: string; url: string }[];
  progress: ProgressSummary & { status: string };
};
export type HistoryRow = { month: string; learning_percent: number; best_score: number | null; passed: boolean };

export const readerApi = {
  get: (mid: number) => get<Reader>(`/my/learning/${mid}/reader`),
  reached: (mid: number, material_id: number, index: number) =>
    post<ProgressSummary & { status: string }>(`/my/learning/${mid}/sections/reached`, { material_id, index }),
  completeTopic: (mid: number, topic: string) => post<ProgressSummary>(`/my/learning/${mid}/topics/complete`, { topic }),
  history: (mid: number) => get<HistoryRow[]>(`/my/learning/${mid}/history`),
};

/** Where to continue reading: the first section not reached yet, in file order. */
export function nextUnreached(materials: { id: number; sections: { index: number; reached: boolean }[] }[]): { material_id: number; index: number } | null {
  for (const m of materials) {
    const s = m.sections.find((x) => !x.reached);
    if (s) return { material_id: m.id, index: s.index };
  }
  return null;
}

/** "50% · 1 of 2 topics read" — the number and what it is made of. */
export function percentLabel(p: ProgressSummary): string {
  const made = p.topics_total ? `${p.topics_done} of ${p.topics_total} topics read`
    : p.materials_total ? `${p.materials_done} of ${p.materials_total} files read` : "nothing to read yet";
  return p.passed ? `Passed · ${p.percent}% read` : `${p.percent}% · ${made}`;
}

/** Run async tasks strictly one after another (section reports must not race each other on the server). */
export function serialQueue() {
  let tail: Promise<unknown> = Promise.resolve();
  return <T>(task: () => Promise<T>): Promise<T> => {
    const run = tail.then(task, task);
    tail = run.catch(() => undefined);
    return run;
  };
}
