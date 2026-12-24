"""Enrollment by employee code, single-use candidate credentials, years and a description beside a declared skill.
Only new nullable columns and one new table; nothing that exists is changed.

Revision ID: 0032
Revises: 0031
"""
import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

NEW = {
    "employee_profiles": [("participates", sa.Boolean())],
    "candidate_credentials": [("expires_at", sa.DateTime(timezone=True)), ("used_at", sa.DateTime(timezone=True))],
    "user_topics": [("years", sa.Float()), ("note", sa.String(300))],
    "expertise_topics": [("reviewed_at", sa.DateTime(timezone=True))],
    "registration_requests": [("requested_designation_id", sa.Integer()), ("requested_designation_name", sa.String(150)),
                              ("on_roster", sa.Boolean())],
}


def upgrade() -> None:
    with op.batch_alter_table("onboarding_records") as b:  # a hired candidate's record remembers the application it came from
        b.add_column(sa.Column("application_id", sa.Integer(), nullable=True))
        b.create_index("ix_onboarding_records_application_id", ["application_id"])
    for table, columns in NEW.items():
        with op.batch_alter_table(table) as b:
            for name, kind in columns:
                b.add_column(sa.Column(name, kind, nullable=True))
    op.create_table(
        "enrollments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("employee_code", sa.String(64), nullable=False),
        sa.Column("on_roster", sa.Boolean(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("record_id", sa.Integer(), sa.ForeignKey("onboarding_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ticket_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("code_hash", sa.String(128), nullable=True),
        sa.Column("tries", sa.Integer(), nullable=False),
        sa.Column("code_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    for c in ("email", "user_id", "record_id"):
        op.create_index(f"ix_enrollments_{c}", "enrollments", [c])


def downgrade() -> None:
    op.drop_table("enrollments")
    with op.batch_alter_table("onboarding_records") as b:
        b.drop_index("ix_onboarding_records_application_id")
        b.drop_column("application_id")
    for table, columns in NEW.items():
        with op.batch_alter_table(table) as b:
            for name, _ in columns:
                b.drop_column(name)
