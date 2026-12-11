"""``device_monitor_heartbeats`` — PROVOZNÍ tep telefonu (migrace 0079).

PROČ TAHLE TABULKA VZNIKLA
--------------------------
U vlastní aplikace si výpadku všimne majitel sám. **U cizího pacienta si ho
nevšimne nikdo.** A jde o hypoglykemické alarmy v noci.

Do 8/2026 server nevěděl o telefonu NIC než to, že mu občas přitečou data.
Mobil přitom zná úplně všechno, co potřebujeme — jen to neměl komu říct:
``BgMonitorHealth`` (poslední cyklus FGS/WorkManager/popředí, poslední chyba),
``BackgroundMonitorWatchdog`` (pojistka mrtvého muže), ``AlarmDndService``
(přebíjí hypo alarm Nerušit?), oprávnění (notifikace, baterie, přesné budíky).
V ``background_cgm_service.dart`` na to bylo přiznané ``TODO(O-04, backend)``.

Tahle tabulka je ten chybějící druhý konec: **jeden řádek na (uživatel,
instalace)**, přepisovaný při každém tepu. Není to log — je to POSLEDNÍ ZNÁMÝ
STAV. Retrospektivu „co bylo v noci" nedělá tenhle řádek, ale server sám
z ``glucose_readings`` (viz ``services/patient_ops_service.night_window``);
kdyby stav dopočítával telefon, nedozvíme se nic právě ve chvíli, kdy telefon
mlčí.

⛔ ŽÁDNÁ ZDRAVOTNÍ DATA
----------------------
V tabulce nesmí být glykémie, sacharidy, dávky, prahy alarmů v mmol/L, poznámky
ani sériová čísla senzorů. Sloupce jsou **výhradně** časová razítka, boolean
příznaky, malé celočíselné čítače a krátké technické enumy.

Vynucuje se to na TŘECH místech, aby to nešlo prolomit omylem:
  1. ``schemas/monitor_heartbeat.py`` — ``extra="forbid"`` + allowlist polí,
     a **v celém kontraktu není jediné float pole** (glykémie je float →
     strukturálně nemá kudy projít);
  2. tady — v tabulce žádný ``Float`` sloupec není;
  3. ``admin-dashboard/app/api_client.py`` — fail-closed validace odpovědi,
     která na jakékoli neočekávané pole nebo float odmítne celý řez.

Test ``tests/test_patient_ops_2026_08.py`` hlídá bod 1 i 2 reflexí, ne
očima — aby přidání sloupce ``last_glucose`` shodilo build.

PROČ NE ``app_event_log`` / ``app_error_log``
---------------------------------------------
* ``app_event_log`` má payload celý šifrovaný (D-02) → nejde nad ním v SQL
  položit otázku „komu neteče tep?".
* ``app_error_log`` je *fronta chyb* s retencí 30 dní a visí na opt-in souhlasu
  ``analytics_diagnostics``. Tep MUSÍ chodit i bez toho souhlasu — je to
  bezpečnostní funkce, ne analytika. (Souhlas se studií ho pokrývá zvlášť,
  viz ``docs/DOHLED-PACIENTA-2026-08-31.md``.)
* Obojí je navíc append-only a rostlo by; tep je jeden přepisovaný řádek.

⚠️ NEPŘIDÁVAT SEM HISTORII. Kdyby bylo potřeba vidět průběh, patří to do
samostatné tabulky s retencí — ne rozšířením tohohle řádku.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DeviceMonitorHeartbeat(Base):
    __tablename__ = "device_monitor_heartbeats"
    __table_args__ = (
        # Jeden řádek na instalaci → upsert cíl.
        UniqueConstraint(
            "user_id", "device_id", name="uq_device_monitor_heartbeat_device"
        ),
        # „Komu neteče tep?" = sken přes uživatele seřazený podle stáří.
        Index("ix_device_monitor_heartbeats_user", "user_id"),
        Index("ix_device_monitor_heartbeats_received", "received_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    #: Náhodný identifikátor INSTALACE, který si generuje appka (ne IMEI, ne
    #: sériové číslo). Umožní rozlišit „vyměnil telefon" od „druhý telefon".
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)

    # ── Čas ─────────────────────────────────────────────────────────────────
    #: Kdy tep dorazil na SERVER. Autorita pro „mlčí telefon" — hodinám na
    #: telefonu se nevěří (mohou být posunuté i úmyslně).
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Kdy si telefon myslí, že tep odeslal. Jen pro odhalení rozjetých hodin.
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # ── Identita běhu ───────────────────────────────────────────────────────
    app_version: Mapped[Optional[str]] = mapped_column(String(32))
    os_name: Mapped[Optional[str]] = mapped_column(String(16))
    os_sdk: Mapped[Optional[int]] = mapped_column(SmallInteger)

    # ── Běží vůbec sběr? ────────────────────────────────────────────────────
    monitoring_enabled: Mapped[Optional[bool]] = mapped_column(Boolean)
    fgs_running: Mapped[Optional[bool]] = mapped_column(Boolean)
    last_cycle_fgs_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_cycle_wm_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_cycle_fg_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    #: Čas MĚŘENÍ nejnovějšího CGM bodu, který appka viděla (AUD8-005).
    #: ⚠️ To NENÍ hodnota glykémie — je to timestamp.
    last_reading_measured_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    last_reading_source: Mapped[Optional[str]] = mapped_column(String(32))
    last_push_success_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    # ── Co se rozbilo ───────────────────────────────────────────────────────
    consecutive_failures: Mapped[Optional[int]] = mapped_column(SmallInteger)
    last_error_code: Mapped[Optional[str]] = mapped_column(String(48))
    last_error_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    #: `bg_backend_token_fault_code` — smyčka nemá použitelný token, tedy
    #: alarmy se NEVYHODNOCUJÍ, i když služba formálně běží.
    backend_token_fault_code: Mapped[Optional[str]] = mapped_column(String(48))
    backend_token_unavailable_since: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )

    # ── Pojistka mrtvého muže ───────────────────────────────────────────────
    watchdog_armed_for: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    watchdog_last_fired_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    watchdog_fired_count: Mapped[Optional[int]] = mapped_column(SmallInteger)

    # ── Oprávnění (bez nich alarm nezazvoní, i když všechno ostatní funguje) ─
    perm_notifications: Mapped[Optional[bool]] = mapped_column(Boolean)
    perm_battery_unrestricted: Mapped[Optional[bool]] = mapped_column(Boolean)
    perm_exact_alarms: Mapped[Optional[bool]] = mapped_column(Boolean)
    perm_dnd_policy: Mapped[Optional[bool]] = mapped_column(Boolean)
    #: Přebíjí hypo alarm právě teď Nerušit? (kanál PROKAZATELNĚ bypassuje)
    dnd_bypass_active: Mapped[Optional[bool]] = mapped_column(Boolean)
    #: 🩺 Má appka oprávnění k Health Connectu? (migrace 0085) ⭐ Tři stavy:
    #: True / False / NULL = ❔ nevíme (starší APK pole neposílá). ⛔ NULL
    #: NENÍ False. Sloupec je nullable Boolean, ⛔ žádný default — default by
    #: z „nevíme" udělal tvrzení.
    hc_permissions_granted: Mapped[Optional[bool]] = mapped_column(Boolean)

    # ── Přepínače alarmů (JEN zap/vyp — ⛔ NIKDY prahy v mmol/L) ────────────
    alarm_low_enabled: Mapped[Optional[bool]] = mapped_column(Boolean)
    alarm_high_enabled: Mapped[Optional[bool]] = mapped_column(Boolean)
    alarm_signal_loss_enabled: Mapped[Optional[bool]] = mapped_column(Boolean)

    # ── Zdroj CGM ───────────────────────────────────────────────────────────
    cgm_source: Mapped[Optional[str]] = mapped_column(String(32))
    cgm_source_connected: Mapped[Optional[bool]] = mapped_column(Boolean)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
