"""0063 — notifikace: archivace CELÉHO textu + Garmin CIQ idempotence/retence

Dvě nezávislé věci v jedné migraci (obojí čistě aditivní krom jedné
deduplikace, viz níže):

A) NOTIFICATION_LOG — „ukládáme VŠE"
   Dosud se logovala jen kostra (type/fired_at/cgm_value/trend/predicted/
   threshold/extra). Titulek ani tělo notifikace na serveru NEBYLY → nešlo
   zpětně říct, CO uživatel vlastně viděl (podklad pro AI model i pro
   klinickou studii). Přidáváme:
     * ``title`` / ``body``       — TEXT, ŠIFROVANÉ Fernetem na app-vrstvě
                                    (D-02, viz utils/field_crypto.py). Volný
                                    text obsahuje glykémie, jídla, dávky =
                                    zdravotní data, a server ho NIKDY nemusí
                                    filtrovat/agregovat v SQL → přesně třída
                                    „neagregovaný blob" jako app_event_log.
                                    payload / report_snapshots.metrics.
     * ``channel_id``             — Android notifikační kanál (kritický alarm
                                    vs. tichý info kanál) — provozní metadata.
     * ``client_notification_id`` — id záznamu v LOKÁLNÍ historii mobilu
                                    (NotificationCenter.newId) → spárování
                                    „co vidím v appce" ↔ „co je na serveru".
     * ``is_actionable``          — měla notifikace akční tlačítka?
     * ``idempotency_key``        — dedup při opakovaném pushi (ring buffer 80
                                    položek se může poslat víckrát). Částečný
                                    UNIQUE index (jen pro NOT NULL), aby staří
                                    klienti bez klíče dál fungovali.
   + ``ix_notification_log_created_at`` pro retenci (stejný vzor jako
     ix_app_event_log_created_at z 0049).
   VŠE nullable → staré řádky i staří klienti fungují beze změny.

B) GARMIN_REALTIME_READINGS — AUD8-028
   ``POST /garmin-ciq/data`` dělal vždy slepý INSERT; hodinky při ztrátě
   spojení tentýž vzorek pushnou znovu → duplicitní řádky, které zkreslí
   denní agregaci (AVG stresu) a nafouknou tabulku. Přidáváme UNIQUE
   (user_id, timestamp) → upsert. ⚠️ Před vytvořením indexu se musí smazat
   existující duplicity: necháváme řádek s NEJVYŠŠÍM id (CIQ posílá vždy
   kompletní snapshot, takže poslední zápis = nejúplnější).
   + ``ix_garmin_rt_user_created`` (inkrementální agregace přes watermark)
   + ``ix_garmin_rt_timestamp``    (retence — mazání napříč uživateli)
   + tabulka ``garmin_ciq_agg_state`` = watermark „kam už jsem agregoval",
     aby se každých 6 h nereagregovala CELÁ historie.

Revision ID: 0063
Revises: 0062
Create Date: 2026-08-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── A) notification_log: titulek + tělo + provozní metadata ─────────────
    op.add_column("notification_log", sa.Column("title", sa.Text(), nullable=True))
    op.add_column("notification_log", sa.Column("body", sa.Text(), nullable=True))
    op.add_column(
        "notification_log", sa.Column("channel_id", sa.String(length=60), nullable=True)
    )
    op.add_column(
        "notification_log",
        sa.Column("client_notification_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "notification_log", sa.Column("is_actionable", sa.Boolean(), nullable=True)
    )
    op.add_column(
        "notification_log",
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
    )
    # Částečný UNIQUE — NULL klíč (starý mobil) se nesmí prát o unikátnost.
    # (PG sice NULLy v unique indexu považuje za různé, ale částečný index je
    # menší a čitelně vyjadřuje záměr.)
    op.create_index(
        "ux_notification_log_user_idem",
        "notification_log",
        ["user_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )
    # Retence (cleanup_tasks.cleanup_notification_log_text) maže/scrubuje podle
    # created_at = SERVEROVÉHO času (klientský fired_at může být rozbitý).
    op.create_index(
        "ix_notification_log_created_at", "notification_log", ["created_at"]
    )

    # ── B) garmin_realtime_readings: idempotence + retence + watermark ──────
    # Deduplikace PŘED unique indexem. Ponecháváme nejvyšší id (poslední zápis).
    op.execute(
        "DELETE FROM garmin_realtime_readings a "
        "USING garmin_realtime_readings b "
        "WHERE a.user_id = b.user_id "
        "  AND a.timestamp = b.timestamp "
        "  AND a.id < b.id"
    )
    # Nahrazujeme neunikátní ix_garmin_rt_user_timestamp unikátním nad TÝMIŽ
    # sloupci — všechny dotazy, které jel starý index, jede i tenhle.
    op.drop_index("ix_garmin_rt_user_timestamp", table_name="garmin_realtime_readings")
    op.create_index(
        "ux_garmin_rt_user_timestamp",
        "garmin_realtime_readings",
        ["user_id", "timestamp"],
        unique=True,
    )
    # Inkrementální agregace: „co přibylo od watermarku" (created_at = server).
    op.create_index(
        "ix_garmin_rt_user_created",
        "garmin_realtime_readings",
        ["user_id", "created_at"],
    )
    # Retence: DELETE ... WHERE timestamp < cutoff napříč všemi uživateli.
    op.create_index(
        "ix_garmin_rt_timestamp", "garmin_realtime_readings", ["timestamp"]
    )

    op.create_table(
        "garmin_ciq_agg_state",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        # Nejvyšší garmin_realtime_readings.created_at, který už je promítnutý
        # do garmin_daily_data. NULL / chybějící řádek = „ještě nikdy" → první
        # běh udělá plnou agregaci (= dnešní chování), pak už jen přírůstky.
        sa.Column("aggregated_through", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # Přesně opačné pořadí (round-trip test v tests/test_migrations.py).
    op.drop_table("garmin_ciq_agg_state")
    op.drop_index("ix_garmin_rt_timestamp", table_name="garmin_realtime_readings")
    op.drop_index("ix_garmin_rt_user_created", table_name="garmin_realtime_readings")
    op.drop_index("ux_garmin_rt_user_timestamp", table_name="garmin_realtime_readings")
    op.create_index(
        "ix_garmin_rt_user_timestamp",
        "garmin_realtime_readings",
        ["user_id", "timestamp"],
    )

    op.drop_index("ix_notification_log_created_at", table_name="notification_log")
    op.drop_index("ux_notification_log_user_idem", table_name="notification_log")
    op.drop_column("notification_log", "idempotency_key")
    op.drop_column("notification_log", "is_actionable")
    op.drop_column("notification_log", "client_notification_id")
    op.drop_column("notification_log", "channel_id")
    op.drop_column("notification_log", "body")
    op.drop_column("notification_log", "title")
