"""report_tokens: revocation + access audit columns (D-05).

Public report token je bearer PHI (GET /report/{token}, bez přihlášení). Audit
Codex (D-05) zjistil, že token nešel revokovat a jeho otevření se nikde
neauditovalo. Tato migrace přidává na `report_tokens` tři sloupce:

  - revoked_at       : TIMESTAMPTZ nullable — když != NULL, public read vrací 404
  - last_accessed_at : TIMESTAMPTZ nullable — čas posledního otevření reportu
  - access_count     : INTEGER NOT NULL DEFAULT 0 — počet otevření

Additivní migrace — jen add_column (vše nullable / se server_default). Z
existujících dat se NIC nemění (staré tokeny dostanou revoked_at/last_accessed_at
= NULL a access_count = 0). Downgrade = drop sloupců (reverzní pořadí).

Revision ID: 0046
Revises: 0045
Create Date: 2026-07-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "report_tokens",
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_tokens",
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "report_tokens",
        sa.Column(
            "access_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("report_tokens", "access_count")
    op.drop_column("report_tokens", "last_accessed_at")
    op.drop_column("report_tokens", "revoked_at")
