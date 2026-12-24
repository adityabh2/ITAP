/** Types for the Security & Exam Integrity API (docs/INTEGRITY_API_CONTRACT.md). */

export type IntegrityStatus = "clean" | "monitoring" | "warning" | "needs_review" | "resolved";
export type Severity = "info" | "low" | "medium" | "high";
export type IncidentStatus = "pending" | "false_positive" | "technical_issue" | "confirmed" | "escalated";
export type Classification = Exclude<IncidentStatus, "pending">;
export type DeviceState = "on" | "off" | "grace" | "n/a";
export type InterruptionAction = "log" | "warn" | "review" | "submit_after_grace";

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; total_pages: number };

export type EvidenceRef = { id: number; kind: "snapshot" | "recording"; captured_at: string; deleted: boolean };

export type Incident = {
  id: number; attempt_id: number; user_id: number; employee: string | null; department_id: number | null; department: string | null;
  assessment_id: number | null; assessment: string | null; instance_id: number | null;
  event_type: string; label: string; severity: Severity; source: "browser" | "device" | "ai" | "server";
  action_taken: "none" | "log" | "warn" | "final_warn" | "submit" | "review"; at: string; occurrence: number | null;
  status: IncidentStatus;
  resolved_by: number | null; resolved_by_name: string | null; resolved_at: string | null;
  assigned_to: number | null; assigned_to_name: string | null;
  /** Review stage (new / under_review / reviewed / resolved) and plain-words outcome once classified. */
  stage?: "new" | "under_review" | "reviewed" | "resolved"; outcome?: string | null; closed_at?: string | null;
  evidence: EvidenceRef[];
};

export type TimelineItem = {
  at: string; kind: "event" | "attempt" | "review" | "audit"; type: string; label: string;
  severity?: Severity | null; action_taken?: string | null; detail?: unknown;
};

export type IncidentNote = { id: number; author: string; body: string; at: string };
export type IncidentHistory = { at: string; actor: string | null; action: string; detail?: unknown };
export type IncidentDetail = { incident: Incident; timeline: TimelineItem[]; notes: IncidentNote[]; history: IncidentHistory[] };

export type AttemptIntegrity = {
  attempt_id: number; status: IntegrityStatus; risk_score: number;
  signals: { key: string; label: string; weight: number; detail?: unknown }[];
  timeline: TimelineItem[]; policy: Partial<IntegrityPolicy> | null;
};

export type TypeCount = { event_type: string; label: string; count: number };

export type Overview = {
  kpis: {
    active_exams: number; active_attempts: number; proctored_active: number; open_incidents: number; high_open: number;
    needs_review_attempts: number; auto_submissions: number; resolved: number;
    paused_now: number; silent_now: number; camera_interruptions: number; microphone_interruptions: number;
    total?: number; high?: number; stages?: Record<"new" | "under_review" | "reviewed" | "resolved", number>;
  };
  status_breakdown: Record<IntegrityStatus, number>;
  trend: { date: string; incidents: number; high: number; auto_submissions: number }[];
  by_type: TypeCount[];
  recent: Incident[];
};

export type LiveExam = {
  instance_id: number; assessment_id: number; assessment: string; mode: "normal" | "proctored"; opens_at: string; closes_at: string;
  assigned: number; in_progress: number; submitted: number; warnings: number; attention: number;
};
export type LiveAttempt = {
  attempt_id: number; user_id: number; employee: string; department: string | null; instance_id: number; assessment: string;
  mode: "normal" | "proctored"; started_at: string; deadline_at: string | null; remaining_ms: number | null;
  camera: DeviceState; microphone: DeviceState; last_event_at: string | null; last_event: string | null; warnings: number;
  integrity_status: IntegrityStatus; risk_score: number;
};
export type Live = { server_now: string; exams: LiveExam[]; attempts: LiveAttempt[] };

export type Reports = {
  totals: {
    incidents: number; warnings: number; auto_submissions: number; manual_reviews: number; resolved: number; unresolved: number;
    false_positive: number; confirmed: number;
  };
  trend: { date: string; incidents: number; warnings: number; auto_submissions: number }[];
  by_department: { department_id: number | null; department: string | null; incidents: number; attempts: number; rate: number | null }[];
  by_employee: { user_id: number; employee: string; department: string | null; incidents: number; high: number; confirmed: number }[];
  by_assessment: { assessment_id: number; assessment: string; attempts: number; incidents: number; auto_submissions: number; confirmed: number }[];
  by_type: TypeCount[];
};

export type EvidenceRow = {
  id: number; kind: "snapshot" | "recording"; attempt_id: number; user_id: number; employee: string | null; assessment: string | null;
  event_type: string | null; captured_at: string; delete_after: string | null; deleted: boolean;
};

export type AuditRow = {
  id: number; at: string; actor_id: number | null; actor: string | null; action: string; entity_type: string | null; entity_id: number | null;
  ip_address: string | null; user_agent: string | null; old_values: unknown; new_values: unknown;
};

export type Reviewer = { id: number; name: string; open_cases: number };

export type Steps = { warn_after: number; final_warn_after: number; submit_after: number | null };
export type IntegrityPolicy = {
  mode: "normal" | "proctored";
  require_camera: boolean; require_microphone: boolean; require_fullscreen: boolean;
  tab_switch: Steps; focus_loss: Steps;
  grace_seconds: { camera: number; microphone: number };
  camera_interruption: InterruptionAction; microphone_interruption: InterruptionAction;
  snapshots: { enabled: boolean; on_events: string[]; min_interval_seconds: number };
  auto_submit: boolean; manual_review_required: boolean; risk_review_threshold: number;
};
