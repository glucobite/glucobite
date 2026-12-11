"""0065 app_error_log — diagnostická telemetrie chyb aplikace (opt-in)

PROČ MIGRACE BYLA NUTNÁ (a ne „stačí app_event_log")
----------------------------------------------------
``app_event_log`` (0039) má ``payload`` CELÝ šifrovaný Fernetem (D-02), takže
nad ním NEJDE v SQL odpovědět na otázku, kvůli které tahle featura vzniká —
„co se nejčastěji rozbíjí podle typu chyby / obrazovky / verze APK". Musely by
se stáhnout a dešifrovat všechny řádky v Pythonu. Dál má jiný účel souhlasu
(``care_analytics`` vs ``analytics_diagnostics``), jinou retenci (90 vs 30 dní)
a jiný objem/tvar provozu (návaly z offline fronty, slučování opakování).

Tahle tabulka je proto **hybrid**: technické atributy jako typované sloupce
(agregovatelné, PHI v nich být nemůže — jsou to enumy a validované tvary),
volný text (zpráva/stack/výřez těla odpovědi) v ``detail`` JSONB šifrovaný
Fernetem přesně jako ``app_event_log.payload``.

ADITIVNÍ migrace: vytváří JEDINOU novou tabulku, nesahá na žádnou existující,
nemění žádný index ani constraint. **Nulový dopad na CGM / alarmy / IOB /
bolus.** Downgrade = drop v opačném pořadí (round-trip test test_migrations).

Revision ID: 0065
Revises: 0064
Create Date: 2026-08-03
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "app_error_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Klientský čas vzniku chyby (server-autoritativní je created_at).
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        # Klasifikace — enum-like, hodnoty validuje services/app_error_service.
        sa.Column("source", sa.String(length=24), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("error_kind", sa.String(length=80), nullable=False),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        # HTTP kontext (jen u source='http').
        sa.Column("http_status", sa.SmallInteger(), nullable=True),
        sa.Column("http_method", sa.String(length=8), nullable=True),
        sa.Column("endpoint", sa.String(length=120), nullable=True),
        # Obrazovka (slug) + prostředí.
        sa.Column("screen", sa.String(length=60), nullable=True),
        sa.Column("app_version", sa.String(length=30), nullable=False),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("os_version", sa.String(length=60), nullable=True),
        sa.Column("device_model", sa.String(length=60), nullable=True),
        # Slučování opakování + grupovací otisk (počítá SERVER).
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "occurrence_count",
            sa.Integer(),
            server_default="1",
            nullable=False,
        ),
        # Volný text — Fernet (D-02), do DB jako {"_enc": "<token>"}.
        sa.Column("detail", postgresql.JSONB(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name="uq_app_error_log_idem"
        ),
    )
    # Uživatelský výpis / summary „od kdy".
    op.create_index(
        "ix_app_error_log_user_occurred",
        "app_error_log",
        ["user_id", "occurred_at"],
    )
    # Retence (cleanup_tasks.cleanup_app_error_log: DELETE WHERE created_at <).
    op.create_index(
        "ix_app_error_log_created_at", "app_error_log", ["created_at"]
    )
    # Agregace „co se nejčastěji rozbíjí" napříč uživateli.
    op.create_index(
        "ix_app_error_log_fingerprint",
        "app_error_log",
        ["fingerprint", "occurred_at"],
    )


def downgrade() -> None:
    # Přesně opačné pořadí kvůli round-trip testu (tests/test_migrations.py).
    op.drop_index("ix_app_error_log_fingerprint", table_name="app_error_log")
    op.drop_index("ix_app_error_log_created_at", table_name="app_error_log")
    op.drop_index("ix_app_error_log_user_occurred", table_name="app_error_log")
    op.drop_table("app_error_log")
