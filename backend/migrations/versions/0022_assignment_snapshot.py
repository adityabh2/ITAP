"""Each assignment remembers the person's department, designation and topics when they were assigned

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain nullable columns (no foreign keys): this is a record of how things were, kept even if the department or
    # designation is later renamed or removed. Existing rows stay empty and fall back to the person's current profile.
    with op.batch_alter_table("assessment_assignments") as t:
        t.add_column(sa.Column("department_id", sa.Integer(), nullable=True))
        t.add_column(sa.Column("designation_id", sa.Integer(), nullable=True))
        t.add_column(sa.Column("topic_skill_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("assessment_assignments") as t:
        t.drop_column("topic_skill_ids")
        t.drop_column("designation_id")
        t.drop_column("department_id")
