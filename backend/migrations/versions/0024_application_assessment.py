"""An application remembers which assessment and session the candidate was invited to

Revision ID: 0024
Revises: 0023
"""
import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Plain nullable columns: a record of the link, kept if the assessment is later removed.
    with op.batch_alter_table("candidate_applications") as t:
        t.add_column(sa.Column("assessment_id", sa.Integer(), nullable=True))
        t.add_column(sa.Column("instance_id", sa.Integer(), nullable=True))
    op.create_index("ix_candidate_applications_instance_id", "candidate_applications", ["instance_id"])


def downgrade() -> None:
    op.drop_index("ix_candidate_applications_instance_id", table_name="candidate_applications")
    with op.batch_alter_table("candidate_applications") as t:
        t.drop_column("instance_id")
        t.drop_column("assessment_id")
