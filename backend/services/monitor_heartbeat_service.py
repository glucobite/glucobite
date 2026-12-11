"""Příjem PROVOZNÍHO tepu z telefonu (``POST /api/v1/monitor-heartbeat``).

Jeden upsert na (uživatel, instalace). Žádná historie, žádný růst tabulky.

⚠️ PROČ ``received_at`` A NE ``sent_at``
----------------------------------------
Autoritou pro „telefon mlčí" je **serverový čas přijetí**. Hodiny na telefonu
se běžně liší (a jdou přestavit ručně); kdyby se stáří tepu počítalo z
``sent_at``, stačilo by posunuté datum a mlčící telefon by v dohledu vypadal
čerstvě. ``sent_at`` se ukládá jen proto, aby šlo rozjeté hodiny odhalit.

⚠️ PROČ ŽÁDNÝ CONSENT GATE
---------------------------
Tep je **bezpečnostní funkce studie**, ne analytika: odpovídá na otázku
„funguje pacientovi hypo alarm?". Souhlas s ním je součástí informovaného
souhlasu se studií (``docs/DOHLED-PACIENTA-2026-08-31.md``), ne opt-in
přepínače ``analytics_diagnostics`` — ten smí uživatel kdykoli vypnout a tím
by si nevědomky vypnul i dohled nad vlastní bezpečností. Data, která tep nese,
jsou navíc výhradně provozní (viz ``schemas/monitor_heartbeat``).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.device_monitor_heartbeat import DeviceMonitorHeartbeat
from schemas.monitor_heartbeat import MonitorHeartbeatIn
from utils.logging import get_logger

logger = get_logger(__name__)

#: Pole, která se z payloadu propisují 1:1 do řádku. Explicitní allowlist —
#: ``setattr`` v cyklu nad ``model_dump()`` by při rozšíření schématu tiše
#: zapsal cokoli nového. Tady se to musí dopsat vědomě.
_MAPPED_FIELDS = (
    "sent_at",
    "app_version",
    "os_name",
    "os_sdk",
    "monitoring_enabled",
    "fgs_running",
    "last_cycle_fgs_at",
    "last_cycle_wm_at",
    "last_cycle_fg_at",
    "last_reading_measured_at",
    "last_reading_source",
    "last_push_success_at",
    "consecutive_failures",
    "last_error_code",
    "last_error_at",
    "backend_token_fault_code",
    "backend_token_unavailable_since",
    "watchdog_armed_for",
    "watchdog_last_fired_at",
    "watchdog_fired_count",
    "perm_notifications",
    "perm_battery_unrestricted",
    "perm_exact_alarms",
    "perm_dnd_policy",
    "dnd_bypass_active",
    "hc_permissions_granted",  # 2026-09-21 (C1), migrace 0085
    "alarm_low_enabled",
    "alarm_high_enabled",
    "alarm_signal_loss_enabled",
    "cgm_source",
    "cgm_source_connected",
)


async def record_heartbeat(
    db: AsyncSession,
    user_id: int,
    payload: MonitorHeartbeatIn,
    *,
    now: datetime | None = None,
) -> DeviceMonitorHeartbeat:
    """Ulož/přepiš tep. Vrací uložený řádek."""
    stamp = now or datetime.now(timezone.utc)

    row = (
        await db.execute(
            select(DeviceMonitorHeartbeat).where(
                DeviceMonitorHeartbeat.user_id == user_id,
                DeviceMonitorHeartbeat.device_id == payload.device_id,
            )
        )
    ).scalar_one_or_none()

    if row is None:
        row = DeviceMonitorHeartbeat(user_id=user_id, device_id=payload.device_id)
        db.add(row)

    row.received_at = stamp
    for field in _MAPPED_FIELDS:
        setattr(row, field, getattr(payload, field))

    await db.commit()
    await db.refresh(row)
    return row


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
