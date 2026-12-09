"""monthly review summary (draft -> manager-approved text), recommended development plans (source, target and
next-assessment dates, recommendation snapshot, approval), recommended learning module on development activities,
and the spec role display names.

Existing organisation weights are deliberately NOT changed: new installations get the recommended defaults
(assessments 35 / skills 25 / work 25 / goals 15 / learning 0) from bootstrap, and administrators of existing
installations apply them explicitly with POST /api/performance/weights/reset-defaults.

Revision ID: 0006c
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006c"
down_revision = "0005"
branch_labels = None
depends_on = None

# code -> (old built-in name, new display name). Only rows still carrying the old built-in name are renamed, so a
# name an administrator customised is left alone.
ROLE_NAMES = {
    "super_admin": ("Super Admin", "Super Administrator"),
    "org_admin": ("Organization Admin", "Administrator"),
    "team_lead": ("Team Lead", "Manager"),
    "exam_reviewer": ("Examination Reviewer", "Assessment Reviewer"),
}


def upgrade() -> None:
    with op.batch_alter_table("monthly_performance_reviews") as b:
        b.add_column(sa.Column("summary_status", sa.String(length=16), nullable=False, server_default="none"))
        b.add_column(sa.Column("summary_source", sa.String(length=16), nullable=True))
        b.add_column(sa.Column("summary_draft", sa.Text(), nullable=True))
        b.add_column(sa.Column("summary_text", sa.Text(), nullable=True))
        b.add_column(sa.Column("summary_generated_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("summary_approved_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("summary_approved_at", sa.DateTime(timezone=True), nullable=True))
        b.create_foreign_key("fk_monthly_performance_reviews_summary_approved_by_users", "users",
                             ["summary_approved_by"], ["id"])

    with op.batch_alter_table("development_plans") as b:
        b.add_column(sa.Column("source", sa.String(length=24), nullable=False, server_default="manual"))
        b.add_column(sa.Column("target_date", sa.Date(), nullable=True))
        b.add_column(sa.Column("next_assessment_date", sa.Date(), nullable=True))
        b.add_column(sa.Column("recommendation", sa.JSON(), nullable=True))
        b.add_column(sa.Column("approved_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        b.create_foreign_key("fk_development_plans_approved_by_users", "users", ["approved_by"], ["id"])

    with op.batch_alter_table("development_activities") as b:
        b.add_column(sa.Column("module_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_development_activities_module_id_work_modules", "work_modules", ["module_id"], ["id"])
    op.create_index(op.f("ix_development_activities_module_id"), "development_activities", ["module_id"], unique=False)

    roles = sa.table("roles", sa.column("code", sa.String), sa.column("name", sa.String))
    for code, (old, new) in ROLE_NAMES.items():
        op.execute(roles.update().where(roles.c.code == code, roles.c.name == old).values(name=new))


def downgrade() -> None:
    roles = sa.table("roles", sa.column("code", sa.String), sa.column("name", sa.String))
    for code, (old, new) in ROLE_NAMES.items():
        op.execute(roles.update().where(roles.c.code == code, roles.c.name == new).values(name=old))

    op.drop_index(op.f("ix_development_activities_module_id"), table_name="development_activities")
    with op.batch_alter_table("development_activities") as b:
        b.drop_constraint("fk_development_activities_module_id_work_modules", type_="foreignkey")
        b.drop_column("module_id")

    with op.batch_alter_table("development_plans") as b:
        b.drop_constraint("fk_development_plans_approved_by_users", type_="foreignkey")
        for col in ("approved_at", "approved_by", "recommendation", "next_assessment_date", "target_date", "source"):
            b.drop_column(col)

    with op.batch_alter_table("monthly_performance_reviews") as b:
        b.drop_constraint("fk_monthly_performance_reviews_summary_approved_by_users", type_="foreignkey")
        for col in ("summary_approved_at", "summary_approved_by", "summary_generated_at", "summary_text",
                    "summary_draft", "summary_source", "summary_status"):
            b.drop_column(col)
