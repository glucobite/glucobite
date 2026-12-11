"""0079 — ``device_monitor_heartbeats``: provozní tep telefonu (per-pacientský dohled)

CO TAHLE MIGRACE DĚLÁ
---------------------
Zakládá **jednu novou tabulku**. Nemění, nepřepisuje ani nemaže žádnou
existující. Bez kódu je to mrtvá prázdná tabulka; kód bez ní by na POST
``/api/v1/monitor-heartbeat`` vracel 500 (čtení dohledu je v try/except, takže
by jen ukázalo ``unknown``, ne pád). **Migrovat tedy PŘED nasazením kódu.**

PROČ
----
Dohled uměl do 8/2026 odpovědět jen na „funguje pipeline pro platformu?"
(``pipeline_state = "ok" if fresh > 0``) — devět mrtvých telefonů z deseti
tím propadne. U vlastní aplikace to nevadí, protože výpadku si majitel všimne
sám; **u cizího pacienta si ho nevšimne nikdo**, a jde o noční hypoglykemické
alarmy.

Mobil přitom všechno potřebné zná (běží foreground služba? je nasazená pojistka
mrtvého muže? má appka oprávnění k notifikacím / přesným budíkům / přebití
Nerušit?) — jen to **neměl komu říct**. V ``background_cgm_service.dart`` na to
bylo přiznané ``TODO(O-04, backend)``.

TVAR: „POSLEDNÍ STAV", NE LOG
-----------------------------
Unikátní ``(user_id, device_id)`` → jeden řádek na instalaci, přepisovaný.
Tabulka tedy neroste s časem a nepotřebuje retenci ani úklid v
``cleanup_tasks``. Retrospektivu „jak vypadala noc" nedělá tenhle řádek, ale
server sám z ``glucose_readings`` — kdyby ji počítal telefon, nedozvíme se nic
právě ve chvíli, kdy telefon mlčí.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
V tabulce **není jediný ``Float`` sloupec**. Glykémie, sacharidy, dávky
i prahy alarmů jsou v celé aplikaci desetinná čísla — tím je únik zdravotního
údaje vyloučen strukturou schématu, ne kázní recenzenta. Ukládají se výhradně
časová razítka, boolean příznaky, malé čítače a krátké technické enumy.
Hlídá to test ``tests/test_patient_ops_2026_08.py``.

ROLLBACK
--------
``downgrade`` tabulku zahodí. Ztratí se tím jen poslední známý provozní stav
telefonů — nic, co by nešlo znovu získat příštím tepem (à 30 min).

Revision ID: 0079
Revises: 0078
"""
from alembic import op
import sqlalchemy as sa

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None


TABLE = "device_monitor_heartbeats"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "device_id",
            sa.String(64),
            nullable=False,
            comment=(
                "Nahodny identifikator INSTALACE generovany aplikaci. NE IMEI, "
                "NE seriove cislo. Umozni odlisit 'vymenil telefon' od "
                "'ma dva telefony'."
            ),
        ),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
            comment=(
                "SERVEROVY cas prijeti tepu. Autorita pro 'telefon mlci' — "
                "hodinam na telefonu se nevari (jdou prestavit)."
            ),
        ),
        sa.Column(
            "sent_at",
            sa.DateTime(timezone=True),
            comment="Cas podle telefonu. Jen pro odhaleni rozjetych hodin.",
        ),
        # ── identita běhu ───────────────────────────────────────────────────
        sa.Column("app_version", sa.String(32)),
        sa.Column("os_name", sa.String(16)),
        sa.Column("os_sdk", sa.SmallInteger()),
        # ── běží sběr? ──────────────────────────────────────────────────────
        sa.Column("monitoring_enabled", sa.Boolean()),
        sa.Column("fgs_running", sa.Boolean()),
        sa.Column("last_cycle_fgs_at", sa.DateTime(timezone=True)),
        sa.Column("last_cycle_wm_at", sa.DateTime(timezone=True)),
        sa.Column("last_cycle_fg_at", sa.DateTime(timezone=True)),
        sa.Column(
            "last_reading_measured_at",
            sa.DateTime(timezone=True),
            comment=(
                "Cas MERENI nejnovejsiho CGM bodu, ktery appka videla "
                "(AUD8-005). ⛔ To NENI hodnota glykemie, je to timestamp."
            ),
        ),
        sa.Column("last_reading_source", sa.String(32)),
        sa.Column("last_push_success_at", sa.DateTime(timezone=True)),
        # ── co se rozbilo ───────────────────────────────────────────────────
        sa.Column("consecutive_failures", sa.SmallInteger()),
        sa.Column("last_error_code", sa.String(48)),
        sa.Column("last_error_at", sa.DateTime(timezone=True)),
        sa.Column(
            "backend_token_fault_code",
            sa.String(48),
            comment=(
                "Smycka nema pouzitelny backend token => alarmy se "
                "NEVYHODNOCUJI, i kdyz sluzba formalne bezi."
            ),
        ),
        sa.Column("backend_token_unavailable_since", sa.DateTime(timezone=True)),
        # ── pojistka mrtvého muže ───────────────────────────────────────────
        sa.Column("watchdog_armed_for", sa.DateTime(timezone=True)),
        sa.Column("watchdog_last_fired_at", sa.DateTime(timezone=True)),
        sa.Column("watchdog_fired_count", sa.SmallInteger()),
        # ── oprávnění ───────────────────────────────────────────────────────
        sa.Column("perm_notifications", sa.Boolean()),
        sa.Column("perm_battery_unrestricted", sa.Boolean()),
        sa.Column("perm_exact_alarms", sa.Boolean()),
        sa.Column("perm_dnd_policy", sa.Boolean()),
        sa.Column(
            "dnd_bypass_active",
            sa.Boolean(),
            comment=(
                "Prebiji hypo alarm prave ted rezim Nerusit? Bez toho ho "
                "Android v noci umlci a jen se TVARI, ze alarm funguje."
            ),
        ),
        # ── přepínače alarmů (⛔ jen zap/vyp, NIKDY prahy v mmol/L) ─────────
        sa.Column("alarm_low_enabled", sa.Boolean()),
        sa.Column("alarm_high_enabled", sa.Boolean()),
        sa.Column("alarm_signal_loss_enabled", sa.Boolean()),
        # ── zdroj CGM ───────────────────────────────────────────────────────
        sa.Column("cgm_source", sa.String(32)),
        sa.Column("cgm_source_connected", sa.Boolean()),
        sa.UniqueConstraint(
            "user_id", "device_id", name="uq_device_monitor_heartbeat_device"
        ),
        comment=(
            "PROVOZNI tep telefonu pro per-pacientsky dohled. ⛔ ZADNA "
            "zdravotni data — zadny Float sloupec, jen casy/priznaky/citace. "
            "Jeden radek na (uzivatel, instalace), prepisovany."
        ),
    )
    op.create_index("ix_device_monitor_heartbeats_user", TABLE, ["user_id"])
    op.create_index("ix_device_monitor_heartbeats_received", TABLE, ["received_at"])


def downgrade() -> None:
    op.drop_index("ix_device_monitor_heartbeats_received", table_name=TABLE)
    op.drop_index("ix_device_monitor_heartbeats_user", table_name=TABLE)
    op.drop_table(TABLE)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
