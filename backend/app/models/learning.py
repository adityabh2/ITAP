"""Learning modules: materials, skill mapping, assignments and each employee's learning progress (migration 0006a).

A work module (models.modules.WorkModule) doubles as a learning module. It keeps its owner (owner-based modules and
own_modules allocation are unchanged); assignments additionally make it part of other employees' learning.
"""
from sqlalchemy import Index, UniqueConstraint, func

from .base import *  # noqa: F401,F403

MATERIAL_KINDS = ["file", "url"]
ASSIGNMENT_TARGETS = ["department", "designation", "user"]
PROGRESS_STATUSES = ["not_started", "in_progress", "completed"]
MATERIAL_STATUSES = ["queued", "processing", "ready", "failed"]


class ModuleSkill(IdMixin, Base):
    """Extra skills a module teaches (the module's own `skill_id` is its primary skill)."""
    __tablename__ = "module_skills"
    __table_args__ = (UniqueConstraint("module_id", "skill_id"),)
    module_id: Mapped[int] = fk("work_modules.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)


class LearningMaterial(IdMixin, TimestampMixin, Base):
    """An uploaded document (stored encrypted via integrations.storage, text extracted at upload) or a reference
    URL. `extracted_text` feeds source-based question generation."""
    __tablename__ = "learning_materials"
    module_id: Mapped[int] = fk("work_modules.id", ondelete="CASCADE", nullable=False)
    kind: Mapped[str] = mapped_column(String(16))  # file | url
    title: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(1000))
    filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    storage_key: Mapped[str | None] = mapped_column(String(300))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    text_chars: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    uploaded_by: Mapped[int | None] = fk("users.id")
    # Processing (migration 0015): files are read by the worker. A file with no readable text is "failed" with the
    # reason, never "ready". headings: [{level, text}]; sections: [{index, heading, topic, start, end}] over the text.
    status: Mapped[str | None] = mapped_column(String(16), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    headings: Mapped[list | None] = mapped_column(JSON)
    sections: Mapped[list | None] = mapped_column(JSON)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModuleAssignment(IdMixin, TimestampMixin, Base):
    """Makes a module part of the learning of everyone in a department or designation, or of one person."""
    __tablename__ = "module_assignments"
    __table_args__ = (UniqueConstraint("module_id", "target_type", "target_id"),)
    module_id: Mapped[int] = fk("work_modules.id", ondelete="CASCADE", nullable=False)
    target_type: Mapped[str] = mapped_column(String(16))  # department | designation | user
    target_id: Mapped[int] = mapped_column(Integer, index=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    assigned_by: Mapped[int | None] = fk("users.id")
    # Removing an assignment keeps the row (history); assigning the same target again clears these. 0015.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[int | None] = fk("users.id")


class LearningProgress(IdMixin, TimestampMixin, Base):
    """One employee's progress on one module (however many assignments cover them)."""
    __tablename__ = "learning_progress"
    __table_args__ = (UniqueConstraint("module_id", "user_id"), Index("ix_learning_progress_module_status", "module_id", "status"))
    module_id: Mapped[int] = fk("work_modules.id", ondelete="CASCADE", nullable=False)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="not_started")  # not_started|in_progress|completed
    percent: Mapped[int | None] = mapped_column(Integer)  # optional self-reported 0-100
    note: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[int | None] = fk("users.id")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Materials the learner has opened (ids; deleted materials are ignored when computing progress). 0008a.
    viewed_material_ids: Mapped[list | None] = mapped_column(JSON, default=list)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Reading (0015): {material_id: {"viewed_at", "reached": [section indexes], "completed_at"}} and
    # {topic: completed_at}. passed_at / assessment: the latest module-assessment outcome {attempt_id, percent, passed, at}.
    material_progress: Mapped[dict | None] = mapped_column(JSON)
    topic_completed: Mapped[dict | None] = mapped_column(JSON)
    passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessment: Mapped[dict | None] = mapped_column(JSON)


class LearningSnapshot(IdMixin, Base):
    """One person's standing on one module in one month (YYYY-MM). Past months are never rewritten. 0015."""
    __tablename__ = "learning_snapshots"
    __table_args__ = (UniqueConstraint("user_id", "module_id", "month"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    module_id: Mapped[int] = fk("work_modules.id", ondelete="CASCADE", nullable=False)
    month: Mapped[str] = mapped_column(String(7), index=True)
    learning_percent: Mapped[int] = mapped_column(Integer, default=0)
    best_score: Mapped[float | None] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
