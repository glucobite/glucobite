"""0075 Garmin widget v2 — device tokeny s revokací, párovací kódy, dávkový ingest

CO TAHLE MIGRACE DĚLÁ
---------------------
Zakládá **tři nové, čistě aditivní tabulky**. Nesahá na žádnou existující
tabulku ani sloupec, takže je bezpečně reverzibilní (``downgrade`` = tři
``DROP TABLE``) a starý kód o nich neví.

1. ``device_tokens`` — **nález B1**. Dosud se 365denní device token vydával
   bez ``jti`` a bez záznamu v DB, takže **nešel odvolat** ani změnou hesla;
   jedinou pákou byla rotace ``JWT_SECRET_KEY``, která odhlásí úplně všechny
   (25. 8. 2026 se to reálně stalo). Publikovat widget do Connect IQ Store
   s neodvolatelným přihlašovacím údajem nejde.

   ⚠️ Tabulka **nedrží token ani jeho hash** — JWT se ověřuje podpisem, z DB
   se čte jen „platí ještě tenhle ``jti``?". Její únik tedy nikomu nedá
   přístup k účtu. Nejsou v ní žádná zdravotní data ani sériové číslo hodinek
   (``device_id`` si generují hodinky samy, je to ID instalace).

2. ``garmin_pair_codes`` — **nález M146**. Nahrazuje vkládání device tokenu
   do zdrojáku widgetu. V DB je jen **SHA-256 hash** kódu, řádek žije 10 minut
   a je jednorázový (konzumace přes ``DELETE ... RETURNING``). Stejný vzor
   jako ``oauth_states`` (0074) a ``study_invites`` (0060).

3. ``garmin_ciq_samples`` — **dávkový idempotentní ingest** z widgetu v2.
   Úzký tvar (řádek = jeden vzorek jedné metriky) místo rozšiřování široké
   ``garmin_realtime_readings``; zdůvodnění je v docstringu modelu
   ``models/garmin_ciq_sample.py``. UNIQUE
   ``(user_id, device_id, metric, timestamp)`` je zároveň idempotenční klíč
   z kontraktu **i** index, po kterém se počítá ``cursor``.

POŘADÍ NASAZENÍ
---------------
Aplikace je vůči CHYBĚJÍCÍM tabulkám částečně odolná:

* ověření odvolání device tokenu (``device_token_service.assert_not_revoked``)
  při chybě DB vrstvy **pustí dál** a zaloguje ``device_token.check_failed``,
  takže nasazení kódu před migrací neodstřihne majitelovy hodinky,
* nové endpointy (``/pair-code``, ``/pair``, ``/batch``) bez migrace selžou —
  ale ty do té doby nikdo nevolá, protože widget v2 ještě není v obchodě.

Migraci přesto pouštět hned po nasazení kódu.

RETENCE
-------
``garmin_ciq_samples`` roste stejně rychle jako ``garmin_realtime_readings``
(~1 vzorek/min × počet metrik). Retenci na 365 dní řeší
``cleanup_tasks.cleanup_garmin_ciq_samples``.
⚠️ ``scripts/cleanup.sh`` (cron) tuhle úlohu **nevolá** — stejně jako nevolá
retenci Garmin realtime dat (otevřené AUD8-M4-005). Bez zapojení do cronu
tabulka poroste dál.

Revision ID: 0075
Revises: 0074
"""
from alembic import op
import sqlalchemy as sa

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── 1. device_tokens (B1) ───────────────────────────────────────────────
    op.create_table(
        "device_tokens",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # `jti` claim vydaného JWT. Není to tajemství (viz hlavička).
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        # Náhodné ID instalace z hodinek — NE sériové číslo zařízení.
        sa.Column("device_id", sa.String(length=64), nullable=True),
        sa.Column("device_model", sa.String(length=64), nullable=True),
        sa.Column(
            "device_type", sa.String(length=32),
            nullable=False, server_default="garmin_ciq",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        # NULL = platný; vyplněné = odvolaný (ověření ho odmítne 401).
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_device_tokens_user_id", ondelete="CASCADE",
        ),
    )
    # Lookup při KAŽDÉM požadavku z hodinek → unikátní index je povinný.
    op.create_index(
        "ix_device_tokens_jti", "device_tokens", ["jti"], unique=True
    )
    op.create_index("ix_device_tokens_user_id", "device_tokens", ["user_id"])

    # ── 2. garmin_pair_codes (M146) ─────────────────────────────────────────
    op.create_table(
        "garmin_pair_codes",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        # SHA-256 hex NORMALIZOVANÉHO kódu — nikdy plaintext.
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.Column("note", sa.String(length=120), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_garmin_pair_codes_user_id", ondelete="CASCADE",
        ),
    )
    # Lookup při párování + pojistka proti dvojímu vydání téhož kódu.
    op.create_index(
        "ix_garmin_pair_codes_code_hash", "garmin_pair_codes",
        ["code_hash"], unique=True,
    )
    # Úklid prošlých řádků (běží při vydání dalšího kódu).
    op.create_index(
        "ix_garmin_pair_codes_expires_at", "garmin_pair_codes", ["expires_at"]
    )

    # ── 3. garmin_ciq_samples (dávkový ingest v2) ───────────────────────────
    op.create_table(
        "garmin_ciq_samples",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        # NOT NULL: v unikátním indexu by NULL znamenal „nikdy se nerovná",
        # tedy ŽÁDNOU idempotenci. Neznámé zařízení dostane zástupnou hodnotu.
        sa.Column("device_id", sa.String(length=64), nullable=False),
        # Volný String, ne enum — nová metrika tak nepotřebuje migraci;
        # povolený seznam vynucuje API (`routers/garmin_ciq.BATCH_METRICS`).
        sa.Column("metric", sa.String(length=24), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        # Float i pro celočíselné metriky (SpO₂/respirace jsou desetinné).
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_garmin_ciq_samples_user_id", ondelete="CASCADE",
        ),
    )
    # ⭐ Idempotenční klíč z kontraktu v2 A ZÁROVEŇ index pro výpočet
    # `cursor` (MAX(timestamp) po prefixu user_id+device_id+metric).
    op.create_index(
        "ux_garmin_ciq_samples_key", "garmin_ciq_samples",
        ["user_id", "device_id", "metric", "timestamp"], unique=True,
    )
    # Retence — DELETE ... WHERE timestamp < cutoff napříč uživateli.
    op.create_index(
        "ix_garmin_ciq_samples_timestamp", "garmin_ciq_samples", ["timestamp"]
    )


def downgrade() -> None:
    op.drop_index(
        "ix_garmin_ciq_samples_timestamp", table_name="garmin_ciq_samples"
    )
    op.drop_index("ux_garmin_ciq_samples_key", table_name="garmin_ciq_samples")
    op.drop_table("garmin_ciq_samples")

    op.drop_index(
        "ix_garmin_pair_codes_expires_at", table_name="garmin_pair_codes"
    )
    op.drop_index(
        "ix_garmin_pair_codes_code_hash", table_name="garmin_pair_codes"
    )
    op.drop_table("garmin_pair_codes")

    op.drop_index("ix_device_tokens_user_id", table_name="device_tokens")
    op.drop_index("ix_device_tokens_jti", table_name="device_tokens")
    op.drop_table("device_tokens")
