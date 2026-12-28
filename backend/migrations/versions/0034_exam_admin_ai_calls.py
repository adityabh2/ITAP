"""The Examination Administrator role gets live monitoring, incidents and reviews; a log of AI calls;
when a question was last reviewed.

One new table and one new, empty column. The built-in role `assessment_manager` receives four permissions, and three built-in roles their new display name unless
somebody renamed them. No person's roles change.

Revision ID: 0034
Revises: 0033
"""
import sqlalchemy as sa
from alembic import op

revision, down_revision, branch_labels, depends_on = "0034", "0033", None, None

GRANTS = ("integrity.view", "integrity.manage", "exams.review", "evidence.view")
NAMES = (("assessment_manager", "Assessment Manager", "Examination Administrator"), ("hr_manager", "HR Manager", "HR Administrator"),
         ("exam_reviewer", "Assessment Reviewer", "Reviewer / Proctor"))
roles = sa.table("roles", sa.column("id", sa.Integer), sa.column("code", sa.String), sa.column("name", sa.String))
perms = sa.table("permissions", sa.column("id", sa.Integer), sa.column("code", sa.String))
grants = sa.table("role_permissions", sa.column("role_id", sa.Integer), sa.column("permission_id", sa.Integer))


def _ids(db):
    return db.scalar(sa.select(roles.c.id).where(roles.c.code == "assessment_manager")), list(db.scalars(sa.select(perms.c.id).where(perms.c.code.in_(GRANTS))))


def upgrade() -> None:
    op.create_table(
        "ai_calls", sa.Column("id", sa.Integer, primary_key=True), sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("purpose", sa.String(40), nullable=False), sa.Column("provider", sa.String(20), nullable=False), sa.Column("model", sa.String(80), nullable=False),
        sa.Column("ok", sa.Boolean, nullable=False), sa.Column("error", sa.String(60)), sa.Column("duration_ms", sa.Integer, nullable=False),
        sa.Column("tries", sa.Integer, nullable=False), sa.Column("tokens_in", sa.Integer), sa.Column("tokens_out", sa.Integer))
    op.create_index("ix_ai_calls_at", "ai_calls", ["at"])
    op.add_column("questions", sa.Column("reviewed_at", sa.DateTime(timezone=True)))
    db = op.get_bind()
    role, wanted = _ids(db)
    if role is not None:
        have = set(db.scalars(sa.select(grants.c.permission_id).where(grants.c.role_id == role)))
        for p in wanted:
            if p not in have:
                db.execute(grants.insert().values(role_id=role, permission_id=p))
    for code, old, new in NAMES:
        db.execute(roles.update().where(roles.c.code == code, roles.c.name == old).values(name=new))


def downgrade() -> None:
    db = op.get_bind()
    role, wanted = _ids(db)
    if role is not None:
        db.execute(grants.delete().where(grants.c.role_id == role, grants.c.permission_id.in_(wanted)))
    for code, old, new in NAMES:
        db.execute(roles.update().where(roles.c.code == code, roles.c.name == new).values(name=old))
    with op.batch_alter_table("questions") as t:
        t.drop_column("reviewed_at")
    op.drop_index("ix_ai_calls_at", "ai_calls")
    op.drop_table("ai_calls")
