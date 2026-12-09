from sqlalchemy import UniqueConstraint

from .base import *  # noqa: F401,F403


class SkillCategory(IdMixin, TimestampMixin, Base):
    __tablename__ = "skill_categories"
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str | None] = mapped_column(Text)


class ProficiencyLevel(IdMixin, Base):
    """Configurable five-level framework (Beginner..Expert)."""
    __tablename__ = "proficiency_levels"
    level: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)


class Skill(IdMixin, TimestampMixin, Base):
    __tablename__ = "skills"
    name: Mapped[str] = mapped_column(String(150), unique=True)
    category_id: Mapped[int | None] = fk("skill_categories.id")
    description: Mapped[str | None] = mapped_column(Text)
    evaluation_criteria: Mapped[str | None] = mapped_column(Text)
    default_weight: Mapped[float] = mapped_column(Float, default=1.0)
    default_required_level: Mapped[int] = mapped_column(Integer, default=3)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Migration 0006a: the level the organisation aims for, how hard the skill is to learn, and how often it is
    # reassessed (null = DEFAULT_REASSESSMENT_DAYS in the skills service).
    target_proficiency: Mapped[int | None] = mapped_column(Integer)
    difficulty: Mapped[str | None] = mapped_column(String(16), index=True)  # easy|medium|hard
    reassessment_days: Mapped[int | None] = mapped_column(Integer)


class DepartmentCompetency(IdMixin, TimestampMixin, Base):
    __tablename__ = "department_competencies"
    __table_args__ = (UniqueConstraint("department_id", "skill_id"),)
    department_id: Mapped[int] = fk("departments.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)
    required_level: Mapped[int] = mapped_column(Integer, default=3)
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class DesignationCompetency(IdMixin, TimestampMixin, Base):
    """Designation requirements override department requirements for the same skill."""
    __tablename__ = "designation_competencies"
    __table_args__ = (UniqueConstraint("designation_id", "skill_id"),)
    designation_id: Mapped[int] = fk("designations.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)
    required_level: Mapped[int] = mapped_column(Integer, default=3)
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class EmployeeSkillProfile(IdMixin, TimestampMixin, Base):
    """Per-employee skill state. `current_level` is the official, evidence-backed level and is
    only changed by an authorised rater; it is never bumped automatically by one exam."""
    __tablename__ = "employee_skill_profiles"
    __table_args__ = (UniqueConstraint("user_id", "skill_id"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)
    required_level_override: Mapped[int | None] = mapped_column(Integer)  # responsibility-specific
    current_level: Mapped[int | None] = mapped_column(Integer)
    self_rating: Mapped[int | None] = mapped_column(Integer)
    manager_rating: Mapped[int | None] = mapped_column(Integer)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SkillRatingHistory(IdMixin, Base):
    __tablename__ = "skill_rating_history"
    user_id: Mapped[int] = fk("users.id", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", nullable=False)
    rater_id: Mapped[int | None] = fk("users.id")
    rating_type: Mapped[str] = mapped_column(String(20))  # self | manager | official
    old_level: Mapped[int | None] = mapped_column(Integer)
    new_level: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    evidence_ids: Mapped[list] = mapped_column(JSON, default=list)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SkillEvidence(IdMixin, Base):
    __tablename__ = "skill_evidence"
    user_id: Mapped[int] = fk("users.id", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", nullable=False)
    source_type: Mapped[str] = mapped_column(String(32))  # assessment|work|manager|review|development
    source_id: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)  # 0-100 where meaningful
    note: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[int | None] = fk("users.id")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
