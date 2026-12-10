"""My Expertise: topics people work with, per person and per department

Revision ID: 0021
Revises: 0020
"""
import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

_ts = lambda: [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),  # noqa: E731
               sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "expertise_topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("suggested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts())
    op.create_index("ix_expertise_topics_key", "expertise_topics", ["key"], unique=True)
    op.create_index("ix_expertise_topics_created_by", "expertise_topics", ["created_by"])
    op.create_table(
        "user_topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("expertise_topics.id", ondelete="CASCADE"), nullable=False),
        sa.Column("added_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        *_ts(), sa.UniqueConstraint("user_id", "topic_id"))
    for col in ("user_id", "topic_id", "added_by"):
        op.create_index(f"ix_user_topics_{col}", "user_topics", [col])
    op.create_table(
        "department_topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("department_id", sa.Integer(), sa.ForeignKey("departments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("expertise_topics.id", ondelete="CASCADE"), nullable=False),
        *_ts(), sa.UniqueConstraint("department_id", "topic_id"))
    for col in ("department_id", "topic_id"):
        op.create_index(f"ix_department_topics_{col}", "department_topics", [col])


def downgrade() -> None:
    op.drop_table("department_topics")
    op.drop_table("user_topics")
    op.drop_table("expertise_topics")
