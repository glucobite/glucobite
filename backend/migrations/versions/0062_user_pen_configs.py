"""0062 user_pen_configs — serverová záloha konfigurace inzulínových per

M3-003 Vlna D: `PenConfig` (vč. STAVU NÁPLNĚ a jehly) dnes žije jen v mobilní
FlutterSecureStorage, která se NEPŘENÁŠÍ na nový telefon → nevratná ztráta
„zbývá 120 U, jehla 3. vpich, náplň vyměněna 25. 7.". Tahle tabulka je záloha /
obnovovací bod (zdroj pravdy zůstává mobil).

Aditivní tabulka, žádná změna existujících. Nesouvisí s `insulin_pen_subtypes`
(ten zůstává zdrojem pravdy pro serverový IOB — jiný klíč: insulin_name vs. serial).

Revision ID: 0062
Revises: 0061
"""
from alembic import op
import sqlalchemy as sa

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_pen_configs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # Sériové číslo pera z NFC (mobilní PenConfig.penId) — identita řádku.
        sa.Column("pen_id", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False, server_default=""),
        sa.Column(
            "insulin_type", sa.String(length=20), nullable=False, server_default="rapid"
        ),
        sa.Column("color", sa.String(length=20), nullable=False, server_default="none"),
        # Mirror mobilního subtypu — server ho NEČTE pro IOB (viz model docstring).
        sa.Column("insulin_subtype", sa.String(length=50), nullable=True),
        # I11: stav náplně
        sa.Column("cartridge_full_u", sa.Float(), nullable=True),
        sa.Column("cartridge_remaining_u", sa.Float(), nullable=True),
        sa.Column("low_threshold_u", sa.Float(), nullable=True),
        sa.Column("cartridge_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "tracking_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        # I15: stav jehly
        sa.Column(
            "needle_tracking_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "needle_injection_count", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("needle_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("needle_max_injections", sa.Integer(), nullable=True),
        # Soft delete (tombstone) — smazané pero se nesmí vrátit při obnově.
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
    # Idempotentní upsert dle (user_id, pen_id) — jedno pero = jeden řádek/usera.
    op.create_unique_constraint(
        "uq_user_pen_configs_user_pen", "user_pen_configs", ["user_id", "pen_id"]
    )
    op.create_index("ix_user_pen_configs_user_id", "user_pen_configs", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_pen_configs_user_id", table_name="user_pen_configs")
    op.drop_constraint(
        "uq_user_pen_configs_user_pen", "user_pen_configs", type_="unique"
    )
    op.drop_table("user_pen_configs")
