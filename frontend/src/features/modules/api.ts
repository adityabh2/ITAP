/** API calls and types for learning modules: materials, assignments, learners, generation and draft review. */
import { auth, ApiError, del, download, get, post, put, qs } from "@/services/api-client";

export type TopicNode = { name: string; subtopics: string[] };

export type Material = {
  id: number; module_id: number; kind: "file" | "url"; title: string; url?: string | null; filename?: string | null;
  content_type?: string | null; size_bytes?: number | null; text_chars: number; has_text: boolean; created_at?: string | null;
  /** queued → processing → ready | failed (with `error`). Links are always ready. */
  status?: "queued" | "processing" | "ready" | "failed"; error?: string | null; heading_count?: number; section_count?: number;
  /** First 600 characters of what was read from the file ("" until ready). */
  preview?: string; processed_at?: string | null;
};

export type TopicSuggestion = { text: string; from: string[] };
export type AssignPreview = { people: number; new_people: number };
export type ModuleProgress = {
  module_id: number;
  people: { user_id: number; name: string; department: string | null; learning_percent: number; topics_done: number; topics_total: number; last_score: number | null; passed: boolean }[];
  departments: { department: string; people: number; avg_learning: number; pass_rate: number }[];
};
export type ModuleAssessment = { id: number; name: string; status: string; mode: string; created_at: string | null };

export type Assignment = {
  id: number; module_id: number; target_type: "department" | "designation" | "user"; target_id: number;
  target_name: string | null; people: number; due_date: string | null; created_at: string | null; removed_at?: string | null;
};

export type Progress = {
  status: "not_started" | "in_progress" | "completed"; percent: number | null; note: string | null; started_at: string | null;
  completed_at: string | null; verified_at: string | null; verified_by_name: string | null;
};

export type Learner = Progress & {
  user_id: number; full_name: string; department: string | null; via: string[]; due_date: string | null; overdue?: boolean;
  can_verify: boolean; last_accessed_at?: string | null; materials_viewed?: number; materials_total?: number;
};

export type LearnerSummary = { learners: number; completed: number; verified: number; in_progress: number; not_started: number; completion_pct: number };

/** Paged learners: `summary` always covers the whole audience; `items` (== `learners`) is the current page. */
export type LearnersOverview = {
  module_id: number; learners: Learner[]; summary: LearnerSummary;
  items: Learner[]; total: number; page: number; page_size: number; total_pages: number;
};

export type Paged<T> = { items: T[]; total: number; page: number; page_size: number; total_pages: number };
type Params = Record<string, string | number | null | undefined>;

export type GenerateBody = {
  count: number; difficulty_mix?: { easy: number; medium: number; hard: number }; publish?: boolean;
  module_id?: number; skill_id?: number | null; department_id?: number | null; designation_id?: number | null;
  topic?: string | null; question_types?: string[] | null; scenario_complexity?: "low" | "medium" | "high" | null; use_material?: boolean;
};

export type GenerateResult = {
  generator: "ai" | "template"; created: number; skipped_duplicates: number; material_used: boolean; notice: string | null;
  questions: { id: number; title: string; qtype: string; difficulty: string; status: string }[];
};

export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
export const ACCEPTED_EXT = [".pdf", ".txt", ".md", ".docx"];

export const modulesApi = {
  detail: (mid: number) => get<any>(`/modules/${mid}`),
  materials: (mid: number) => get<Material[]>(`/modules/${mid}/materials`),
  addUrl: (mid: number, body: { title: string; url: string }) => post<Material>(`/modules/${mid}/materials/url`, body),
  updateMaterial: (mid: number, id: number, body: { title?: string; url?: string }) => put<Material>(`/modules/${mid}/materials/${id}`, body),
  deleteMaterial: (mid: number, id: number) => del(`/modules/${mid}/materials/${id}`),
  retryMaterial: (mid: number, id: number) => post<Material>(`/modules/${mid}/materials/${id}/retry`),
  topicSuggestions: (mid: number) => get<TopicSuggestion[]>(`/modules/${mid}/topic-suggestions`),
  update: (mid: number, body: Record<string, unknown>) => put<any>(`/modules/${mid}`, body),
  /** Headcount the chosen targets would reach (comma-separated ids), before assigning. */
  assignPreview: (mid: number, t: { department_ids: number[]; designation_ids: number[]; user_ids: number[] }) =>
    get<AssignPreview>(`/modules/${mid}/assignments/preview${qs({ department_ids: t.department_ids.join(","), designation_ids: t.designation_ids.join(","), user_ids: t.user_ids.join(",") })}`),
  progress: (mid: number) => get<ModuleProgress>(`/modules/${mid}/progress`),
  assessments: (mid: number) => get<ModuleAssessment[]>(`/modules/${mid}/assessments`),
  downloadMaterial: (m: Material) => download(`/modules/${m.module_id}/materials/${m.id}/download`, m.filename ?? "material"),
  /** Paged assignments: page, page_size, target_type, sort (created | due_date | type, "-" for descending). */
  assignments: (mid: number, params: Params) => get<Paged<Assignment>>(`/modules/${mid}/assignments${qs(params)}`),
  assign: (mid: number, body: { target_type: string; target_ids: number[]; due_date?: string | null }) =>
    post<Assignment[]>(`/modules/${mid}/assignments`, body),
  unassign: (mid: number, aid: number) => del(`/modules/${mid}/assignments/${aid}`),
  /** Paged learners: page, page_size, q, department_id, status, sort. */
  learners: (mid: number, params: Params) => get<LearnersOverview>(`/modules/${mid}/learners${qs(params)}`),
  verify: (mid: number, uid: number, body: { approve: boolean; note?: string | null }) => post(`/modules/${mid}/learners/${uid}/verify`, body),
  questions: (mid: number, status?: string) => get<any[]>(`/modules/${mid}/questions${qs({ status })}`),
  approveQuestions: (mid: number, ids?: number[]) => post<{ approved: number }>(`/modules/${mid}/questions/approve`, ids ? { question_ids: ids } : {}),
  generate: (mid: number, body: GenerateBody) => post<GenerateResult>(`/modules/${mid}/generate`, body),
  generateAny: (body: GenerateBody) => post<GenerateResult>("/question-generator/generate", body),
  generatorStatus: () => get<{ ai_available: boolean; model: string | null }>("/question-generator"),
  rejectDraft: (qid: number, reason?: string) => post<{ id: number; status: string }>(`/question-generator/drafts/${qid}/reject`, { reason: reason ?? null }),
  regenerateDraft: (qid: number) => post<{ replaced_id: number; generator: string; notice: string | null; question: any }>(`/question-generator/drafts/${qid}/regenerate`),
};

