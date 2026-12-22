"""The product is called TALVO: refresh the name in text the application itself wrote

Only rows the application shipped are touched. Names of tables, keys, exams, people and anything typed by an
administrator stay as they are. E-mail templates and the sender name are refreshed by ensure_templates.

Revision ID: 0025
Revises: 0024
"""
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def _swap(old: str, new: str) -> None:
    op.execute(f"UPDATE exam_templates SET description = REPLACE(description, '{old}', '{new}') WHERE scope = 'system'")
    op.execute(f"UPDATE exam_template_versions SET note = REPLACE(note, 'Shipped with {old}', 'Shipped with {new}') "
               f"WHERE note LIKE 'Shipped with {old}%'")
    op.execute(f"UPDATE notifications SET title = 'Welcome to {new}' WHERE title = 'Welcome to {old}'")


def upgrade() -> None:
    _swap("ITAP", "TALVO")


def downgrade() -> None:
    _swap("TALVO", "ITAP")
