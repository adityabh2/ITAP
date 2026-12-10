from sqlalchemy import UniqueConstraint

from .base import *  # noqa: F401,F403


class ExpertiseTopic(IdMixin, TimestampMixin, Base):
    """A technology, tool or topic people say they work with ("AWS", "Linux"). `key` is the name lower-cased, so the
    same topic typed differently is one row. `suggested`: an administrator offers it to everyone."""
    __tablename__ = "expertise_topics"
    name: Mapped[str] = mapped_column(String(60))
    key: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    suggested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class UserTopic(IdMixin, TimestampMixin, Base):
    """A topic on a person's My Expertise list. A personal statement: never a verified skill or a proficiency."""
    __tablename__ = "user_topics"
    __table_args__ = (UniqueConstraint("user_id", "topic_id"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE", nullable=False)
    topic_id: Mapped[int] = fk("expertise_topics.id", ondelete="CASCADE", nullable=False)
    added_by: Mapped[int | None] = fk("users.id", ondelete="SET NULL")


class DepartmentTopic(IdMixin, TimestampMixin, Base):
    """A topic an administrator assigned to a whole department; suggested to its people, including later joiners."""
    __tablename__ = "department_topics"
    __table_args__ = (UniqueConstraint("department_id", "topic_id"),)
    department_id: Mapped[int] = fk("departments.id", ondelete="CASCADE", nullable=False)
    topic_id: Mapped[int] = fk("expertise_topics.id", ondelete="CASCADE", nullable=False)
