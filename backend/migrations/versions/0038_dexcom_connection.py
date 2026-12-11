"""Dexcom Share per-user connection (encrypted credentials)

Dexcom = druhý CGM zdroj vedle Libre. Mobil po přihlášení k Dexcomu pošle creds
na server (POST /dexcom/connect); tady je držíme Fernet-šifrované, aby serverový
poller (24/7 záloha) mohl znovu-přihlásit pydexcom a stahovat hodnoty do
glucose_readings (source='dexcom_share') vedle telefonní real-time cesty.

Revision ID: 0038
Revises: 0037
Create Date: 2026-07-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dexcom_connections",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("enc_username", sa.Text(), nullable=False),
        sa.Column("enc_password", sa.Text(), nullable=False),
        sa.Column("region", sa.String(length=10), server_default="ous", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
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
        "ix_dexcom_connections_user_id", "dexcom_connections",
        ["user_id"], unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_dexcom_connections_user_id", table_name="dexcom_connections")
    op.drop_table("dexcom_connections")
