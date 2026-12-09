from .base import *  # noqa: F401,F403

WORK_STATUSES = [
    "not_started", "in_progress", "completed", "blocked", "on_hold",
    "cancelled", "awaiting_verification", "verified",
]


class Project(IdMixin, TimestampMixin, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(150))
    department_id: Mapped[int | None] = fk("departments.id")
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WorkItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "work_items"
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[int | None] = fk("departments.id")
    project_id: Mapped[int | None] = fk("projects.id")
    work_category: Mapped[str | None] = mapped_column(String(100))
    assignee_id: Mapped[int] = fk("users.id", nullable=False)
    assigned_by: Mapped[int | None] = fk("users.id")
    skill_id: Mapped[int | None] = fk("skills.id")
    priority: Mapped[str] = mapped_column(String(16), default="medium")  # low|medium|high|critical
    difficulty: Mapped[int] = mapped_column(Integer, default=2)  # 1 easy, 2 normal, 3 hard
    assigned_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    expected_outcome: Mapped[str | None] = mapped_column(Text)
    acceptance_criteria: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="not_started", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    blocker: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[int | None] = fk("users.id")
    quality_rating: Mapped[int | None] = mapped_column(Integer)  # 1-5, set only at verification
    review_comment: Mapped[str | None] = mapped_column(Text)


class WorkItemUpdate(IdMixin, Base):
    __tablename__ = "work_item_updates"
    work_item_id: Mapped[int] = fk("work_items.id", ondelete="CASCADE", nullable=False)
    author_id: Mapped[int] = fk("users.id", nullable=False)
    old_status: Mapped[str | None] = mapped_column(String(32))
    new_status: Mapped[str | None] = mapped_column(String(32))
    progress: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkItemEvidence(IdMixin, Base):
    __tablename__ = "work_item_evidence"
    work_item_id: Mapped[int] = fk("work_items.id", ondelete="CASCADE", nullable=False)
    added_by: Mapped[int] = fk("users.id", nullable=False)
    url: Mapped[str] = mapped_column(String(1000))
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkItemReview(IdMixin, Base):
    __tablename__ = "work_item_reviews"
    work_item_id: Mapped[int] = fk("work_items.id", ondelete="CASCADE", nullable=False)
    reviewer_id: Mapped[int] = fk("users.id", nullable=False)
    decision: Mapped[str] = mapped_column(String(16))  # verified | rejected
    quality_rating: Mapped[int | None] = mapped_column(Integer)
    on_time: Mapped[bool | None] = mapped_column(Boolean)
    comment: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmployeeGoal(IdMixin, TimestampMixin, Base):
    __tablename__ = "employee_goals"
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    goal_type: Mapped[str] = mapped_column(String(32), default="monthly")  # monthly|quarterly|technical|learning|job|department
    user_id: Mapped[int | None] = fk("users.id")  # null => department goal
    department_id: Mapped[int | None] = fk("departments.id")
    skill_id: Mapped[int | None] = fk("skills.id")
    assigned_by: Mapped[int | None] = fk("users.id")
    measurement: Mapped[str | None] = mapped_column(Text)
    target_value: Mapped[float] = mapped_column(Float, default=100)
    current_value: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str | None] = mapped_column(String(32))
    start_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active|submitted|verified|missed|cancelled
    verified_by: Mapped[int | None] = fk("users.id")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_achievement: Mapped[float | None] = mapped_column(Float)  # 0-100 confirmed by manager


class GoalUpdate(IdMixin, Base):
    __tablename__ = "goal_updates"
    goal_id: Mapped[int] = fk("employee_goals.id", ondelete="CASCADE", nullable=False)
    author_id: Mapped[int] = fk("users.id", nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    comment: Mapped[str | None] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(String(1000))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
