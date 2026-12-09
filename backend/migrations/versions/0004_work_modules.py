"""work modules, generated questions (questions.module_id / questions.source) and the modules.manage permission

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# Existing databases: modules.manage goes to every role that already manages the question bank plus the department
# head and team lead roles (new databases get the same grants from bootstrap's ROLE_DEFS).


def upgrade() -> None:
    op.create_table(
        "work_modules",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("skill_id", sa.Integer(), nullable=True),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("auto_generate", sa.Integer(), server_default="0", nullable=False),
        sa.Column("generation_requested", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("approved_by", sa.Integer(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"]),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for col in ("user_id", "department_id", "skill_id", "status", "created_by", "approved_by"):
        op.create_index(op.f(f"ix_work_modules_{col}"), "work_modules", [col], unique=False)

    op.add_column("questions", sa.Column("module_id", sa.Integer(), nullable=True))
    op.add_column("questions", sa.Column("source", sa.String(length=16), server_default="manual", nullable=False))
    op.create_index(op.f("ix_questions_module_id"), "questions", ["module_id"], unique=False)
    op.create_foreign_key("fk_questions_module_id_work_modules", "questions", "work_modules", ["module_id"], ["id"])

    # Permission + grants for databases bootstrapped before this revision (bootstrap only grants on role creation).
    op.execute(sa.text(
        "INSERT INTO permissions (code, description) SELECT 'modules.manage', "
        "'Manage and approve work modules and generate questions from them' "
        "WHERE NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'modules.manage')"))
    op.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p WHERE p.code = 'modules.manage' AND ("
        " r.code IN ('department_head', 'team_lead') OR r.id IN ("
        "  SELECT rp.role_id FROM role_permissions rp JOIN permissions q ON q.id = rp.permission_id"
        "  WHERE q.code = 'questions.manage')) "
        "AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = r.id AND x.permission_id = p.id)"))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                       "(SELECT id FROM permissions WHERE code = 'modules.manage')"))
    op.execute(sa.text("DELETE FROM permissions WHERE code = 'modules.manage'"))
    op.drop_constraint("fk_questions_module_id_work_modules", "questions", type_="foreignkey")
    op.drop_index(op.f("ix_questions_module_id"), table_name="questions")
    op.drop_column("questions", "source")
    op.drop_column("questions", "module_id")
    for col in ("approved_by", "created_by", "status", "skill_id", "department_id", "user_id"):
        op.drop_index(op.f(f"ix_work_modules_{col}"), table_name="work_modules")
    op.drop_table("work_modules")
