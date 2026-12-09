"""simple modules workflow: material processing status, topic skills, assignment history, reading progress,
module-assessment outcome and monthly learning snapshots

Revision ID: 0015
Revises: 0014
"""
import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("learning_materials") as t:
        t.add_column(sa.Column("status", sa.String(16), nullable=True))
        t.add_column(sa.Column("error", sa.Text(), nullable=True))
        t.add_column(sa.Column("headings", sa.JSON(), nullable=True))
        t.add_column(sa.Column("sections", sa.JSON(), nullable=True))
        t.add_column(sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_learning_materials_status", "learning_materials", ["status"])
    with op.batch_alter_table("work_modules") as t:
        t.add_column(sa.Column("topic_skills", sa.JSON(), nullable=True))
        t.add_column(sa.Column("objectives_list", sa.JSON(), nullable=True))
    with op.batch_alter_table("module_assignments") as t:
        t.add_column(sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("removed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    with op.batch_alter_table("learning_progress") as t:
        t.add_column(sa.Column("material_progress", sa.JSON(), nullable=True))
        t.add_column(sa.Column("topic_completed", sa.JSON(), nullable=True))
        t.add_column(sa.Column("passed_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("assessment", sa.JSON(), nullable=True))
    op.create_table(
        "learning_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("module_id", sa.Integer(), sa.ForeignKey("work_modules.id", ondelete="CASCADE"), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("learning_percent", sa.Integer(), nullable=False),
        sa.Column("best_score", sa.Float(), nullable=True),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "module_id", "month"),
    )
    op.create_index("ix_learning_snapshots_month", "learning_snapshots", ["month"])
    # Existing materials: links and files with text are ready; files without text failed (same as processing.py).
    op.execute("UPDATE learning_materials SET status = 'ready' WHERE status IS NULL AND kind = 'url'")
    op.execute("UPDATE learning_materials SET status = 'ready' WHERE status IS NULL AND text_chars > 0")
    op.execute("UPDATE learning_materials SET status = 'failed', error = 'No text was extracted from this file' "
               "WHERE status IS NULL")


def downgrade() -> None:
    op.drop_index("ix_learning_snapshots_month", table_name="learning_snapshots")
    op.drop_table("learning_snapshots")
    with op.batch_alter_table("learning_progress") as t:
        for c in ("assessment", "passed_at", "topic_completed", "material_progress"):
            t.drop_column(c)
    with op.batch_alter_table("module_assignments") as t:
        t.drop_column("removed_by")
        t.drop_column("removed_at")
    with op.batch_alter_table("work_modules") as t:
        t.drop_column("objectives_list")
        t.drop_column("topic_skills")
    op.drop_index("ix_learning_materials_status", table_name="learning_materials")
    with op.batch_alter_table("learning_materials") as t:
        for c in ("processed_at", "processing_started_at", "sections", "headings", "error", "status"):
            t.drop_column(c)
