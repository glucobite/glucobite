"""❔ ``dnd_unknown`` — „nevíme" o Nerušit musí mít DŮVOD (dávka C2, 2026-09-21).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
``services/patient_ops_service.evaluate_patient`` měl u Nerušit jen větev
``dnd_bypass_active is False`` ⇒ ``dnd_may_silence``. Pro ``None`` (telefon
neřekl, jestli hypo alarm přebíjí Nerušit) se ⛔ **žádný důvod nepřidal**.
Karta pacienta ❔ kreslila z bloku ``permissions``, ale nálezy ani zpráva
o něm nevěděly — a prázdný seznam nálezů se čte jako „nic k řešení".

Dohled (``admin-dashboard/app/policy.py``) má popisek ``dnd_unknown`` od
1.12.8 a čekal jen na backend. Tohle je ten backend.

⭐ Vzor je ``monitoring_unknown`` (stejná funkce, o pár řádků výš): důvod
``*_unknown`` + stav ``unknown``. ⛔ ``dnd_unknown`` NESMÍ být kritický nález:
„nevíme" ⛔ není porucha. ``unknown`` je v ``STATE_ORDER`` pod ``degraded``
i ``critical``, takže skutečný nález vždycky vyhraje — a tenhle soubor to
hlídá, aby to nešlo „vylepšit" na ``degraded``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")


from services.patient_ops_service import STATE_ORDER, Thresholds, evaluate_patient  # noqa: E402

TH = Thresholds()


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _healthy_hb(now: datetime, **overrides) -> dict:
    base = {
        "received_at": now - timedelta(minutes=5),
        "monitoring_enabled": True,
        "fgs_running": True,
        "last_reading_source": "dexcom_g7",
        "consecutive_failures": 0,
        "watchdog_armed_for": now + timedelta(minutes=40),
        "perm_notifications": True,
        "perm_battery_unrestricted": True,
        "perm_exact_alarms": True,
        "perm_dnd_policy": True,
        "dnd_bypass_active": True,
        "hc_permissions_granted": True,
        "alarm_low_enabled": True,
        "cgm_source": "dexcom",
        "cgm_source_connected": True,
    }
    base.update(overrides)
    return base


def _series(end: datetime, *, minutes_back: int, step_min: int = 5) -> list[datetime]:
    return [end - timedelta(minutes=o) for o in range(0, minutes_back + 1, step_min)]


def _evaluate(now: datetime, hb: dict) -> dict:
    return evaluate_patient(
        now=now,
        label="P-x",
        cgm_last_at=now - timedelta(minutes=4),
        night_timestamps=_series(now, minutes_back=180),
        heartbeat=hb,
        thresholds=TH,
    )


def test_none_dava_dnd_unknown_a_stav_unknown():
    """⭐ Jádro C2: ``None`` ⇒ důvod ``dnd_unknown`` + stav ``unknown``.
    Stejný vzor jako ``monitoring_unknown``."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, dnd_bypass_active=None))
    assert "dnd_unknown" in result["reasons"]
    assert result["state"] == "unknown"
    # ❔ v kartě zůstává ``None`` — ⛔ ne ``False``.
    assert result["permissions"]["dnd_bypass_active"] is None


def test_chybejici_klic_se_chova_jako_none():
    """Starší backend/APK, které klíč vůbec neposílá, = totéž „nevíme"."""
    now = _utc(2026, 9, 21, 1, 0)
    hb = _healthy_hb(now)
    del hb["dnd_bypass_active"]
    result = _evaluate(now, hb)
    assert "dnd_unknown" in result["reasons"]
    assert result["state"] == "unknown"


def test_dnd_unknown_neni_kriticky_ani_degraded():
    """⛔ „Nevíme" ⛔ není porucha. Kdyby se ``unknown`` povýšilo, začal by
    každý telefon, který to zrovna neumí zjistit, budit — a poplach, který je
    špatně první den, se do třetího dne ignoruje."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, _healthy_hb(now, dnd_bypass_active=None))
    assert result["state"] not in {"degraded", "critical"}
    assert STATE_ORDER.index("unknown") < STATE_ORDER.index("degraded")


def test_false_a_none_se_nepletou():
    """Tři stavy ⇒ tři různé výsledky. ``False`` je nález (``dnd_may_silence``,
    ``degraded``), ``None`` je ❔, ``True`` nic. ⛔ Nikdy oba důvody naráz."""
    now = _utc(2026, 9, 21, 1, 0)

    off = _evaluate(now, _healthy_hb(now, dnd_bypass_active=False))
    assert "dnd_may_silence" in off["reasons"] and "dnd_unknown" not in off["reasons"]
    assert off["state"] == "degraded"

    unknown = _evaluate(now, _healthy_hb(now, dnd_bypass_active=None))
    assert "dnd_unknown" in unknown["reasons"] and "dnd_may_silence" not in unknown["reasons"]

    on = _evaluate(now, _healthy_hb(now, dnd_bypass_active=True))
    assert "dnd_unknown" not in on["reasons"] and "dnd_may_silence" not in on["reasons"]
    assert on["state"] == "ok"


def test_skutecny_nalez_vyhraje_nad_unknown():
    """``unknown`` ⛔ nesmí přebít ani zamaskovat skutečný nález: zakázané
    notifikace + nevíme o Nerušit = ``critical`` a OBA důvody v seznamu."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(
        now, _healthy_hb(now, dnd_bypass_active=None, perm_notifications=False)
    )
    assert result["state"] == "critical"
    assert "notifications_denied" in result["reasons"]
    assert "dnd_unknown" in result["reasons"]


def test_vsechny_unknown_duvody_maji_stejny_vzor():
    """Konzistence: každý ``*_unknown`` důvod, který funkce umí vydat, má
    stav ``unknown`` — ne o třídu výš. Hlídá se to na tepu, který o sobě
    neřekl NIC (samé ``None``)."""
    now = _utc(2026, 9, 21, 1, 0)
    result = _evaluate(now, {"received_at": now - timedelta(minutes=5)})
    unknown_reasons = [r for r in result["reasons"] if r.endswith("_unknown")]
    assert {"monitoring_unknown", "dnd_unknown"} <= set(unknown_reasons)
    # Jediné, co v tomhle tepu není ❔, je chybějící pojistka mrtvého muže
    # (``watchdog_armed_for is None and monitoring_on`` — monitoring_on je
    # None ⇒ nevystřelí). Stav tedy musí být přesně ``unknown``.
    assert result["state"] == "unknown", result["reasons"]


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
