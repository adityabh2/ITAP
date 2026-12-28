"""Taking an examination back from single people, and named campaigns that hold examinations.
Only new nullable columns and one new table; nothing that exists is changed.

Revision ID: 0033
Revises: 0032
"""
import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("assessment_assignments") as b:
        b.add_column(sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "exam_campaigns",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("targets", sa.JSON(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_exam_campaigns_created_by", "exam_campaigns", ["created_by"])
    with op.batch_alter_table("assessments") as b:
        b.add_column(sa.Column("exam_campaign_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_assessments_exam_campaign_id", "exam_campaigns", ["exam_campaign_id"], ["id"])
        b.create_index("ix_assessments_exam_campaign_id", ["exam_campaign_id"])


def downgrade() -> None:
    with op.batch_alter_table("assessments") as b:
        b.drop_index("ix_assessments_exam_campaign_id")
        b.drop_constraint("fk_assessments_exam_campaign_id", type_="foreignkey")
        b.drop_column("exam_campaign_id")
    op.drop_index("ix_exam_campaigns_created_by", "exam_campaigns")
    op.drop_table("exam_campaigns")
    with op.batch_alter_table("assessment_assignments") as b:
        b.drop_column("revoked_at")
