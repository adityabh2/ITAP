"""Three indexes the models declare that no earlier migration created

Revision ID: 0027
Revises: 0026
"""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

INDEXES = (("ix_learning_snapshots_module_id", "learning_snapshots", "module_id"),
           ("ix_learning_snapshots_user_id", "learning_snapshots", "user_id"),
           ("ix_module_assignments_removed_by", "module_assignments", "removed_by"))


def upgrade() -> None:
    for name, table, column in INDEXES:
        op.create_index(name, table, [column], if_not_exists=True)


def downgrade() -> None:
    for name, table, _ in INDEXES:
        op.drop_index(name, table, if_exists=True)
