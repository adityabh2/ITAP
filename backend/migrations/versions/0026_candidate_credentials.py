"""Candidate usernames and passwords, and create requests that happen once

Revision ID: 0026
Revises: 0025
"""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def _fk(name, table, ondelete, nullable):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "candidate_credentials",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("application_id", "candidate_applications", "CASCADE", False),
        _fk("instance_id", "assessment_instances", "CASCADE", False),
        _fk("user_id", "users", "CASCADE", False),
        sa.Column("username", sa.String(40), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(200), nullable=False),
        sa.Column("reissue", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)), sa.Column("last_used_at", sa.DateTime(timezone=True)),
        _fk("email_job_id", "email_notification_jobs", "SET NULL", True), _fk("created_by", "users", "SET NULL", True))
    for col in ("application_id", "instance_id", "user_id", "email_job_id", "created_by"):
        op.create_index(f"ix_candidate_credentials_{col}", "candidate_credentials", [col])
    op.create_table(
        "idempotency_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(200), nullable=False, unique=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response", sa.JSON()))
    op.create_index("ix_idempotency_keys_started_at", "idempotency_keys", ["started_at"])


def downgrade() -> None:
    op.drop_table("idempotency_keys")
    op.drop_table("candidate_credentials")
