"""persistent worker job log (job_runs), runtime key/value state (system_state, holds the worker heartbeat) and
the per-save answer history of examination attempts (attempt_answer_history)

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "job_runs",
        sa.Column("job", sa.String(length=64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("processed", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("job", "started_at", "status"):
        op.create_index(op.f(f"ix_job_runs_{col}"), "job_runs", [col], unique=False)

    op.create_table(
        "system_state",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "attempt_answer_history",
        sa.Column("attempt_id", sa.Integer(), nullable=False),
        sa.Column("attempt_question_id", sa.Integer(), nullable=True),
        sa.Column("question_id", sa.Integer(), nullable=True),
        sa.Column("selected_option_ids", sa.JSON(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["attempt_id"], ["attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["attempt_question_id"], ["attempt_questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("attempt_id", "attempt_question_id"):
        op.create_index(op.f(f"ix_attempt_answer_history_{col}"), "attempt_answer_history", [col], unique=False)


def downgrade() -> None:
    for col in ("attempt_id", "attempt_question_id"):
        op.drop_index(op.f(f"ix_attempt_answer_history_{col}"), table_name="attempt_answer_history")
    op.drop_table("attempt_answer_history")
    op.drop_table("system_state")
    for col in ("job", "started_at", "status"):
        op.drop_index(op.f(f"ix_job_runs_{col}"), table_name="job_runs")
    op.drop_table("job_runs")
