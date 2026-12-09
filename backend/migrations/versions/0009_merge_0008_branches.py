"""Merge the 0008 branches (people/skills/learning/auth throttle + assessments/results/reviewer scope).

Revision ID: 0009
Revises: 0008a, 0008b
"""

revision = "0009"
down_revision = ("0008a", "0008b")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
