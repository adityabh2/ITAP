"""assessment area: questions.source_ref (source reference of generated questions) and indexes for the new list
filters/sorts (assessments.kind, questions.source, attempts.submitted_at, question_flags.created_at,
review_queue.created_at); proctoring_events.severity/duration_ms/recovered_at (incident severity, interruption
duration, recovery time); data: the built-in Assessment Reviewer role (exam_reviewer) loses employees.view
(reviewers are assignment-scoped and have no directory access). Custom roles are untouched.

Revision ID: 0008b
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008b"
down_revision = "0007"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_assessments_kind", "assessments", ["kind"]),
    ("ix_questions_source", "questions", ["source"]),
    ("ix_attempts_submitted_at", "attempts", ["submitted_at"]),
    ("ix_question_flags_created_at", "question_flags", ["created_at"]),
    ("ix_review_queue_created_at", "review_queue", ["created_at"]),
]


def upgrade() -> None:
    op.add_column("questions", sa.Column("source_ref", sa.JSON(), nullable=True))
    op.add_column("proctoring_events", sa.Column("severity", sa.String(length=16), nullable=True))
    op.add_column("proctoring_events", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column("proctoring_events", sa.Column("recovered_at", sa.DateTime(timezone=True), nullable=True))
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols, unique=False, if_not_exists=True)
    # Idempotent: deletes nothing when the grant is already gone; only the built-in exam_reviewer role is changed.
    op.execute("DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE code = 'exam_reviewer') "
               "AND permission_id IN (SELECT id FROM permissions WHERE code = 'employees.view')")


def downgrade() -> None:
    op.execute("INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r, permissions p "
               "WHERE r.code = 'exam_reviewer' AND p.code = 'employees.view' AND NOT EXISTS (SELECT 1 FROM "
               "role_permissions rp WHERE rp.role_id = r.id AND rp.permission_id = p.id)")
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
    op.drop_column("proctoring_events", "recovered_at")
    op.drop_column("proctoring_events", "duration_ms")
    op.drop_column("proctoring_events", "severity")
    op.drop_column("questions", "source_ref")