/** Upload one material with byte-level progress (fetch has no upload progress, so this uses XHR). It comes back
 * `queued`; the server reads it in the background. Pass `replaceId` to swap the file of an existing material. */
export function uploadMaterial(mid: number, file: File, title: string | null, onProgress: (pct: number) => void, replaceId?: number): Promise<Material> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    if (title && replaceId == null) form.append("title", title);
    const xhr = new XMLHttpRequest();
    if (replaceId != null) xhr.open("PUT", `/api/modules/${mid}/materials/${replaceId}/file`);
    else xhr.open("POST", `/api/modules/${mid}/materials`);
    if (auth.token) xhr.setRequestHeader("Authorization", `Bearer ${auth.token}`);
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100)); };
    xhr.onload = () => {
      let body: any = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Material);
      else reject(new ApiError(xhr.status, body?.detail ?? xhr.statusText));
    };
    xhr.onerror = () => reject(new ApiError(0, "Network error while uploading"));
    xhr.send(form);
  });
}

/** Client-side pre-check that mirrors the server (the server re-checks type, content and size). */
export function checkFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED_EXT.some((e) => name.endsWith(e))) return `${file.name}: only PDF, TXT, MD and DOCX files can be uploaded`;
  if (file.size === 0) return `${file.name} is empty`;
  if (file.size > MAX_UPLOAD_BYTES) return `${file.name} is larger than 20 MB`;
  return null;
}

export function fmtBytes(n?: number | null) {
  if (n == null) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/* ------------------------------------------------------------------ fortnightly module exam (15th and 30th) */

export type ExamDate = { date: string; opens_at: string; closes_at: string };
export type ExamSettings = {
  enabled: boolean; questions_per_exam: number; time: string; window_minutes: number | null; effective_window_minutes: number;
  duration_minutes: number; ai_auto_approve: boolean; ai_available: boolean; timezone: string; month_days: number[];
  assessment_id: number | null; schedule_id: number | null; next_exams: ExamDate[];
};
export type PoolModule = { id: number; name: string; owner_id: number; topics: string[]; own: boolean; unused: number; drafts?: number; status: "ready" | "needs_questions"; gap: number };
export type PersonPool = { user_id: number; name: string; available: number; needed: number; short: number; status: "ok" | "short"; modules: PoolModule[] };
export type ExamOverview = {
  settings: ExamSettings; ai_available: boolean; next_exams: ExamDate[]; short_label: string; people: PersonPool[]; short_count: number;
  sessions: { id: number; opens_at: string; closes_at: string; status: string; papers: number }[];
};
export type MyExam = {
  enabled: boolean; sits_exam: boolean; next_exams: ExamDate[]; questions_per_exam: number; duration_minutes: number;
  status: "ok" | "short"; short: number; modules: PoolModule[];
};
export type QuestionDraftBody = {
  qtype: "single" | "multiple" | "true_false" | "scenario"; title: string; scenario?: string | null; difficulty: "easy" | "medium" | "hard";
  explanation?: string | null; options: { text: string; is_correct: boolean }[]; approve: boolean;
};

export const examApi = {
  settings: () => get<ExamSettings>("/module-exams/settings"),
  save: (body: Partial<ExamSettings>) => put<ExamSettings>("/module-exams/settings", body),
  overview: () => get<ExamOverview>("/module-exams/overview"),
  supply: () => post<{ modules: unknown[] }>("/module-exams/supply"),
  mine: () => get<MyExam>("/module-exams/mine"),
  write: (mid: number, body: QuestionDraftBody) => post<any>(`/module-exams/modules/${mid}/questions`, body),
  editDraft: (qid: number, body: QuestionDraftBody) => put<any>(`/module-exams/questions/${qid}`, body),
};

/** "15 Jan" style date for an ISO day. */
export function fmtExamDate(d?: string | null) {
  if (!d) return "—";
  return new Date(`${d.slice(0, 10)}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
