"""A remark says what it is about: the examination or one interview.

Two new, empty columns. Reviews written before stay as they are: about the application as a whole.

Revision ID: 0035
Revises: 0034
"""
import sqlalchemy as sa
from alembic import op

revision, down_revision, branch_labels, depends_on = "0035", "0034", None, None


def upgrade() -> None:
    with op.batch_alter_table("candidate_reviews") as b:
        b.add_column(sa.Column("about", sa.String(16), nullable=True))
        b.add_column(sa.Column("interview_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_candidate_reviews_interview_id", "candidate_interviews", ["interview_id"], ["id"], ondelete="CASCADE")
        b.create_index("ix_candidate_reviews_interview_id", ["interview_id"])


def downgrade() -> None:
    with op.batch_alter_table("candidate_reviews") as b:
        b.drop_index("ix_candidate_reviews_interview_id")
        b.drop_constraint("fk_candidate_reviews_interview_id", type_="foreignkey")
        b.drop_column("interview_id")
        b.drop_column("about")
