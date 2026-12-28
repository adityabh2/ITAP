from sqlalchemy import Index, UniqueConstraint

from .base import *  # noqa: F401,F403

QUESTION_TYPES = ["single", "true_false", "multiple", "scenario", "situation"]


class QuestionCategory(IdMixin, TimestampMixin, Base):
    __tablename__ = "question_categories"
    name: Mapped[str] = mapped_column(String(120))
    parent_id: Mapped[int | None] = fk("question_categories.id")
    department_id: Mapped[int | None] = fk("departments.id")


class Question(IdMixin, TimestampMixin, Base):
    """Questions are versioned: editing a question that was already used creates a new row with
    the same root_id and version+1; the older row becomes `superseded`."""
    __tablename__ = "questions"
    root_id: Mapped[int | None] = mapped_column(Integer, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    qtype: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    scenario: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int | None] = fk("question_categories.id")
    subcategory_id: Mapped[int | None] = fk("question_categories.id")
    skill_id: Mapped[int | None] = fk("skills.id")
    difficulty: Mapped[str] = mapped_column(String(16), default="medium")  # easy|medium|hard
    marks: Mapped[float] = mapped_column(Float, default=1)
    negative_marks: Mapped[float] = mapped_column(Float, default=0)
    explanation: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(1000))
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active|archived|superseded|draft|blocked
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)  # duplicate detection
    created_by: Mapped[int | None] = fk("users.id")
    module_id: Mapped[int | None] = fk("work_modules.id")  # generated from / belongs to this work module
    source: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual", index=True)  # manual|import|ai|template
    # Where a generated question came from: {"material_id", "material", "excerpt", "relevance"} for source-based
    # generation, {"generator": "template", "topic"} for templates. Null for manual questions.
    source_ref: Mapped[dict | None] = mapped_column(JSON)
    # When a person last wrote, approved or confirmed it. Null: not since this was recorded (migration 0034).
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QuestionOption(IdMixin, Base):
    __tablename__ = "question_options"
    question_id: Mapped[int] = fk("questions.id", ondelete="CASCADE", nullable=False)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)


class Assessment(IdMixin, TimestampMixin, Base):
    """Editable definition. Publishing freezes `settings` into an AssessmentVersion; instances
    always reference the version they were generated from, so edits only affect the future."""
    __tablename__ = "assessments"
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    # daily|weekly|monthly|technical|department|individual|onboarding|skill|training|custom|one_time
    kind: Mapped[str] = mapped_column(String(32), default="weekly", index=True)
    department_id: Mapped[int | None] = fk("departments.id")
    mode: Mapped[str] = mapped_column(String(16), default="normal")  # normal|proctored
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|published|archived
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    targets: Mapped[dict] = mapped_column(JSON, default=dict)  # {department_ids, designation_ids, user_ids}
    current_version_id: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[int | None] = fk("users.id")
    # Last pool/capacity validation: {ok, message, checked_at}. A failing one puts the assessment in "validation".
    validation: Mapped[dict | None] = mapped_column(JSON)
    exam_campaign_id: Mapped[int | None] = fk("exam_campaigns.id")


class ExamCampaign(IdMixin, TimestampMixin, Base):
    """A named group of employee examinations with the audience the next one starts from."""
    __tablename__ = "exam_campaigns"
    name: Mapped[str] = mapped_column(String(150), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    targets: Mapped[dict] = mapped_column(JSON, default=dict)  # {} = nobody chosen in advance
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = fk("users.id")


class AssessmentVersion(IdMixin, Base):
    __tablename__ = "assessment_versions"
    __table_args__ = (UniqueConstraint("assessment_id", "version"),)
    assessment_id: Mapped[int] = fk("assessments.id", ondelete="CASCADE", nullable=False)
    version: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(16))
    settings: Mapped[dict] = mapped_column(JSON)
    targets: Mapped[dict] = mapped_column(JSON)
    published_by: Mapped[int | None] = fk("users.id")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AssessmentSchedule(IdMixin, TimestampMixin, Base):
    __tablename__ = "assessment_schedules"
    assessment_id: Mapped[int] = fk("assessments.id", ondelete="CASCADE", nullable=False)
    frequency: Mapped[str] = mapped_column(String(16))  # once|daily|weekly|monthly|custom
    rule: Mapped[dict] = mapped_column(JSON, default=dict)
    # rule keys: weekdays [0-6], month_days [1-31|-1], nth_weekdays [{n:1..4|-1, weekday:0-6}],
    # interval_days, times ["18:00"], window_minutes, start_date, end_date, excluded_dates, once_at
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    generated_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = fk("users.id")


