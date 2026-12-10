"""deleting a person may wipe personal values out of that person's audit rows

The audit log stays append-only: rows cannot be deleted or truncated, and nothing about an entry (who, what, when,
which record) can be changed. One narrow exception makes "delete a person" work on PostgreSQL: while the transaction
has `itap.audit_scrub` set to `on`, an UPDATE that changes only `old_values` / `new_values` is allowed, so the name
and e-mail recorded in them can be replaced by "[removed]". Before this, the trigger rejected that UPDATE and
deleting a person failed with an internal server error.

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE OR REPLACE FUNCTION itap_audit_immutable() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND current_setting('itap.audit_scrub', true) = 'on'
               AND (to_jsonb(NEW) - 'old_values' - 'new_values') = (to_jsonb(OLD) - 'old_values' - 'new_values') THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'audit_logs is append-only';
        END;
        $$ LANGUAGE plpgsql;
    """)


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
        CREATE OR REPLACE FUNCTION itap_audit_immutable() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_logs is append-only';
        END;
        $$ LANGUAGE plpgsql;
    """)
