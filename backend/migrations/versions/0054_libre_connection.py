"""LibreLinkUp per-user connection (encrypted credentials)

LibreLinkUp (LLU) = serverová redundance pro Libre CGM (mirror Dexcom Share).
Libre dosud běželo jen na telefonu; tenhle server-side poller ho rozjede 24/7
nezávisle na telefonu → žádné díry v datech pro +30 model. Mobil (nebo seed
skript) pošle LLU creds na server (POST /libre/connect); tady je držíme
Fernet-šifrované, aby poller mohl znovu-přihlásit LLU API a stahovat hodnoty do
glucose_readings (source='libre_api') vedle telefonní real-time cesty.

Zrcadlí 0038_dexcom_connection; navíc drží patient_id + sensor_* (info o senzoru
pro SENSOR-ACTIVE GUARD a pro GET /libre/status z DB bez živého volání).

Revision ID: 0054
Revises: 0053
Create Date: 2026-07-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "libre_connections",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("enc_email", sa.Text(), nullable=False),
        sa.Column("enc_password", sa.Text(), nullable=False),
        sa.Column(
            "region", sa.String(length=255),
            server_default="api-eu.libreview.io", nullable=False,
        ),
        sa.Column("patient_id", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sensor_serial", sa.String(length=100), nullable=True),
        sa.Column("sensor_activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sensor_expires_at", sa.DateTime(timezone=True), nullable=True),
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
        "ix_libre_connections_user_id", "libre_connections",
        ["user_id"], unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_libre_connections_user_id", table_name="libre_connections")
    op.drop_table("libre_connections")
