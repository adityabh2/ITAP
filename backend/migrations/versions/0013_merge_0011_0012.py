"""merge the integrity (0011) and session-idle (0012) branches

Revision ID: 0013
Revises: 0011, 0012
"""
revision = "0013"
down_revision = ("0011", "0012")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
