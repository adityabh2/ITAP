"""flagged-activity review stages: an incident can be closed (Resolved) after it was classified (Reviewed)

Revision ID: 0016
Revises: 0015
"""
import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("proctoring_events") as t:
        t.add_column(sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("closed_by", sa.Integer(), sa.ForeignKey("users.id", name="fk_proctoring_events_closed_by"),
                               nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("proctoring_events") as t:
        t.drop_constraint("fk_proctoring_events_closed_by", type_="foreignkey")
        t.drop_column("closed_by")
        t.drop_column("closed_at")
