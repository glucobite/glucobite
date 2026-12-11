"""consent_tables — runtime consent model (D-01).

Zakládá dvě tabulky pro souhlasy uživatelů:
  - consent_versions : GLOBÁLNÍ katalog verzí consent textů (purpose, version,
                       locale, text_hash, is_active). Unique (purpose, version,
                       locale). NENÍ per-user.
  - user_consents    : per-user aktuální stav souhlasu (granted/revoked) k účelu.
                       user_id FK CASCADE + index; index (user_id, purpose).

Additivní migrace — jen create tabulek + indexy + volitelný seed 1 verze per
účel (version=1, locale 'cs', is_active). Z existujících dat se NIC nemění.

Revision ID: 0045
Revises: 0044
Create Date: 2026-07-10
"""
import hashlib
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


# Účely — MUSÍ odpovídat models/consent_purpose.ConsentPurpose. Vypsané i zde
# natvrdo, aby migrace nezávisela na import-time kódu aplikace.
_PURPOSES = (
    "care_analytics",
    "model_training",
    "labs_docs_processing",
    "third_party_integrations",
    "crash_reports",
)


def upgrade() -> None:
    op.create_table(
        "consent_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("purpose", sa.String(length=50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "locale", sa.String(length=10), nullable=False, server_default="cs"
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.UniqueConstraint(
            "purpose", "version", "locale",
            name="uq_consent_versions_purpose_version_locale",
        ),
    )
    op.create_index(
        "ix_consent_versions_purpose", "consent_versions", ["purpose"],
    )

    op.create_table(
        "user_consents",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("purpose", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("consent_version", sa.Integer(), nullable=True),
        sa.Column("locale", sa.String(length=10), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
        "ix_user_consents_user_id", "user_consents", ["user_id"],
    )
    op.create_index(
        "ix_user_consents_user_purpose", "user_consents", ["user_id", "purpose"],
    )

    # Volitelný seed: 1 verze textu per účel (version=1, locale 'cs', aktivní).
    # text_hash = sha256 placeholderu; skutečný text se doplní později (mobil/web).
    now = datetime.now(timezone.utc)
    seed_table = sa.table(
        "consent_versions",
        sa.column("purpose", sa.String),
        sa.column("version", sa.Integer),
        sa.column("text_hash", sa.String),
        sa.column("locale", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    op.bulk_insert(
        seed_table,
        [
            {
                "purpose": purpose,
                "version": 1,
                "text_hash": hashlib.sha256(
                    f"placeholder:{purpose}:v1:cs".encode("utf-8")
                ).hexdigest(),
                "locale": "cs",
                "is_active": True,
                "created_at": now,
            }
            for purpose in _PURPOSES
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_user_consents_user_purpose", table_name="user_consents")
    op.drop_index("ix_user_consents_user_id", table_name="user_consents")
    op.drop_table("user_consents")
    op.drop_index("ix_consent_versions_purpose", table_name="consent_versions")
    op.drop_table("consent_versions")
