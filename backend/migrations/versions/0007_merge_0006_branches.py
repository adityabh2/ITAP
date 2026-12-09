"""merge the three 0006 branches (learning modules, assessment lifecycle/quality/automation, performance v2)

The three features were built in parallel from 0005; this revision joins them so `alembic upgrade head` works.

Revision ID: 0007
Revises: 0006a, 0006b, 0006c
"""

revision = "0007"
down_revision = ("0006a", "0006b", "0006c")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