class AssessmentInstance(IdMixin, TimestampMixin, Base):
    __tablename__ = "assessment_instances"
    __table_args__ = (UniqueConstraint("schedule_id", "occurrence_key"),)
    assessment_id: Mapped[int] = fk("assessments.id", nullable=False)
    version_id: Mapped[int] = fk("assessment_versions.id", nullable=False)
    schedule_id: Mapped[int | None] = fk("assessment_schedules.id")
    occurrence_key: Mapped[str] = mapped_column(String(64))
    opens_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled|cancelled|closed
    # Employees cannot see, start or be told about an instance before it is published. publish_at <= opens_at;
    # NULL publish_at (rows from before publication times existed) means "published when created".
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_processed: Mapped[bool] = mapped_column(Boolean, default=False)
    results_released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AssessmentAssignment(IdMixin, TimestampMixin, Base):
    __tablename__ = "assessment_assignments"
    __table_args__ = (UniqueConstraint("instance_id", "user_id"),)
    instance_id: Mapped[int] = fk("assessment_instances.id", ondelete="CASCADE", nullable=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="assigned")  # assigned|in_progress|completed|missed|cancelled
    extra_attempts: Mapped[int] = mapped_column(Integer, default=0)  # retakes granted by admin
    # How the person stood when they were assigned (migration 0022). Later moves do not change this examination.
    department_id: Mapped[int | None] = mapped_column(Integer)
    designation_id: Mapped[int | None] = mapped_column(Integer)
    topic_skill_ids: Mapped[list | None] = mapped_column(JSON)
    # Taken back by a person (status "cancelled"). Only a person gives it back; the scheduler never does.
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Attempt(IdMixin, TimestampMixin, Base):
    __tablename__ = "attempts"
    __table_args__ = (UniqueConstraint("instance_id", "user_id", "attempt_number"),)
    instance_id: Mapped[int] = fk("assessment_instances.id", nullable=False)
    assignment_id: Mapped[int] = fk("assessment_assignments.id", nullable=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(16))
    settings: Mapped[dict] = mapped_column(JSON)  # frozen copy of version settings
    status: Mapped[str] = mapped_column(String(24), default="in_progress", index=True)  # in_progress|submitted|evaluated
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    deadline_reason: Mapped[str] = mapped_column(String(24))  # duration | window_close
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    submit_reason: Mapped[str | None] = mapped_column(String(32))  # manual|time_expired|window_closed|violation|admin
    current_index: Mapped[int] = mapped_column(Integer, default=0)
    max_index_reached: Mapped[int] = mapped_column(Integer, default=0)
    # Single active exam session: sha256 of the token handed to the browser (migration 0011; never the token itself).
    session_token: Mapped[str | None] = mapped_column(String(64))
    session_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # idle expiry (30 min)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # last device report (migration 0031)
    warnings: Mapped[dict] = mapped_column(JSON, default=dict)  # per-event-type occurrence counts
    # Integrity engine (modules.integrity.engine): clean|monitoring|warning|needs_review|resolved and a 0-100 risk
    # score. Both only route an attempt to human review; neither ever changes a score or result.
    integrity_status: Mapped[str] = mapped_column(String(16), default="clean", server_default="clean", index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class AttemptQuestion(IdMixin, Base):
    """Immutable snapshot of the question as served in this attempt."""
    __tablename__ = "attempt_questions"
    __table_args__ = (UniqueConstraint("attempt_id", "position"),)
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    position: Mapped[int] = mapped_column(Integer)
    question_id: Mapped[int] = fk("questions.id", nullable=False)
    qtype: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    scenario: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(1000))
    explanation: Mapped[str | None] = mapped_column(Text)
    skill_id: Mapped[int | None] = mapped_column(Integer)
    category_id: Mapped[int | None] = mapped_column(Integer)
    module_id: Mapped[int | None] = mapped_column(Integer)  # work/learning module of the source question
    difficulty: Mapped[str] = mapped_column(String(16))
    marks: Mapped[float] = mapped_column(Float)
    negative_marks: Mapped[float] = mapped_column(Float)


class AttemptQuestionOption(IdMixin, Base):
    __tablename__ = "attempt_question_options"
    attempt_question_id: Mapped[int] = fk("attempt_questions.id", ondelete="CASCADE", nullable=False)
    position: Mapped[int] = mapped_column(Integer)
    option_id: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean)


class AttemptAnswer(IdMixin, Base):
    """Latest server-confirmed answer per attempt question."""
    __tablename__ = "attempt_answers"
    __table_args__ = (UniqueConstraint("attempt_question_id"),)
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    attempt_question_id: Mapped[int] = fk("attempt_questions.id", ondelete="CASCADE", nullable=False)
    selected_option_ids: Mapped[list] = mapped_column(JSON, default=list)  # AttemptQuestionOption ids
    visited: Mapped[bool] = mapped_column(Boolean, default=False)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, default=False)
    save_count: Mapped[int] = mapped_column(Integer, default=0)
    saved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Highest client `seq` accepted for this question in the current exam session (replay / reorder protection).
    client_seq: Mapped[int | None] = mapped_column(Integer)


