"""exam integrity: attempt integrity status, hashed exam sessions, answer sequence, incident fields and notes

* attempts: integrity_status (clean|monitoring|warning|needs_review|resolved), risk_score 0-100, session_seen_at
  (exam-session idle expiry); session_token now holds sha256(token) - existing tokens are hashed in place so a
  running exam keeps working.
* attempt_answers: client_seq (replay / out-of-order protection for autosave).
* proctoring_events: attempt_id becomes nullable (server security events without an own attempt), user_id and
  instance_id (backfilled from the attempt), resolved_by, resolved_at, assigned_to, evidence_snapshot_id.
* incident_notes: reviewer/administrator notes on an incident.
* audit_logs: user_agent, request_id (append-only trigger from 0002 is unaffected by ADD COLUMN).

Revision ID: 0011
Revises: 0010
"""
import hashlib

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("attempts") as b:
        b.add_column(sa.Column("session_seen_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("integrity_status", sa.String(length=16), nullable=False, server_default="clean"))
        b.add_column(sa.Column("risk_score", sa.Integer(), nullable=False, server_default="0"))
        b.create_index("ix_attempts_integrity_status", ["integrity_status"], unique=False)
    bind = op.get_bind()
    rows = bind.execute(sa.text("select id, session_token from attempts where session_token is not null")).fetchall()
    for rid, tok in rows:
        if tok and len(tok) != 64:  # plaintext 32-hex token from before 0011
            bind.execute(sa.text("update attempts set session_token = :h where id = :i"),
                         {"h": hashlib.sha256(tok.encode()).hexdigest(), "i": rid})

    with op.batch_alter_table("attempt_answers") as b:
        b.add_column(sa.Column("client_seq", sa.Integer(), nullable=True))

    with op.batch_alter_table("proctoring_events") as b:
        b.alter_column("attempt_id", existing_type=sa.Integer(), nullable=True)
        b.add_column(sa.Column("user_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("instance_id", sa.Integer(), nullable=True))
        b.add_column(sa.Column("resolved_by", sa.Integer(), nullable=True))
        b.add_column(sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("assigned_to", sa.Integer(), nullable=True))
        b.add_column(sa.Column("evidence_snapshot_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_proctoring_events_user_id_users", "users", ["user_id"], ["id"])
        b.create_foreign_key("fk_proctoring_events_instance_id_assessment_instances", "assessment_instances",
                             ["instance_id"], ["id"])
        b.create_foreign_key("fk_proctoring_events_resolved_by_users", "users", ["resolved_by"], ["id"])
        b.create_foreign_key("fk_proctoring_events_assigned_to_users", "users", ["assigned_to"], ["id"])
        b.create_foreign_key("fk_proctoring_events_evidence_snapshot_id", "proctoring_snapshots",
                             ["evidence_snapshot_id"], ["id"])
        b.create_index("ix_proctoring_events_user_id", ["user_id"], unique=False)
        b.create_index("ix_proctoring_events_instance_id", ["instance_id"], unique=False)
        b.create_index("ix_proctoring_events_assigned_to", ["assigned_to"], unique=False)
        # Incident list filters (date, status, severity).
        b.create_index("ix_proctoring_events_at", ["at"], unique=False)
        b.create_index("ix_proctoring_events_review_status", ["review_status"], unique=False)
        b.create_index("ix_proctoring_events_severity", ["severity"], unique=False)
    op.execute("update proctoring_events set user_id = (select a.user_id from attempts a where a.id = proctoring_events.attempt_id), "
               "instance_id = (select a.instance_id from attempts a where a.id = proctoring_events.attempt_id) "
               "where attempt_id is not null")

    op.create_table(
        "incident_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("proctoring_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_incident_notes_event_id", "incident_notes", ["event_id"], unique=False)

    with op.batch_alter_table("audit_logs") as b:
        b.add_column(sa.Column("user_agent", sa.String(length=300), nullable=True))
        b.add_column(sa.Column("request_id", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as b:
        b.drop_column("request_id")
        b.drop_column("user_agent")
    op.drop_index("ix_incident_notes_event_id", table_name="incident_notes")
    op.drop_table("incident_notes")
    with op.batch_alter_table("proctoring_events") as b:
        for ix in ("ix_proctoring_events_severity", "ix_proctoring_events_review_status", "ix_proctoring_events_at",
                   "ix_proctoring_events_assigned_to", "ix_proctoring_events_instance_id", "ix_proctoring_events_user_id"):
            b.drop_index(ix)
        for fk in ("fk_proctoring_events_evidence_snapshot_id", "fk_proctoring_events_assigned_to_users",
                   "fk_proctoring_events_resolved_by_users", "fk_proctoring_events_instance_id_assessment_instances",
                   "fk_proctoring_events_user_id_users"):
            b.drop_constraint(fk, type_="foreignkey")
        for col in ("evidence_snapshot_id", "assigned_to", "resolved_at", "resolved_by", "instance_id", "user_id"):
            b.drop_column(col)
    with op.batch_alter_table("attempt_answers") as b:
        b.drop_column("client_seq")
    with op.batch_alter_table("attempts") as b:
        b.drop_index("ix_attempts_integrity_status")
        b.drop_column("risk_score")
        b.drop_column("integrity_status")
        b.drop_column("session_seen_at")
    # session tokens stay hashed: a downgraded build would simply ask running exams to resume.
