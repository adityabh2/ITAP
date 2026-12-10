"""a temporary password an administrator set can be looked up again until the person changes it

Stored encrypted with ENCRYPTION_KEY; cleared when the person chooses their own password or is deleted.

Revision ID: 0020
Revises: 0019
"""
import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("temp_password_encrypted", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.drop_column("temp_password_encrypted")