class AttemptAnswerHistory(IdMixin, Base):
    """Every answer the server received for an attempt question, in order (the AttemptAnswer row only keeps the
    latest). `accepted` is false for saves refused because the deadline had passed."""
    __tablename__ = "attempt_answer_history"
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    attempt_question_id: Mapped[int | None] = fk("attempt_questions.id", ondelete="CASCADE")
    question_id: Mapped[int | None] = mapped_column(Integer)  # bank question the attempt question was served from
    selected_option_ids: Mapped[list] = mapped_column(JSON, default=list)  # AttemptQuestionOption ids
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted: Mapped[bool] = mapped_column(Boolean, default=True)


class AttemptEvent(IdMixin, Base):
    __tablename__ = "attempt_events"
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    event_type: Mapped[str] = mapped_column(String(48))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EvaluationResult(IdMixin, TimestampMixin, Base):
    __tablename__ = "evaluation_results"
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False, index=True)
    __table_args__ = (UniqueConstraint("attempt_id"),)
    score: Mapped[float] = mapped_column(Float)  # official (possibly reviewer-adjusted) score
    original_score: Mapped[float] = mapped_column(Float)
    max_score: Mapped[float] = mapped_column(Float)
    percentage: Mapped[float] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean)
    correct_count: Mapped[int] = mapped_column(Integer)
    wrong_count: Mapped[int] = mapped_column(Integer)
    unanswered_count: Mapped[int] = mapped_column(Integer)
    per_question: Mapped[list] = mapped_column(JSON)
    per_skill: Mapped[dict] = mapped_column(JSON)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    review_status: Mapped[str] = mapped_column(String(24), default="none")  # none|under_review|approved|adjusted


class ReviewQueueItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "review_queue"
    __table_args__ = (Index("ix_review_queue_created_at", "created_at"),)
    item_type: Mapped[str] = mapped_column(String(32))  # proctoring_flag|auto_termination|ai_flag|question_dispute|question_flag|scoring
    attempt_id: Mapped[int | None] = fk("attempts.id")
    question_id: Mapped[int | None] = fk("questions.id")
    raised_by: Mapped[int | None] = fk("users.id")
    summary: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open|resolved|escalated
    assigned_to: Mapped[int | None] = fk("users.id")


class ReviewDecision(IdMixin, Base):
    __tablename__ = "review_decisions"
    queue_item_id: Mapped[int] = fk("review_queue.id", ondelete="CASCADE", nullable=False)
    reviewer_id: Mapped[int] = fk("users.id", nullable=False)
    decision: Mapped[str] = mapped_column(String(32))  # false_positive|technical_issue|confirmed|approved|adjusted|escalated|note
    note: Mapped[str | None] = mapped_column(Text)
    score_before: Mapped[float | None] = mapped_column(Float)
    score_after: Mapped[float | None] = mapped_column(Float)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProctoringSession(IdMixin, TimestampMixin, Base):
    """Pre-exam device check + consent. Created before the attempt; linked once it starts."""
    __tablename__ = "proctoring_sessions"
    user_id: Mapped[int] = fk("users.id", nullable=False)
    instance_id: Mapped[int] = fk("assessment_instances.id", nullable=False)
    attempt_id: Mapped[int | None] = fk("attempts.id")
    camera_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    microphone_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_given: Mapped[bool] = mapped_column(Boolean, default=False)
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_text_version: Mapped[str | None] = mapped_column(String(32))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(String(500))


