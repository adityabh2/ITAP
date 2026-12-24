from sqlalchemy import SmallInteger, UniqueConstraint

from .base import *  # noqa: F401,F403


class ExpertiseTopic(IdMixin, TimestampMixin, Base):
    """A technology, tool or topic people say they work with ("AWS", "Linux"). `key` is the name lower-cased, so the
    same topic typed differently is one row. `suggested`: an administrator offers it to everyone."""
    __tablename__ = "expertise_topics"
    name: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    suggested: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # decided whether it belongs in the catalogue (0032)
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class UserTopic(IdMixin, TimestampMixin, Base):
    """A topic on a person's My Expertise list. A personal statement: never a verified skill. `level` is the person's own
    word for how well they know it (1 basic, 2 good, 3 strong), or null when they did not say."""
    __tablename__ = "user_topics"
    __table_args__ = (UniqueConstraint("user_id", "topic_id"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    topic_id: Mapped[int] = fk("expertise_topics.id", ondelete="CASCADE", nullable=False)
    added_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")
    level: Mapped[int | None] = mapped_column(SmallInteger)
    years: Mapped[float | None] = mapped_column(Float)  # migration 0032
    note: Mapped[str | None] = mapped_column(String(300))  # what they did with it, in their own words


class DepartmentTopic(IdMixin, TimestampMixin, Base):
    """A topic an administrator assigned to a whole department; suggested to its people, including later joiners."""
    __tablename__ = "department_topics"
    __table_args__ = (UniqueConstraint("department_id", "topic_id"),)
    department_id: Mapped[int] = fk("departments.id", ondelete="CASCADE", nullable=False)
    topic_id: Mapped[int] = fk("expertise_topics.id", ondelete="CASCADE", nullable=False)
