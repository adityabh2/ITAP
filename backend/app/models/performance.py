from sqlalchemy import UniqueConstraint

from .base import *  # noqa: F401,F403

COMPONENTS = ["skills", "work", "goals", "assessments", "learning"]
RATING_LABELS = {
    1: "Needs Significant Improvement",
    2: "Below Expectations",
    3: "Meets Expectations",
    4: "Exceeds Expectations",
    5: "Outstanding",
}


class PerformanceRatingWeights(IdMixin, TimestampMixin, Base):
    """Most specific scope wins: designation > department > organization default."""
    __tablename__ = "performance_rating_weights"
    __table_args__ = (UniqueConstraint("department_id", "designation_id"),)
    department_id: Mapped[int | None] = fk("departments.id")
    designation_id: Mapped[int | None] = fk("designations.id")
    weights: Mapped[dict] = mapped_column(JSON)  # {skills:30, work:30, goals:20, assessments:10, learning:10}


class ReviewCriteria(IdMixin, Base):
    """Description of each rating level shown to reviewers."""
    __tablename__ = "review_criteria"
    level: Mapped[int] = mapped_column(Integer, unique=True)
    label: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)


class PerformanceReviewCycle(IdMixin, TimestampMixin, Base):
    __tablename__ = "performance_review_cycles"
    name: Mapped[str] = mapped_column(String(150))
    period_month: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    scope: Mapped[str] = mapped_column(String(16), default="organization")  # organization|department|individual
    department_id: Mapped[int | None] = fk("departments.id")
    user_ids: Mapped[list] = mapped_column(JSON, default=list)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    self_review_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    self_review_deadline: Mapped[date | None] = mapped_column(Date)
    manager_review_deadline: Mapped[date | None] = mapped_column(Date)
    publication_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default="open")  # draft|open|closed
    created_by: Mapped[int | None] = fk("users.id")


