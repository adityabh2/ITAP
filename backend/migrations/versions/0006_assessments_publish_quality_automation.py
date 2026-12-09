"""assessment publication time and lifecycle (assessment_instances.publish_at/published_at, assessments.validation),
module snapshot on attempt questions, employee question flags (question_flags), manual job runs
(job_runs.trigger/requested_by)

Revision ID: 0006b
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006b"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("assessment_instances", sa.Column("publish_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("assessment_instances", sa.Column("published_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_assessment_instances_publish_at"), "assessment_instances", ["publish_at"], unique=False)
    # Existing sessions were visible as soon as they were created: keep it that way.
    op.execute("UPDATE assessment_instances SET publish_at = created_at, published_at = created_at "
               "WHERE publish_at IS NULL")

    op.add_column("assessments", sa.Column("validation", sa.JSON(), nullable=True))

    op.add_column("attempt_questions", sa.Column("module_id", sa.Integer(), nullable=True))
    op.execute("UPDATE attempt_questions SET module_id = (SELECT q.module_id FROM questions q "
               "WHERE q.id = attempt_questions.question_id)")

    op.add_column("job_runs", sa.Column("trigger", sa.String(length=16), nullable=True))
    op.add_column("job_runs", sa.Column("requested_by", sa.Integer(), nullable=True))

    op.create_table(
        "question_flags",
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("attempt_id", sa.Integer(), nullable=True),
        sa.Column("attempt_question_id", sa.Integer(), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("review_item_id", sa.Integer(), nullable=True),
        sa.Column("resolved_by", sa.Integer(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.String(length=32), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
        sa.ForeignKeyConstraint(["attempt_id"], ["attempts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["attempt_question_id"], ["attempt_questions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["review_item_id"], ["review_queue.id"]),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("attempt_question_id", "user_id"),
    )
    for col in ("question_id", "attempt_id", "user_id", "status"):
        op.create_index(op.f(f"ix_question_flags_{col}"), "question_flags", [col], unique=False)


def downgrade() -> None:
    for col in ("question_id", "attempt_id", "user_id", "status"):
        op.drop_index(op.f(f"ix_question_flags_{col}"), table_name="question_flags")
    op.drop_table("question_flags")
    op.drop_column("job_runs", "requested_by")
    op.drop_column("job_runs", "trigger")
    op.drop_column("attempt_questions", "module_id")
    op.drop_column("assessments", "validation")
    op.drop_index(op.f("ix_assessment_instances_publish_at"), table_name="assessment_instances")
    op.drop_column("assessment_instances", "published_at")
    op.drop_column("assessment_instances", "publish_at")
