"""How well a person says they know a topic on their My Expertise list

Revision ID: 0029
Revises: 0028
"""
import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_topics", sa.Column("level", sa.SmallInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_topics", "level")
