from .base import *  # noqa: F401,F403

MODULE_STATUSES = ["pending", "active", "paused", "archived"]


class WorkModule(IdMixin, TimestampMixin, Base):
    """An area of an employee's job (e.g. "Billing API"). Questions can be generated from a module and an
    assessment can give each person a paper drawn only from their own active modules."""
    __tablename__ = "work_modules"
    user_id: Mapped[int] = fk("users.id", nullable=False)  # owner
    department_id: Mapped[int | None] = fk("departments.id")
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    skill_id: Mapped[int | None] = fk("skills.id")
    topics: Mapped[list] = mapped_column(JSON, default=list)
    # Learning-module fields (migration 0006a): what the learner should be able to do afterwards, and optional
    # subtopics per topic ({topic name: [subtopic, ...]}).
    objectives: Mapped[str | None] = mapped_column(Text)
    subtopics: Mapped[dict | None] = mapped_column(JSON)
    # 0015: skills each topic teaches ({topic: [skill_id]}) and objectives as a list (the old text stays readable).
    topic_skills: Mapped[dict | None] = mapped_column(JSON)
    objectives_list: Mapped[list | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|active|paused|archived
    auto_generate: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    generation_requested: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[int | None] = fk("users.id")
    approved_by: Mapped[int | None] = fk("users.id")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