class ProctoringEvent(IdMixin, Base):
    """A proctoring or exam-security event (an "incident" in the integrity screens). `attempt_id` is empty only for
    server-recorded security events of a user who has no attempt of their own (e.g. unauthorized_access)."""
    __tablename__ = "proctoring_events"
    attempt_id: Mapped[int | None] = fk("attempts.id", ondelete="CASCADE")
    user_id: Mapped[int | None] = fk("users.id")  # the examinee (attempt owner) or, for server events, the actor
    instance_id: Mapped[int | None] = fk("assessment_instances.id")
    event_type: Mapped[str] = mapped_column(String(48))
    occurrence: Mapped[int] = mapped_column(Integer, default=1)
    action_taken: Mapped[str] = mapped_column(String(24), default="logged")  # logged|warn|final_warn|submit|grace|within_grace
    source: Mapped[str] = mapped_column(String(16), default="browser")  # browser|ai|device|server
    ai_confidence: Mapped[float | None] = mapped_column(Float)
    explanation: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # pending|false_positive|technical_issue|confirmed|escalated
    review_status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    severity: Mapped[str | None] = mapped_column(String(16), index=True)  # info|low|medium|high
    duration_ms: Mapped[int | None] = mapped_column(Integer)  # how long the interruption lasted (set on recovery)
    recovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[int | None] = fk("users.id", index=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # migration 0016: Resolved stage
    closed_by: Mapped[int | None] = fk("users.id", index=False)
    assigned_to: Mapped[int | None] = fk("users.id")
    evidence_snapshot_id: Mapped[int | None] = mapped_column(
        ForeignKey("proctoring_snapshots.id", use_alter=True, name="fk_proctoring_events_evidence_snapshot_id"))


class IncidentNote(IdMixin, Base):
    """Reviewer / administrator note on an incident (append-only in the API)."""
    __tablename__ = "incident_notes"
    event_id: Mapped[int] = fk("proctoring_events.id", ondelete="CASCADE", nullable=False)
    author_id: Mapped[int | None] = fk("users.id", index=False)
    body: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProctoringSnapshot(IdMixin, Base):
    __tablename__ = "proctoring_snapshots"
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    event_id: Mapped[int | None] = fk("proctoring_events.id")
    capture_ok: Mapped[bool] = mapped_column(Boolean)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(String(300))
    content_type: Mapped[str | None] = mapped_column(String(64))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delete_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProctoringRecording(IdMixin, Base):
    """Optional continuous recording chunks. Only accepted when the assessment enables recording
    AND the candidate gave recording consent."""
    __tablename__ = "proctoring_recordings"
    attempt_id: Mapped[int] = fk("attempts.id", ondelete="CASCADE", nullable=False)
    chunk_no: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(300))
    size_bytes: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delete_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QuestionAllocation(IdMixin, Base):
    """Unique-paper mode: which question is reserved for which employee's paper in an instance.
    A question can be allocated at most once per instance, ever: replaced rows keep their question
    reserved so a blocked question can never come back into another paper of the same instance."""
    __tablename__ = "question_allocations"
    __table_args__ = (
        UniqueConstraint("instance_id", "question_id"),
        Index("ix_question_allocations_paper", "instance_id", "user_id", "attempt_no"),
    )
    instance_id: Mapped[int] = fk("assessment_instances.id", ondelete="CASCADE", nullable=False, index=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer)  # 1-based
    question_id: Mapped[int] = fk("questions.id", nullable=False)
    position: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="reserved")  # reserved | replaced
    reason: Mapped[str | None] = mapped_column(Text)
    replaced_by_question_id: Mapped[int | None] = fk("questions.id", index=False)
    allocated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    allocated_by_id: Mapped[int | None] = fk("users.id", index=False)


class QuestionFlag(IdMixin, TimestampMixin, Base):
    """An employee's report that a question they answered is wrong, unclear or otherwise faulty (spec §8).
    Every flag also opens a `question_flag` review-queue item; resolving the question (approve/block/archive from
    the quality view) resolves its open flags."""
    __tablename__ = "question_flags"
    __table_args__ = (UniqueConstraint("attempt_question_id", "user_id"), Index("ix_question_flags_created_at", "created_at"))
    question_id: Mapped[int] = fk("questions.id", nullable=False)
    attempt_id: Mapped[int | None] = fk("attempts.id", ondelete="CASCADE")
    attempt_question_id: Mapped[int | None] = fk("attempt_questions.id", ondelete="CASCADE", index=False)
    user_id: Mapped[int] = fk("users.id", nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="other")  # wrong_answer|unclear|outdated|typo|other
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open|resolved|dismissed
    review_item_id: Mapped[int | None] = fk("review_queue.id", index=False)
    resolved_by: Mapped[int | None] = fk("users.id", index=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(String(32))  # approved|blocked|archived|dismissed


class ExamTemplate(IdMixin, TimestampMixin, Base):
    """A reusable exam shape (questions, timing, difficulty mix, question types, scoring, security, default skills).
    scope: system (shipped with TALVO; editable, restorable, never deleted) | organization (shared by every exam
    manager) | personal (only its owner sees it). Every change adds an ExamTemplateVersion row; exams created from a
    template keep their own copy of the settings (and settings.template records the key and version used)."""
    __tablename__ = "exam_templates"
    __table_args__ = (Index("ix_exam_templates_scope_archived", "scope", "is_archived"),)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(16), default="organization")
    owner_id: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(32), default="general")
    icon: Mapped[str] = mapped_column(String(32), default="clipboard")
    description: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL", index=False)


class ExamTemplateVersion(IdMixin, Base):
    __tablename__ = "exam_template_versions"
    __table_args__ = (UniqueConstraint("template_id", "version"),)
    template_id: Mapped[int] = fk("exam_templates.id", ondelete="CASCADE", nullable=False)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(String(200))
    changed_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL", index=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
