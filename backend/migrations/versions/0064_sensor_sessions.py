"""0064 sensor_sessions — sledování životnosti CGM senzoru („kolik dní zbývá")

Návrh: ``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``.

Uživatel potřebuje před cestou vědět, jestli si má vzít náhradní senzor. Stav
„nasazen 30. 7. v 8:12, životnost 15 dní" musí přežít výměnu telefonu — mobilní
secure storage se NEPŘENÁŠÍ (``allowBackup=false`` + Keystore per-zařízení),
proto serverová tabulka. Vzor 1:1 podle ``user_pen_configs`` (0062).

ADITIVNÍ migrace: vytváří JEDINOU novou tabulku, nesahá na žádnou existující,
nemění žádný index ani constraint. Nulový dopad na CGM/alarmy/IOB.

Revision ID: 0064
Revises: 0063
"""
from alembic import op
import sqlalchemy as sa

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sensor_sessions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # UUID z mobilu — identita řádku, umožňuje idempotentní offline upsert.
        sa.Column("client_session_id", sa.String(length=64), nullable=False),
        # Čas nasazení senzoru (uživatel může zadat i zpětně).
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        # Nastavitelná životnost (Libre 2 Plus 15 / Libre 3 14 / Dexcom ONE+ 10).
        sa.Column("expected_duration_days", sa.Integer(), nullable=False),
        # Volný string — neznámý typ NESMÍ shodit PUT (ztratila by se záloha).
        sa.Column("sensor_type", sa.String(length=50), nullable=True),
        # 'manual' | 'auto_llu' (= návrh z LibreLinkUp POTVRZENÝ uživatelem).
        sa.Column(
            "source", sa.String(length=20), nullable=False, server_default="manual"
        ),
        # Sériové číslo z LLU (``sensor.sn``) — dedup automatické detekce.
        sa.Column("sensor_serial", sa.String(length=100), nullable=True),
        # NULL = běžící senzor.
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        # Zásoby: odečetl uživatel u téhle výměny 1 kus? (aby se neptalo 2×)
        sa.Column(
            "supply_deducted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    # Idempotentní upsert dle (user_id, client_session_id).
    op.create_unique_constraint(
        "uq_sensor_sessions_user_client",
        "sensor_sessions",
        ["user_id", "client_session_id"],
    )
    op.create_index("ix_sensor_sessions_user_id", "sensor_sessions", ["user_id"])
    # „Poslední session uživatele" pro kartu na dashboardu.
    op.create_index(
        "ix_sensor_sessions_user_started", "sensor_sessions", ["user_id", "started_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_sensor_sessions_user_started", table_name="sensor_sessions")
    op.drop_index("ix_sensor_sessions_user_id", table_name="sensor_sessions")
    op.drop_constraint(
        "uq_sensor_sessions_user_client", "sensor_sessions", type_="unique"
    )
    op.drop_table("sensor_sessions")