class MonthlyPerformanceReview(IdMixin, TimestampMixin, Base):
    __tablename__ = "monthly_performance_reviews"
    __table_args__ = (UniqueConstraint("cycle_id", "user_id"),)
    cycle_id: Mapped[int] = fk("performance_review_cycles.id", ondelete="CASCADE", nullable=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    reviewer_id: Mapped[int | None] = fk("users.id")
    department_id: Mapped[int | None] = fk("departments.id")
    designation_id: Mapped[int | None] = fk("designations.id")
    # pending_self -> pending_manager -> pending_approval -> approved -> published
    status: Mapped[str] = mapped_column(String(24), default="pending_self", index=True)
    system_components: Mapped[dict] = mapped_column(JSON, default=dict)  # computed evidence per component
    weights_used: Mapped[dict] = mapped_column(JSON, default=dict)
    calculated_score: Mapped[float | None] = mapped_column(Float)
    calculated_rating: Mapped[int | None] = mapped_column(Integer)
    final_rating: Mapped[int | None] = mapped_column(Integer)
    final_score: Mapped[float | None] = mapped_column(Float)
    approved_by: Mapped[int | None] = fk("users.id")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Monthly summary: a draft (Claude or deterministic template) that the manager edits and approves.
    # Only the approved text is ever shown to the employee. It never changes the rating.
    summary_status: Mapped[str] = mapped_column(String(16), default="none", server_default="none")  # none|draft|approved
    summary_source: Mapped[str | None] = mapped_column(String(16))  # ai|template|manual
    summary_draft: Mapped[str | None] = mapped_column(Text)
    summary_text: Mapped[str | None] = mapped_column(Text)
    summary_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary_approved_by: Mapped[int | None] = fk("users.id", index=False)
    summary_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmployeeSelfReview(IdMixin, TimestampMixin, Base):
    __tablename__ = "employee_self_reviews"
    __table_args__ = (UniqueConstraint("review_id"),)
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", ondelete="CASCADE", nullable=False)
    skill_ratings: Mapped[dict] = mapped_column(JSON, default=dict)  # {skill_id: level}
    achievements: Mapped[str | None] = mapped_column(Text)
    improvement_areas: Mapped[str | None] = mapped_column(Text)
    comments: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ManagerReview(IdMixin, TimestampMixin, Base):
    __tablename__ = "manager_reviews"
    __table_args__ = (UniqueConstraint("review_id"),)
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", ondelete="CASCADE", nullable=False)
    reviewer_id: Mapped[int] = fk("users.id", nullable=False)
    component_scores: Mapped[dict] = mapped_column(JSON, default=dict)  # manager-adjusted 0-100 or null (N/A)
    component_notes: Mapped[dict] = mapped_column(JSON, default=dict)
    skill_ratings: Mapped[dict] = mapped_column(JSON, default=dict)  # {skill_id: level}
    proposed_rating: Mapped[int | None] = mapped_column(Integer)
    rating_justification: Mapped[str | None] = mapped_column(Text)
    feedback: Mapped[str | None] = mapped_column(Text)
    development_recommendations: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReviewRatingDetail(IdMixin, Base):
    """Frozen per-component breakdown written at approval; makes the rating reproducible."""
    __tablename__ = "review_rating_details"
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", ondelete="CASCADE", nullable=False)
    component: Mapped[str] = mapped_column(String(24))
    system_score: Mapped[float | None] = mapped_column(Float)
    manager_score: Mapped[float | None] = mapped_column(Float)
    used_score: Mapped[float | None] = mapped_column(Float)
    applicable: Mapped[bool] = mapped_column(Boolean)
    weight: Mapped[float] = mapped_column(Float)
    effective_weight: Mapped[float] = mapped_column(Float)
    contribution: Mapped[float] = mapped_column(Float)


class PerformanceRatingHistory(IdMixin, Base):
    __tablename__ = "performance_rating_history"
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", nullable=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    period_month: Mapped[str] = mapped_column(String(7))
    event: Mapped[str] = mapped_column(String(32))  # calculated|approved|published|dispute_resolved
    rating: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    actor_id: Mapped[int | None] = fk("users.id")
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PerformanceReviewComment(IdMixin, Base):
    __tablename__ = "performance_review_comments"
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", ondelete="CASCADE", nullable=False)
    author_id: Mapped[int] = fk("users.id", nullable=False)
    body: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PerformanceDispute(IdMixin, TimestampMixin, Base):
    """A dispute is its own record; the published review is never silently edited."""
    __tablename__ = "performance_disputes"
    review_id: Mapped[int] = fk("monthly_performance_reviews.id", nullable=False)
    raised_by: Mapped[int] = fk("users.id", nullable=False)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|upheld|rejected
    resolved_by: Mapped[int | None] = fk("users.id")
    resolution_note: Mapped[str | None] = mapped_column(Text)
    revised_rating: Mapped[int | None] = mapped_column(Integer)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DevelopmentPlan(IdMixin, TimestampMixin, Base):
    __tablename__ = "development_plans"
    user_id: Mapped[int] = fk("users.id", nullable=False)
    title: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[int | None] = fk("users.id")
    review_id: Mapped[int | None] = fk("monthly_performance_reviews.id")
    # recommended (system draft awaiting manager approval) -> active -> completed | cancelled
    status: Mapped[str] = mapped_column(String(16), default="active")
    source: Mapped[str] = mapped_column(String(24), default="manual", server_default="manual")  # manual|review_recommendation
    target_date: Mapped[date | None] = mapped_column(Date)  # suggested completion date
    next_assessment_date: Mapped[date | None] = mapped_column(Date)
    recommendation: Mapped[dict | None] = mapped_column(JSON)  # why the plan was recommended (areas, scores)
    approved_by: Mapped[int | None] = fk("users.id", index=False)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DevelopmentActivity(IdMixin, TimestampMixin, Base):
    __tablename__ = "development_activities"
    plan_id: Mapped[int] = fk("development_plans.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int | None] = fk("skills.id")
    activity_type: Mapped[str] = mapped_column(String(32))  # learning|documentation|mentoring|practice|session|assessment|supervised_work
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    current_level: Mapped[int | None] = mapped_column(Integer)
    target_level: Mapped[int | None] = mapped_column(Integer)
    mentor_id: Mapped[int | None] = fk("users.id")
    due_date: Mapped[date | None] = mapped_column(Date)
    reassessment_date: Mapped[date | None] = mapped_column(Date)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="planned")  # planned|in_progress|completed|cancelled
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome_note: Mapped[str | None] = mapped_column(Text)
    linked_assessment_id: Mapped[int | None] = fk("assessments.id")
    module_id: Mapped[int | None] = fk("work_modules.id")  # recommended learning module


class DevelopmentMilestone(IdMixin, Base):
    __tablename__ = "development_milestones"
    activity_id: Mapped[int] = fk("development_activities.id", ondelete="CASCADE", nullable=False)
    title: Mapped[str] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
