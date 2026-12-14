"""Recruitment: job openings, their skills, candidates, applications, pipeline history and reviews

Revision ID: 0023
Revises: 0022
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

_ts = lambda: [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),  # noqa: E731
               sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def _fk(name, table, ondelete=None, nullable=True):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "job_openings",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("organization_id", "organizations", nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        _fk("department_id", "departments", "SET NULL"), _fk("designation_id", "designations", "SET NULL"),
        sa.Column("description", sa.Text()), sa.Column("location", sa.String(150)), sa.Column("experience", sa.String(100)),
        sa.Column("employment_type", sa.String(40)),
        sa.Column("openings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("closes_on", sa.Date()),
        _fk("hiring_manager_id", "users", "SET NULL"),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        _fk("created_by", "users", "SET NULL"), *_ts())
    for col in ("organization_id", "department_id", "designation_id", "hiring_manager_id", "status", "created_by"):
        op.create_index(f"ix_job_openings_{col}", "job_openings", [col])
    op.create_table(
        "job_skill_requirements",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("job_id", "job_openings", "CASCADE", False), _fk("skill_id", "skills", "CASCADE", False),
        sa.Column("importance", sa.String(12), nullable=False, server_default="required"),
        sa.Column("weight", sa.Float(), nullable=False, server_default="1"),
        sa.UniqueConstraint("job_id", "skill_id"))
    for col in ("job_id", "skill_id"):
        op.create_index(f"ix_job_skill_requirements_{col}", "job_skill_requirements", [col])
    op.create_table(
        "candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("organization_id", "organizations", nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False), sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(40)), sa.Column("experience", sa.String(200)),
        _fk("user_id", "users", "SET NULL"), _fk("created_by", "users", "SET NULL"), *_ts(),
        sa.UniqueConstraint("organization_id", "email"))
    for col in ("organization_id", "email", "user_id", "created_by"):
        op.create_index(f"ix_candidates_{col}", "candidates", [col])
    op.create_table(
        "candidate_applications",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("candidate_id", "candidates", "CASCADE", False), _fk("job_id", "job_openings", "CASCADE", False),
        sa.Column("stage", sa.String(24), nullable=False, server_default="applied"), *_ts(),
        sa.UniqueConstraint("candidate_id", "job_id"))
    for col in ("candidate_id", "job_id", "stage"):
        op.create_index(f"ix_candidate_applications_{col}", "candidate_applications", [col])
    op.create_table(
        "candidate_stage_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("application_id", "candidate_applications", "CASCADE", False),
        sa.Column("from_stage", sa.String(24)), sa.Column("to_stage", sa.String(24), nullable=False),
        _fk("actor_id", "users", "SET NULL"), sa.Column("note", sa.Text()),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False))
    for col in ("application_id", "actor_id"):
        op.create_index(f"ix_candidate_stage_history_{col}", "candidate_stage_history", [col])
    op.create_table(
        "candidate_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("application_id", "candidate_applications", "CASCADE", False), _fk("reviewer_id", "users", "SET NULL"),
        sa.Column("recommendation", sa.String(16)), sa.Column("comment", sa.Text()), *_ts())
    for col in ("application_id", "reviewer_id"):
        op.create_index(f"ix_candidate_reviews_{col}", "candidate_reviews", [col])


def downgrade() -> None:
    for t in ("candidate_reviews", "candidate_stage_history", "candidate_applications", "candidates",
              "job_skill_requirements", "job_openings"):
        op.drop_table(t)
