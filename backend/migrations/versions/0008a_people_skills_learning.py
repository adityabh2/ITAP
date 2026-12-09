"""people / skills / learning: material-view progress tracking and indexes for the paginated list filters and sorts

* auth_throttle - shared sign-in rate limiting / account cool-down counters (all API processes)
* learning_progress.viewed_material_ids / last_accessed_at - opening a material persists progress
* indexes for new filter / sort columns (employees joining date, registration status / date, skill difficulty,
  e-mail outbox template / creation date, notifications per user by time, learning progress per module)

Revision ID: 0008a
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008a"
down_revision = "0007"
branch_labels = None
depends_on = None

# (name, table, columns) - names follow SQLAlchemy's ix_<table>_<column> for single-column `index=True` columns.
_INDEXES = [
    ("ix_employee_profiles_joining_date", "employee_profiles", ["joining_date"]),
    ("ix_registration_requests_status", "registration_requests", ["status"]),
    ("ix_registration_requests_created_at", "registration_requests", ["created_at"]),
    ("ix_skills_difficulty", "skills", ["difficulty"]),
    ("ix_email_notification_jobs_template_code", "email_notification_jobs", ["template_code"]),
    ("ix_email_notification_jobs_created_at", "email_notification_jobs", ["created_at"]),
    ("ix_notifications_user_id_at", "notifications", ["user_id", "at"]),
    ("ix_learning_progress_module_status", "learning_progress", ["module_id", "status"]),
]


def upgrade() -> None:
    op.create_table(
        "auth_throttle",
        sa.Column("key", sa.String(length=300), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(op.f("ix_auth_throttle_window_start"), "auth_throttle", ["window_start"], unique=False)
    op.add_column("learning_progress", sa.Column("viewed_material_ids", sa.JSON(), nullable=True))
    op.add_column("learning_progress", sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True))
    for name, table, cols in _INDEXES:
        op.create_index(name, table, cols, unique=False)


def downgrade() -> None:
    for name, table, _ in reversed(_INDEXES):
        op.drop_index(name, table_name=table)
    op.drop_column("learning_progress", "last_accessed_at")
    op.drop_column("learning_progress", "viewed_material_ids")
    op.drop_index(op.f("ix_auth_throttle_window_start"), table_name="auth_throttle")
    op.drop_table("auth_throttle")
