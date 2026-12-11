"""F9 (23. 10. 2026): darování dat — identita dárce, nastavení, log balíčků.

Revision ID: 0105
Revises: 0104

PROČ
----
Majitel 23. 10. 2026 (H1/H3/H4, K1–K9): uživatel může po jednorázovém souhlasu
``data_donation`` průběžně darovat pseudonymizovaná data pro výzkum. Server
dárce balíčky jen CHYSTÁ do odchozí složky (⛔ nikam je neposílá) — člověk si je
stáhne a sdílí sám. Výchozí VYPNUTO (``DONATION_ENABLED=false``).

CO DĚLÁ
-------
⭐ Jen PŘIDÁVÁ tři tabulky (žádný backfill, žádná změna existujících dat):

1. ``donation_identity`` — per dárce: náhodné ``donor_id``, zašifrované tajemství
   (HMAC klíč pro ``event_uid``, posun kalendáře, odvolací kód), otisk kódu;
   partial unique ``(user_id) WHERE state='active'``;
2. ``donation_settings`` — 1 řádek / uživatel (zapnuto, kategorie, interval, kurzor);
3. ``donation_packages`` — log balíčků (co a kdy vzniklo, stav, otisky).

⛔ Výpočet dávky / IOB / alarmy se nemění. Idempotentní oběma směry; downgrade
maže v pořadí ``donation_packages → donation_settings → donation_identity``.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0105"
down_revision = "0104"
branch_labels = None
depends_on = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def _ts(name: str, *, now: bool = False, nullable: bool = True) -> sa.Column:
    if now:
        return sa.Column(name, sa.DateTime(timezone=True),
                         server_default=sa.func.now(), nullable=False)
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    if not _has_table("donation_identity"):
        op.create_table(
            "donation_identity",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("donor_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
            sa.Column("secret_enc", postgresql.JSONB(), nullable=False),
            sa.Column("revocation_code_hash", sa.String(80), nullable=False),
            _ts("revocation_code_shown_at"),
            sa.Column("state", sa.String(16), nullable=False, server_default="active"),
            sa.Column("package_seq", sa.Integer(), nullable=False, server_default="0"),
            _ts("created_at", now=True),
            _ts("revoked_at"),
        )
        op.create_index(
            "uq_donation_identity_active", "donation_identity", ["user_id"],
            unique=True, postgresql_where=sa.text("state = 'active'"),
        )

    if not _has_table("donation_settings"):
        op.create_table(
            "donation_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="CASCADE"),
                      nullable=False, unique=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("categories", postgresql.JSONB(), nullable=False, server_default="{}"),
            sa.Column("interval_days", sa.Integer(), nullable=False, server_default="7"),
            sa.Column("cursor", postgresql.JSONB(), nullable=False, server_default="{}"),
            _ts("next_due_at"),
            _ts("last_package_at"),
            sa.Column("last_reason_code", sa.String(48), nullable=True),
            _ts("adult_confirmed_at"),
            _ts("enabled_at"),
            _ts("disabled_at"),
            _ts("updated_at", now=True),
        )

    if not _has_table("donation_packages"):
        op.create_table(
            "donation_packages",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(),
                      sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("identity_id", sa.Integer(),
                      sa.ForeignKey("donation_identity.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("donation_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("reason_code", sa.String(48), nullable=True),
            sa.Column("trigger", sa.String(16), nullable=True),
            sa.Column("package_seq", sa.Integer(), nullable=True),
            _ts("period_from_utc"),
            _ts("period_to_utc"),
            sa.Column("categories", postgresql.JSONB(), nullable=True),
            sa.Column("counts", postgresql.JSONB(), nullable=True),
            sa.Column("missing", postgresql.JSONB(), nullable=True),
            sa.Column("size_bytes", sa.BigInteger(), nullable=True),
            sa.Column("uncompressed_bytes", sa.BigInteger(), nullable=True),
            sa.Column("sha256", sa.String(64), nullable=True),
            sa.Column("manifest_sha256", sa.String(64), nullable=True),
            sa.Column("preview_sha256", sa.String(64), nullable=True),
            sa.Column("recipients", postgresql.JSONB(), nullable=True),
            sa.Column("format_version", sa.String(16), nullable=True),
            sa.Column("file_name", sa.String(80), nullable=True),
            sa.Column("period_shifted", postgresql.JSONB(), nullable=True),
            _ts("created_at", now=True),
            _ts("ready_at"),
            _ts("downloaded_at"),
            _ts("deleted_at"),
        )
        op.create_index(
            "ix_donation_packages_user_created", "donation_packages",
            ["user_id", "created_at"],
        )


def downgrade() -> None:
    if _has_table("donation_packages"):
        op.drop_index("ix_donation_packages_user_created", table_name="donation_packages")
        op.drop_table("donation_packages")
    if _has_table("donation_settings"):
        op.drop_table("donation_settings")
    if _has_table("donation_identity"):
        op.drop_index("uq_donation_identity_active", table_name="donation_identity")
        op.drop_table("donation_identity")


# EOF buffer for OneDrive integrity.
# ..............................................
