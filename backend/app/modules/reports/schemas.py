"""Dashboard response models. Known fields are typed; anything else passes through (ApiModel allows extras)."""
from ...schemas.common import ApiModel


class OrgDashboard(ApiModel):
    filters: dict
    total_employees: int
    total_departments: int
    active_assessments: int
    upcoming_examinations: int
    open_examinations: int
    completed_examinations: int
    missed_examinations: int
    pending_exam_reviews: int
    average_assessment_pct: float | None
    pass_rate_pct: float | None
    review_month: str | None
    monthly_review_completion_pct: float | None
    pending_reviews: int
    department_performance: list[dict]
    skill_gaps_total: int
    top_skill_gaps: list[dict]
    email_failures: int | None


class DepartmentDashboard(ApiModel):
    month: str
    department: str | None
    employee_count: int
    assigned_work: int
    pending_tasks: int
    verified_completion: int
    awaiting_verification: int
    assessment_avg: float | None
    development: dict
    employees: list[dict]


class PerformanceDashboard(ApiModel):
    cycle_id: int | None
    total: int
    pending_self_reviews: int
    pending_manager_reviews: int
    pending_approval: int
    approved: int
    published: int
    completion_rate_pct: float | None
    rating_distribution: list[dict]
    rating_trend: list[dict]
    skill_gap_distribution: list[dict]


class AssessmentDashboard(ApiModel):
    scheduled: int
    open_now: int
    active_attempts: int
    assigned: int
    completed: int
    missed: int
    participation_pct: float | None
    passed: int
    failed: int
    score_distribution: list[dict]
    proctoring_flags: list[dict]
    auto_submissions: int
    violation_submissions: int


class MyDashboard(ApiModel):
    skills: dict
    work: dict
    goals_active: int
    latest_review: dict | None
    results: dict | None = None
    weak_skills: list[dict] = []
    strong_skills: list[dict] = []
