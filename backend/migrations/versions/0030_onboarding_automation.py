"""HR onboarding records, resumes and their skills, assessment rules. New tables only: nothing existing changes.

Revision ID: 0030
Revises: 0029
"""
import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def _fk(name, table, ondelete=None, nullable=True):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def _dt(name, nullable=True):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _stamps():
    return [sa.Column(n, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False) for n in ("created_at", "updated_at")]


def _index(table, *cols):
    for c in cols:
        op.create_index(f"ix_{table}_{c}", table, [c])


def upgrade() -> None:
    op.create_table(
        "onboarding_records", sa.Column("id", sa.Integer(), primary_key=True), _fk("organization_id", "organizations", nullable=False),
        sa.Column("full_name", sa.String(200)), sa.Column("email", sa.String(255)), sa.Column("employee_code", sa.String(64)),
        sa.Column("phone", sa.String(32)), _fk("department_id", "departments", "SET NULL"), _fk("designation_id", "designations", "SET NULL"),
        _fk("manager_id", "users", "SET NULL"), sa.Column("joining_date", sa.Date()), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("error", sa.Text()), sa.Column("note", sa.Text()), _fk("user_id", "users", "SET NULL"), _fk("created_by", "users", "SET NULL"),
        _fk("submitted_by", "users", "SET NULL"), _fk("approved_by", "users", "SET NULL"), _dt("approved_at"), _dt("activated_at"), *_stamps())
    _index("onboarding_records", "organization_id", "email", "employee_code", "department_id", "designation_id", "manager_id", "status",
           "user_id", "created_by", "submitted_by", "approved_by")
    op.create_table(
        "resumes", sa.Column("id", sa.Integer(), primary_key=True), _fk("organization_id", "organizations", nullable=False),
        sa.Column("purpose", sa.String(12), nullable=False), _fk("record_id", "onboarding_records", "CASCADE"),
        _fk("job_id", "job_openings", "CASCADE"), _fk("candidate_id", "candidates", "CASCADE"),
        sa.Column("filename", sa.String(200), nullable=False), sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False), sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(200)), sa.Column("status", sa.String(12), nullable=False), sa.Column("error", sa.Text()),
        sa.Column("tries", sa.Integer(), nullable=False), _dt("started_at"), _dt("processed_at"), sa.Column("method", sa.String(12)),
        sa.Column("data", sa.JSON()), _fk("uploaded_by", "users", "SET NULL"), *_stamps())
    _index("resumes", "organization_id", "record_id", "job_id", "candidate_id", "sha256", "status", "uploaded_by")
    op.create_table(
        "resume_skills", sa.Column("id", sa.Integer(), primary_key=True), _fk("resume_id", "resumes", "CASCADE", False),
        _fk("skill_id", "skills", "SET NULL"), sa.Column("name", sa.String(150), nullable=False), sa.Column("source", sa.String(12), nullable=False),
        sa.Column("evidence", sa.Text()), sa.Column("context", sa.String(300)), sa.Column("level", sa.Integer()),
        sa.Column("confidence", sa.String(8), nullable=False), sa.Column("status", sa.String(10), nullable=False),
        _fk("reviewed_by", "users", "SET NULL"), _dt("reviewed_at"), *_stamps(), sa.UniqueConstraint("resume_id", "name"))
    _index("resume_skills", "resume_id", "skill_id", "status", "reviewed_by")
    op.create_table(
        "assessment_rules", sa.Column("id", sa.Integer(), primary_key=True), _fk("organization_id", "organizations", nullable=False),
        sa.Column("name", sa.String(150), nullable=False), sa.Column("trigger", sa.String(12), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("needs_approval", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("targets", sa.JSON(), nullable=False), sa.Column("config", sa.JSON(), nullable=False), _dt("active_from", False),
        _fk("created_by", "users", "SET NULL"), *_stamps())
    _index("assessment_rules", "organization_id", "created_by")
    op.create_table(
        "assessment_runs", sa.Column("id", sa.Integer(), primary_key=True), _fk("rule_id", "assessment_rules", "CASCADE", False),
        sa.Column("period_key", sa.String(32), nullable=False), sa.Column("status", sa.String(16), nullable=False), _dt("opens_at"),
        _dt("closes_at"), sa.Column("message", sa.Text()), sa.Column("check", sa.JSON()), _dt("checked_at"),
        sa.Column("assessment_id", sa.Integer()), sa.Column("campaign_id", sa.Integer()), sa.Column("tries", sa.Integer(), nullable=False),
        _fk("decided_by", "users", "SET NULL"), _dt("decided_at"), _dt("published_at"), *_stamps(), sa.UniqueConstraint("rule_id", "period_key"))
    _index("assessment_runs", "rule_id", "status", "decided_by")
    op.create_table(
        "assessment_run_people", sa.Column("id", sa.Integer(), primary_key=True), _fk("run_id", "assessment_runs", "CASCADE", False),
        _fk("user_id", "users", "CASCADE", False), sa.Column("included", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.UniqueConstraint("run_id", "user_id"))
    _index("assessment_run_people", "run_id", "user_id")


def downgrade() -> None:
    for t in ("assessment_run_people", "assessment_runs", "assessment_rules", "resume_skills", "resumes", "onboarding_records"):
        op.drop_table(t)
