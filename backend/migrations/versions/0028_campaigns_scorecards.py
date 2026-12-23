"""Campaigns with progress, interviews and skill ratings for candidates

Revision ID: 0028
Revises: 0027
"""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def _fk(name, table, ondelete, nullable=True):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def _stamps():
    return [sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False) for n in ("created_at", "updated_at")]


def _index(table, *cols):
    for c in cols:
        op.create_index(f"ix_{table}_{c}", table, [c])


def upgrade() -> None:
    op.add_column("organization_settings", sa.Column("unique_papers_default", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False), sa.Column("status", sa.String(16), nullable=False),
        *[sa.Column(n, sa.Integer(), nullable=False, server_default="0")
          for n in ("total", "accounts", "assignments", "papers", "credentials", "tries")],
        _fk("job_id", "job_openings", "CASCADE"),
        sa.Column("assessment_id", sa.Integer()), sa.Column("instance_id", sa.Integer()),
        *[sa.Column(n, sa.DateTime(timezone=True)) for n in ("next_try_at", "heartbeat_at", "finished_at")],
        sa.Column("error", sa.Text()), sa.Column("secrets_enc", sa.Text()), _fk("created_by", "users", "SET NULL"), *_stamps())
    _index("campaigns", "status", "job_id", "created_by")
    op.add_column("candidate_applications", sa.Column("campaign_id", sa.Integer(), nullable=True))
    op.create_foreign_key("candidate_applications_campaign_id_fkey", "candidate_applications", "campaigns", ["campaign_id"], ["id"], ondelete="SET NULL")
    _index("candidate_applications", "campaign_id")
    op.create_table(
        "candidate_interviews",
        sa.Column("id", sa.Integer(), primary_key=True), _fk("application_id", "candidate_applications", "CASCADE", False),
        sa.Column("title", sa.String(120), nullable=False), sa.Column("scheduled_at", sa.DateTime(timezone=True)),
        sa.Column("location", sa.String(300)), sa.Column("status", sa.String(16), nullable=False), sa.Column("outcome", sa.String(16)),
        sa.Column("notes", sa.Text()), _fk("created_by", "users", "SET NULL"), *_stamps())
    _index("candidate_interviews", "application_id", "created_by")
    op.create_table(
        "candidate_skill_ratings",
        sa.Column("id", sa.Integer(), primary_key=True), _fk("application_id", "candidate_applications", "CASCADE", False),
        _fk("skill_id", "skills", "CASCADE", False), _fk("reviewer_id", "users", "SET NULL"),
        sa.Column("rating", sa.Integer(), nullable=False), sa.Column("comment", sa.Text()), sa.Column("evidence", sa.Text()), *_stamps(),
        sa.UniqueConstraint("application_id", "skill_id", "reviewer_id"))
    _index("candidate_skill_ratings", "application_id", "skill_id", "reviewer_id")


def downgrade() -> None:
    op.drop_table("candidate_skill_ratings")
    op.drop_table("candidate_interviews")
    op.drop_constraint("candidate_applications_campaign_id_fkey", "candidate_applications", type_="foreignkey")
    op.drop_column("candidate_applications", "campaign_id")
    op.drop_table("campaigns")
    op.drop_column("organization_settings", "unique_papers_default")
