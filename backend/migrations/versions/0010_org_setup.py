"""organisation setup: profile fields, department code / parent hierarchy, designation code

* organizations: date_format, time_format, working_days, contact_email, contact_phone, website, address,
  setup_completed_at (all optional; filled in on the quick setup page /admin/setup)
* departments: code (unique per organisation when set), parent_id (self-reference; cycles rejected by the API)
* designations: code (unique per organisation when set)

Setup progress itself is derived from data (departments exist, employees exist, ...), not stored.

Revision ID: 0010
Revises: 0009
"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("organizations") as b:
        b.add_column(sa.Column("date_format", sa.String(length=32), nullable=True))
        b.add_column(sa.Column("time_format", sa.String(length=8), nullable=True))
        b.add_column(sa.Column("working_days", sa.JSON(), nullable=True))
        b.add_column(sa.Column("contact_email", sa.String(length=255), nullable=True))
        b.add_column(sa.Column("contact_phone", sa.String(length=32), nullable=True))
        b.add_column(sa.Column("website", sa.String(length=255), nullable=True))
        b.add_column(sa.Column("address", sa.Text(), nullable=True))
        b.add_column(sa.Column("setup_completed_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("departments") as b:
        b.add_column(sa.Column("code", sa.String(length=32), nullable=True))
        b.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_departments_parent_id_departments", "departments", ["parent_id"], ["id"])
        b.create_index("ix_departments_parent_id", ["parent_id"], unique=False)
        b.create_unique_constraint("uq_departments_organization_id_code", ["organization_id", "code"])
    with op.batch_alter_table("designations") as b:
        b.add_column(sa.Column("code", sa.String(length=32), nullable=True))
        b.create_unique_constraint("uq_designations_organization_id_code", ["organization_id", "code"])


def downgrade() -> None:
    with op.batch_alter_table("designations") as b:
        b.drop_constraint("uq_designations_organization_id_code", type_="unique")
        b.drop_column("code")
    with op.batch_alter_table("departments") as b:
        b.drop_constraint("uq_departments_organization_id_code", type_="unique")
        b.drop_index("ix_departments_parent_id")
        b.drop_constraint("fk_departments_parent_id_departments", type_="foreignkey")
        b.drop_column("parent_id")
        b.drop_column("code")
    with op.batch_alter_table("organizations") as b:
        for col in ("setup_completed_at", "address", "website", "contact_phone", "contact_email", "working_days",
                    "time_format", "date_format"):
            b.drop_column(col)
