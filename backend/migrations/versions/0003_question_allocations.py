"""question allocations for unique (zero-overlap) exam papers

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "question_allocations",
        sa.Column("instance_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("replaced_by_question_id", sa.Integer(), nullable=True),
        sa.Column("allocated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("allocated_by_id", sa.Integer(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["instance_id"], ["assessment_instances.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["replaced_by_question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["allocated_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("instance_id", "question_id"),
    )
    op.create_index("ix_question_allocations_paper", "question_allocations",
                    ["instance_id", "user_id", "attempt_no"], unique=False)
    op.create_index(op.f("ix_question_allocations_user_id"), "question_allocations", ["user_id"], unique=False)
    op.create_index(op.f("ix_question_allocations_question_id"), "question_allocations", ["question_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_question_allocations_question_id"), table_name="question_allocations")
    op.drop_index(op.f("ix_question_allocations_user_id"), table_name="question_allocations")
    op.drop_index("ix_question_allocations_paper", table_name="question_allocations")
    op.drop_table("question_allocations")
