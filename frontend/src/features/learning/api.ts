/** "My learning": modules assigned to me, my progress and recommendations. */
import { get, post, put } from "@/services/api-client";
import type { Material, Progress, TopicNode } from "@/features/modules/api";
import type { ProgressSummary } from "@/features/learning/reader";

export type LearningItem = {
  module: { id: number; name: string; description: string | null; objectives: string | null; topic_tree: TopicNode[]; skills: { id: number; name: string }[] };
  assigned_via: { type: string; id: number; name: string | null }[];
  due_date: string | null;
  overdue: boolean;
  /**
   * `percent` is earned by reading in the app: topics read / topics (or readable files read / readable files when the
   * module has no topics); 100 once completed. `materials_total` counts readable files; `materials_count` all files.
   */
  progress: Progress & ProgressSummary & {
    percent: number; materials_viewed?: number; materials_count?: number; viewed_material_ids?: number[]; last_accessed_at?: string | null;
  };
  materials: Material[];
  related_assessments: { instance_id: number; assessment_id: number; name: string; opens_at: string; closes_at: string; status: string }[];
};

export type Recommendation = { module_id: number; name: string; skill_id: number; skill: string; gap: number; assigned: boolean };

export type MyLearning = {
  summary: { assigned: number; completed: number; in_progress: number; not_started: number; pending: number; overdue: number; progress_pct: number };
  items: LearningItem[];
  recommended: Recommendation[];
};

export const MY_LEARNING_KEY = ["my-learning"];

export const learningApi = {
  mine: () => get<MyLearning>("/my/learning"),
  updateProgress: (mid: number, body: { status?: string; percent?: number; note?: string | null }) =>
    put<{ module_id: number } & Progress>(`/my/learning/${mid}/progress`, body),
  /** Record that I opened a material (links; file downloads are recorded by the server). */
  openMaterial: (mid: number, materialId: number) =>
    post<{ module_id: number; status: string; percent: number; materials_viewed: number; materials_total: number; viewed_material_ids: number[] }>(
      `/my/learning/${mid}/materials/${materialId}/open`),
};
