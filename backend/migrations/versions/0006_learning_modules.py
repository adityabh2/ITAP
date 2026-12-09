"""learning modules (objectives, subtopics, materials, skill mapping, assignments, progress) and skill intelligence
fields (target proficiency, difficulty, reassessment interval)

Revision ID: 0006a
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006a"
down_revision = "0005"
branch_labels = None
depends_on = None

_TS = [
    sa.Column("id", sa.Integer(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
]


def _ts():
    return [c.copy() for c in _TS]


def upgrade() -> None:
    op.add_column("work_modules", sa.Column("objectives", sa.Text(), nullable=True))
    op.add_column("work_modules", sa.Column("subtopics", sa.JSON(), nullable=True))
    op.add_column("skills", sa.Column("target_proficiency", sa.Integer(), nullable=True))
    op.add_column("skills", sa.Column("difficulty", sa.String(length=16), nullable=True))
    op.add_column("skills", sa.Column("reassessment_days", sa.Integer(), nullable=True))

    op.create_table(
        "module_skills",
        sa.Column("module_id", sa.Integer(), nullable=False),
        sa.Column("skill_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["module_id"], ["work_modules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("module_id", "skill_id"),
    )
    for col in ("module_id", "skill_id"):
        op.create_index(op.f(f"ix_module_skills_{col}"), "module_skills", [col], unique=False)

    op.create_table(
        "learning_materials",
        sa.Column("module_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("storage_key", sa.String(length=300), nullable=True),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("text_chars", sa.Integer(), server_default="0", nullable=False),
        sa.Column("uploaded_by", sa.Integer(), nullable=True),
        *_ts(),
        sa.ForeignKeyConstraint(["module_id"], ["work_modules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("module_id", "uploaded_by"):
        op.create_index(op.f(f"ix_learning_materials_{col}"), "learning_materials", [col], unique=False)

    op.create_table(
        "module_assignments",
        sa.Column("module_id", sa.Integer(), nullable=False),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("assigned_by", sa.Integer(), nullable=True),
        *_ts(),
        sa.ForeignKeyConstraint(["module_id"], ["work_modules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("module_id", "target_type", "target_id"),
    )
    for col in ("module_id", "target_id", "assigned_by"):
        op.create_index(op.f(f"ix_module_assignments_{col}"), "module_assignments", [col], unique=False)

    op.create_table(
        "learning_progress",
        sa.Column("module_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("percent", sa.Integer(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.Integer(), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        *_ts(),
        sa.ForeignKeyConstraint(["module_id"], ["work_modules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["verified_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("module_id", "user_id"),
    )
    for col in ("module_id", "user_id", "verified_by"):
        op.create_index(op.f(f"ix_learning_progress_{col}"), "learning_progress", [col], unique=False)


def downgrade() -> None:
    for table, cols in (("learning_progress", ("module_id", "user_id", "verified_by")),
                        ("module_assignments", ("module_id", "target_id", "assigned_by")),
                        ("learning_materials", ("module_id", "uploaded_by")),
                        ("module_skills", ("module_id", "skill_id"))):
        for col in cols:
            op.drop_index(op.f(f"ix_{table}_{col}"), table_name=table)
        op.drop_table(table)
    for col in ("reassessment_days", "difficulty", "target_proficiency"):
        op.drop_column("skills", col)
    op.drop_column("work_modules", "subtopics")
    op.drop_column("work_modules", "objectives")
