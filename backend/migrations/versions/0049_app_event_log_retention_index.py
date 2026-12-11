"""app_event_log — index na created_at pro S-04 retention cleanup.

S-04 (AUDIT-CODEX-3 2026-07): app_event_log je vysokoobjemová tabulka (F4 =
„logovat všechno") a nově ji jednou týdně promazává retention cleanup
(cleanup_tasks.cleanup_app_event_log: DELETE WHERE created_at < cutoff,
default 90 dní). Bez indexu by ten DELETE dělal seq scan přes celou tabulku
při každém běhu. Dedup index pro bulk upsert ingestu (user_id,
idempotency_key) UŽ existuje z 0039 (uq_app_event_log_idem) — beze změny.

Additivní migrace — jen create_index. Downgrade = drop_index.

Revision ID: 0049
Revises: 0048
Create Date: 2026-07-10
"""
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_app_event_log_created_at", "app_event_log", ["created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_app_event_log_created_at", table_name="app_event_log")
