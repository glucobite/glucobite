"""F1–F4: „logovat VŠECHNO co appka udělá" — DB základ (multi-user)

Návrh: docs/DESIGN-logging-feature.md (sekce „KONKRÉTNÍ SPEC"). Čtyři změny:
  a) insulin_doses.bolus_suggestion_id — ŽELEZNÝ link návrh↔reálná dávka
     (dřív jen fuzzy 30min token přes SharedPreferences). FK→bolus_suggestions,
     ON DELETE SET NULL (smazaný návrh nesmí smazat dávku).
  b) bolus_suggestions.outcome (JSONB) + outcome_evaluated_at — post-dose CGM
     výsledek, který doplní background evaluátor (samostatný task).
  c) user_app_settings — celý lokální cluster nastavení zrcadlený per user
     (JSONB), aby bylo chování reprodukovatelné na serveru. UNIQUE per user.
  d) app_event_log — generický catch-all log všeho, co appka udělá (F4),
     dedup přes (user_id, idempotency_key) — stejný vzor jako glucose batch.

Vše user_id-keyed (multi-user). Fotky (F5) se řeší jinde — bez schema změny.

Revision ID: 0039
Revises: 0038
Create Date: 2026-07-08
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # a) insulin_doses.bolus_suggestion_id — link na konkrétní bolus návrh.
    op.add_column(
        "insulin_doses",
        sa.Column("bolus_suggestion_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_insulin_doses_bolus_suggestion_id",
        "insulin_doses",
        "bolus_suggestions",
        ["bolus_suggestion_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_insulin_doses_bolus_suggestion_id",
        "insulin_doses",
        ["bolus_suggestion_id"],
    )

    # b) bolus_suggestions.outcome + outcome_evaluated_at — post-dose CGM výsledek.
    op.add_column(
        "bolus_suggestions",
        sa.Column("outcome", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "bolus_suggestions",
        sa.Column(
            "outcome_evaluated_at", sa.DateTime(timezone=True), nullable=True
        ),
    )

    # c) user_app_settings — 1 řádek na uživatele (UNIQUE user_id), JSONB cluster.
    op.create_table(
        "user_app_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "settings", postgresql.JSONB(),
            server_default="{}", nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
    )
    op.create_index(
        "ix_user_app_settings_user_id", "user_app_settings",
        ["user_id"], unique=True,
    )

    # d) app_event_log — catch-all event log, dedup přes (user_id, idempotency_key).
    op.create_table(
        "app_event_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("event_ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name="uq_app_event_log_idem"
        ),
    )
    op.create_index(
        "ix_app_event_log_user_ts", "app_event_log",
        ["user_id", "event_ts"],
    )


def downgrade() -> None:
    # Přesně opačné pořadí kvůli round-trip testu (test_migrations.py).
    op.drop_index("ix_app_event_log_user_ts", table_name="app_event_log")
    op.drop_table("app_event_log")

    op.drop_index(
        "ix_user_app_settings_user_id", table_name="user_app_settings"
    )
    op.drop_table("user_app_settings")

    op.drop_column("bolus_suggestions", "outcome_evaluated_at")
    op.drop_column("bolus_suggestions", "outcome")

    op.drop_index(
        "ix_insulin_doses_bolus_suggestion_id", table_name="insulin_doses"
    )
    op.drop_constraint(
        "fk_insulin_doses_bolus_suggestion_id", "insulin_doses",
        type_="foreignkey",
    )
    op.drop_column("insulin_doses", "bolus_suggestion_id")
