from sqlalchemy import UniqueConstraint, true

from .base import *  # noqa: F401,F403


class OnboardingRecord(IdMixin, TimestampMixin, Base):
    """A person HR is bringing in, before and after their account exists. `status` is what HR has done; whether the
    invitation left and whether the person signed in is read from the e-mail queue and the account, never copied here.

    draft | uploaded | processing | failed | review | pending_approval | approved | account_created | rejected"""
    __tablename__ = "onboarding_records"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255), index=True)  # stored lower-cased
    employee_code: Mapped[str | None] = mapped_column(String(64), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    application_id: Mapped[int | None] = mapped_column(Integer, index=True)  # hired through recruitment (migration 0032)
    department_id: Mapped[int | None] = fk("departments.id", ondelete="SET NULL")
    designation_id: Mapped[int | None] = fk("designations.id", ondelete="SET NULL")
    manager_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    joining_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)  # why it was sent back or rejected
    user_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    submitted_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    approved_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Resume(IdMixin, TimestampMixin, Base):
    """A resume uploaded by HR or a recruiter. The file itself is encrypted on the private volume and never changed;
    `data` is what was read from it. queued | processing | ready | failed"""
    __tablename__ = "resumes"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    purpose: Mapped[str] = mapped_column(String(12))  # employee | candidate
    record_id: Mapped[int | None] = fk("onboarding_records.id", ondelete="CASCADE")
    job_id: Mapped[int | None] = fk("job_openings.id", ondelete="CASCADE")
    candidate_id: Mapped[int | None] = fk("candidates.id", ondelete="CASCADE")
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    method: Mapped[str | None] = mapped_column(String(12))  # rules | ai
    data: Mapped[dict | None] = mapped_column(JSON)
    uploaded_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class ResumeSkill(IdMixin, TimestampMixin, Base):
    """A skill a resume mentions, with the words that say so. A statement by its author: it becomes HR-verified only
    when a person approves it, and never an assessed level."""
    __tablename__ = "resume_skills"
    __table_args__ = (UniqueConstraint("resume_id", "name"),)
    resume_id: Mapped[int] = fk("resumes.id", ondelete="CASCADE", nullable=False)
    skill_id: Mapped[int | None] = fk("skills.id", ondelete="SET NULL")  # empty: not in the catalogue yet
    name: Mapped[str] = mapped_column(String(150))
    source: Mapped[str] = mapped_column(String(12))  # explicit | inferred | added
    evidence: Mapped[str | None] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(String(300))  # the job or project it was found under
    level: Mapped[int | None] = mapped_column(Integer)  # 1 basic, 2 good, 3 strong; only when the resume says so
    confidence: Mapped[str] = mapped_column(String(8), default="low")  # high | medium | low
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssessmentRule(IdMixin, TimestampMixin, Base):
    """An administrator's standing instruction to prepare an examination. Without one nothing is ever prepared."""
    __tablename__ = "assessment_rules"
    organization_id: Mapped[int] = fk("organizations.id", nullable=False)
    name: Mapped[str] = mapped_column(String(150))
    trigger: Mapped[str] = mapped_column(String(12))  # joining | weekly | fortnightly | monthly
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    needs_approval: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)
    targets: Mapped[dict] = mapped_column(JSON, default=dict)
    config: Mapped[dict] = mapped_column(JSON, default=dict)  # template, questions, minutes, time, window, reminders ...
    active_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # people and dates before this are left alone
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class AssessmentRun(IdMixin, TimestampMixin, Base):
    """One examination prepared by a rule, for everyone it concerns. One per rule and period, so it is never made twice.

    needs_approval | short | approved | published | dismissed | expired | failed"""
    __tablename__ = "assessment_runs"
    __table_args__ = (UniqueConstraint("rule_id", "period_key"),)
    rule_id: Mapped[int] = fk("assessment_rules.id", ondelete="CASCADE", nullable=False)
    period_key: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), index=True)
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str | None] = mapped_column(Text)
    check: Mapped[dict | None] = mapped_column(JSON)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assessment_id: Mapped[int | None] = mapped_column(Integer)
    campaign_id: Mapped[int | None] = mapped_column(Integer)
    tries: Mapped[int] = mapped_column(Integer, default=0)
    decided_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssessmentRunPerson(IdMixin, Base):
    __tablename__ = "assessment_run_people"
    __table_args__ = (UniqueConstraint("run_id", "user_id"),)
    run_id: Mapped[int] = fk("assessment_runs.id", ondelete="CASCADE", nullable=False)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    included: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true(), nullable=False)


class Enrollment(IdMixin, TimestampMixin, Base):
    """An employee enrolling with their employee code, until they send their profile. Holds hashes, never the code itself."""
    __tablename__ = "enrollments"
    email: Mapped[str] = mapped_column(String(255), index=True)
    employee_code: Mapped[str] = mapped_column(String(64))
    on_roster: Mapped[bool] = mapped_column(Boolean, default=False)
    user_id: Mapped[int | None] = fk("users.id", ondelete="CASCADE")
    record_id: Mapped[int | None] = fk("onboarding_records.id", ondelete="SET NULL")
    ticket_hash: Mapped[str] = mapped_column(String(128), unique=True)
    code_hash: Mapped[str | None] = mapped_column(String(128))
    tries: Mapped[int] = mapped_column(Integer, default=0)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
