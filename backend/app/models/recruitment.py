from sqlalchemy import UniqueConstraint

from .base import *  # noqa: F401,F403


class JobOpening(IdMixin, TimestampMixin, Base):
    """A vacancy. Its department, designation and skills come from the organisation's own catalogue."""
    __tablename__ = "job_openings"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    title: Mapped[str] = mapped_column(String(200))
    department_id: Mapped[int | None] = fk("departments.id", ondelete="SET NULL")
    designation_id: Mapped[int | None] = fk("designations.id", ondelete="SET NULL")
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(150))
    experience: Mapped[str | None] = mapped_column(String(100))
    employment_type: Mapped[str | None] = mapped_column(String(40))
    openings: Mapped[int] = mapped_column(Integer, default=1)
    closes_on: Mapped[date | None] = mapped_column(Date)
    hiring_manager_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # draft | open | closed | archived
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class JobSkillRequirement(IdMixin, Base):
    """A skill a job asks for: the existing skill row, never a copy. Required skills define the assessment."""
    __tablename__ = "job_skill_requirements"
    __table_args__ = (UniqueConstraint("job_id", "skill_id"),)
    job_id: Mapped[int] = fk("job_openings.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)
    importance: Mapped[str] = mapped_column(String(12), default="required")  # required | preferred
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class Candidate(IdMixin, TimestampMixin, Base):
    """An external applicant. Not an employee: no employee profile, never part of employee counts. `user_id` is set
    only when the candidate is given restricted access to sit an assessment."""
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("organization_id", "email"),)
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255), index=True)  # stored lower-cased
    phone: Mapped[str | None] = mapped_column(String(40))
    experience: Mapped[str | None] = mapped_column(String(200))
    user_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class CandidateApplication(IdMixin, TimestampMixin, Base):
    """One candidate applying for one job. A candidate may have several applications, one per job."""
    __tablename__ = "candidate_applications"
    __table_args__ = (UniqueConstraint("candidate_id", "job_id"),)
    candidate_id: Mapped[int] = fk("candidates.id", ondelete="CASCADE", nullable=False)
    job_id: Mapped[int] = fk("job_openings.id", ondelete="CASCADE", nullable=False)
    stage: Mapped[str] = mapped_column(String(24), default="applied", index=True)
    # The recruitment assessment this application was invited to (migration 0024); empty until then.
    assessment_id: Mapped[int | None] = mapped_column(Integer)
    instance_id: Mapped[int | None] = mapped_column(Integer, index=True)
    # The campaign that took this application (migration 0028). Set before anything is made, so no second one can.
    campaign_id: Mapped[int | None] = fk("campaigns.id", ondelete="SET NULL")


class CandidateStageHistory(IdMixin, Base):
    """Every move through the pipeline: who moved it, from where to where, and why."""
    __tablename__ = "candidate_stage_history"
    application_id: Mapped[int] = fk("candidate_applications.id", ondelete="CASCADE", nullable=False)
    from_stage: Mapped[str | None] = mapped_column(String(24))
    to_stage: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CandidateReview(IdMixin, TimestampMixin, Base):
    """A human reviewer's comment and recommendation on an application."""
    __tablename__ = "candidate_reviews"
    application_id: Mapped[int] = fk("candidate_applications.id", ondelete="CASCADE", nullable=False)
    reviewer_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    recommendation: Mapped[str | None] = mapped_column(String(16))  # hire | hold | reject
    comment: Mapped[str | None] = mapped_column(Text)
    about: Mapped[str | None] = mapped_column(String(16))  # exam | interview; empty: the application as a whole (migration 0035)
    interview_id: Mapped[int | None] = fk("candidate_interviews.id", ondelete="CASCADE")


class CandidateCredential(IdMixin, Base):
    """A username and one-time access code for one application's examination. Only the hash is kept, and it opens the
    examination once: `used_at` is set by the sign-in that used it."""
    __tablename__ = "candidate_credentials"
    application_id: Mapped[int] = fk("candidate_applications.id", ondelete="CASCADE", nullable=False)
    instance_id: Mapped[int] = fk("assessment_instances.id", ondelete="CASCADE", nullable=False)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    reissue: Mapped[bool] = mapped_column(Boolean, default=False)  # replaced earlier credentials
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # None: until the examination closes
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_job_id: Mapped[int | None] = fk("email_notification_jobs.id", ondelete="SET NULL")
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class CandidateInterview(IdMixin, TimestampMixin, Base):
    """One interview round. Its outcome is a person's judgement and never moves the application by itself."""
    __tablename__ = "candidate_interviews"
    application_id: Mapped[int] = fk("candidate_applications.id", ondelete="CASCADE", nullable=False)
    title: Mapped[str] = mapped_column(String(120), default="Interview")
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(String(300))  # a room, or the address of a video call
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled | completed | cancelled | no_show
    outcome: Mapped[str | None] = mapped_column(String(16))  # passed | on_hold | failed
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class CandidateSkillRating(IdMixin, TimestampMixin, Base):
    """One reviewer's rating of one skill the job asks for. Kept apart from examination marks."""
    __tablename__ = "candidate_skill_ratings"
    __table_args__ = (UniqueConstraint("application_id", "skill_id", "reviewer_id"),)
    application_id: Mapped[int] = fk("candidate_applications.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int] = fk("skills.id", ondelete="CASCADE", nullable=False)
    reviewer_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    rating: Mapped[int] = mapped_column(Integer)  # 1 to 5
    comment: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
