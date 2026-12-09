"""server-side idle timeout: users.last_seen_at

* users.last_seen_at - last authenticated request (written at most once a minute by core.security.enforce_idle);
  tokens idle longer than IDLE_MINUTES (default 60) are refused with 401 ``session_idle``.

Revision ID: 0012
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.drop_column("last_seen_at")
