"""the append-only audit function carries the product's current name

Databases created before the rename have the function under its earlier name; new databases get the ITAP name from
0002 directly. The triggers follow the function automatically (they reference it by identity, not by name).

Revision ID: 0017
Revises: 0016
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

OLD = "skill" + "orbit_audit_immutable"
NEW = "itap_audit_immutable"


def _rename(src: str, dst: str) -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_proc WHERE proname = '{src}')
               AND NOT EXISTS (SELECT 1 FROM pg_proc WHERE proname = '{dst}') THEN
                ALTER FUNCTION {src}() RENAME TO {dst};
            END IF;
        END $$;
    """)


def upgrade() -> None:
    _rename(OLD, NEW)


def downgrade() -> None:
    _rename(NEW, OLD)
