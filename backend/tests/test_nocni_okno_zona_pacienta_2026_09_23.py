"""🗣️ ROZHODNUTÍ MAJITELE 23. 9. 2026: noční okno DOHLEDU v zóně PACIENTA.

Navazuje na 22. 9.: „časové pásmo pacienta na VŠE, ne jen na report".
`services/patient_ops_service` měl noční okno (kdy se tlumí hlášení „něco
nechodí") natvrdo v Europe/Prague — dohlížející v Praze tak hlídal pacientovi
v New Yorku „noc", která byla jeho odpoledne.

Ke každému testu je napsáno, CO by se rozbilo, kdyby zmizel.

⛔ Žádná DB. Čistá logika + falešná session + strukturální stráž nad zdrojáky.

Spuštění bez DB:
    python -m pytest tests/test_nocni_okno_zona_pacienta_2026_09_23.py -q --noconftest
"""
from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402

from services import patient_ops_service as ops  # noqa: E402
from services.patient_ops_service import (  # noqa: E402
    PRAGUE,
    TZ_SOURCE_FALLBACK,
    TZ_SOURCE_PATIENT,
    Thresholds,
    evaluate_patient,
    is_night,
    night_window,
    resolve_patient_zone,
    resolve_patient_zones,
)

BACKEND_ROOT = Path(__file__).resolve().parents[1]

NEW_YORK = ZoneInfo("America/New_York")   # v září UTC-4 (EDT)
TOKYO = ZoneInfo("Asia/Tokyo")            # UTC+9, bez DST
TH = Thresholds()


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


def _utc(*args) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def _healthy_hb(now: datetime) -> dict:
    return {
        "received_at": now - timedelta(minutes=2),
        "monitoring_enabled": True,
        "last_reading_source": "dexcom",
        "notification_channel_bypasses_dnd": True,
        "perm_notifications": True,
        "perm_battery_unrestricted": True,
        "perm_exact_alarms": True,
        "watchdog_fired_at": None,
    }


# ═════════════════════════════════════════════════════════════════════════════
# 1) Pacient SE zónou ⇒ noční okno sedí na JEHO noc
# ═════════════════════════════════════════════════════════════════════════════
#
# PROČ: bez tohoto testu by „22:00–08:00" znamenalo pražských 22–8, tj. pro
# New York 16:00–02:00 — dohled by hlídal odpoledne a spánek by mu utekl.

def test_okno_pacienta_v_new_yorku_je_jeho_noc_ne_prazska():
    # 2026-09-23 12:00 UTC = 08:00 EDT (ráno v NY, noc právě skončila).
    now = _utc(2026, 9, 23, 12, 0)
    start, end = night_window(now, tz=NEW_YORK, start_hour=22, end_hour=8)
    assert start == _utc(2026, 9, 23, 2, 0)   # 22:00 EDT 22. 9.
    assert end == _utc(2026, 9, 23, 12, 0)    # 08:00 EDT 23. 9.

    # Tatáž chvíle v Praze: je 14:00, poslední noc byla 22:00–08:00 CEST.
    p_start, p_end = night_window(now, tz=PRAGUE, start_hour=22, end_hour=8)
    assert (p_start, p_end) == (_utc(2026, 9, 22, 20, 0), _utc(2026, 9, 23, 6, 0))
    assert (start, end) != (p_start, p_end)


def test_je_ted_noc_se_bere_v_zone_pacienta():
    # 03:00 UTC = 05:00 v Praze (noc), ale 23:00 předchozího dne v NY (taky noc)
    # a 12:00 v Tokiu (den).
    now = _utc(2026, 9, 23, 3, 0)
    assert is_night(now, tz=PRAGUE) is True
    assert is_night(now, tz=NEW_YORK) is True
    assert is_night(now, tz=TOKYO) is False


def test_evaluate_patient_pouzije_zonu_pacienta_pro_okno_a_prah():
    """Stejná data, jiná zóna ⇒ jiné okno a jiný práh (noční vs. denní)."""
    now = _utc(2026, 9, 23, 3, 0)  # Tokio: 12:00 = den; NY: 23:00 = noc
    cgm_last = now - timedelta(seconds=TH.cgm_gap_day_crit_sec - 60)  # pod denním prahem
    common = dict(
        now=now, label="P-abcdef", cgm_last_at=cgm_last,
        night_timestamps=[], heartbeat=_healthy_hb(now), thresholds=TH,
    )
    tokyo = evaluate_patient(tz=TOKYO, tz_source=TZ_SOURCE_PATIENT, **common)
    ny = evaluate_patient(tz=NEW_YORK, tz_source=TZ_SOURCE_PATIENT, **common)

    assert tokyo["night_window"]["tz"] == "Asia/Tokyo"
    assert ny["night_window"]["tz"] == "America/New_York"
    assert tokyo["night_window"] != ny["night_window"]
    # V NY je noc ⇒ přísnější noční práh díry; v Tokiu den ⇒ mírnější.
    if TH.cgm_gap_night_crit_sec < TH.cgm_gap_day_crit_sec:
        assert ny["state"] == "critical"
        assert tokyo["state"] != "critical"


# ═════════════════════════════════════════════════════════════════════════════
# 2) ⭐⭐ FAIL-SAFE: pacient BEZ zóny ⇒ bit-identické s dneškem (Praha)
# ═════════════════════════════════════════════════════════════════════════════
#
# PROČ: dnešní pacienti mají v profilu NULL. Kdyby se jim cokoli posunulo,
# dohled by ráno ukázal jiná čísla než včera — a nikdo by nevěděl proč.

@pytest.mark.parametrize("raw", [None, "", "   "])
def test_pacient_bez_zony_dostane_prahu_jako_dolozeny_fallback(raw):
    tz, source = resolve_patient_zone(raw, label="P-000001")
    assert tz is PRAGUE
    assert source == TZ_SOURCE_FALLBACK


def test_pacient_bez_zony_ma_bit_identicky_vysledek_s_dneskem():
    """Výstup přes fallback == výstup s dosavadním natvrdo PRAGUE."""
    now = _utc(2026, 9, 23, 1, 0)
    stamps = [now - timedelta(minutes=5 * i) for i in range(30)]
    common = dict(
        now=now, label="P-abcdef", cgm_last_at=stamps[0],
        night_timestamps=stamps, heartbeat=_healthy_hb(now), thresholds=TH,
    )
    tz, source = resolve_patient_zone(None)
    novy = evaluate_patient(tz=tz, tz_source=source, **common)
    dnesni = evaluate_patient(tz=PRAGUE, **common)  # volání jako před 23. 9.

    # Jediný rozdíl smí být doložení zdroje zóny — nic jiného.
    assert novy["night_window"].pop("tz_source") == TZ_SOURCE_FALLBACK
    assert dnesni["night_window"].pop("tz_source") is None
    assert novy == dnesni
    assert novy["night_window"]["tz"] == "Europe/Prague"


def test_okno_bez_zony_je_presne_to_prazske():
    now = _utc(2026, 9, 23, 12, 0)
    tz, _ = resolve_patient_zone(None)
    assert night_window(now, tz=tz) == night_window(now, tz=PRAGUE)
    assert night_window(now, tz=tz) == night_window(now)  # default beze změny


# ═════════════════════════════════════════════════════════════════════════════
# 3) Nesmyslná zóna v profilu ⇒ ⛔ nespadne, Praha, a ŘEKNE to (log)
# ═════════════════════════════════════════════════════════════════════════════
#
# PROČ: `user_profiles.timezone` je nullable text z mobilu. Kdyby jeden
# překlep shodil stránku, na které se hlídá, jestli pacientům chodí data,
# byla by to nejhorší možná výměna.

@pytest.mark.parametrize("raw", ["Mars/Olympus", "GMT+2foo", "Europe/Praha", "42"])
def test_neznama_zona_nespadne_pouzije_prahu_a_zaloguje(raw, caplog):
    with caplog.at_level(logging.WARNING, logger="services.patient_ops_service"):
        tz, source = resolve_patient_zone(raw, label="P-abcdef")
    assert tz is PRAGUE
    assert source == TZ_SOURCE_FALLBACK
    zaznamy = [r for r in caplog.records if "neznámou časovou zónu" in r.getMessage()]
    assert zaznamy, "nesmyslná zóna se musí ohlásit do logu, ne spolknout potichu"
    assert "P-abcdef" in zaznamy[0].getMessage()
    assert "@" not in zaznamy[0].getMessage()  # ⛔ nikdy e-mail


def test_platna_zona_se_neloguje_a_je_patient(caplog):
    with caplog.at_level(logging.WARNING, logger="services.patient_ops_service"):
        tz, source = resolve_patient_zone(" America/New_York ", label="P-abcdef")
    assert tz.key == "America/New_York"
    assert source == TZ_SOURCE_PATIENT
    assert not [r for r in caplog.records if "časovou zónu" in r.getMessage()]


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _Db:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, *_a, **_k):
        return _Rows(self._rows)


class _BoomDb:
    async def execute(self, *_a, **_k):
        raise RuntimeError("relation user_profiles does not exist")


def test_zony_vsech_pacientu_jednim_dotazem_tri_stavy():
    zones = asyncio.run(resolve_patient_zones(
        _Db([(1, "America/New_York"), (2, None), (3, "Mars/Olympus")]), [1, 2, 3, 4]
    ))
    assert zones[1] == (NEW_YORK, TZ_SOURCE_PATIENT)
    assert zones[2] == (PRAGUE, TZ_SOURCE_FALLBACK)   # NULL v profilu
    assert zones[3] == (PRAGUE, TZ_SOURCE_FALLBACK)   # nesmysl
    assert zones[4] == (PRAGUE, TZ_SOURCE_FALLBACK)   # bez řádku v user_profiles


def test_spadly_dotaz_na_zony_neshodi_dohled_a_da_prahu_vsem(caplog):
    with caplog.at_level(logging.WARNING, logger="services.patient_ops_service"):
        zones = asyncio.run(resolve_patient_zones(_BoomDb(), [1, 2]))
    assert zones == {1: (PRAGUE, TZ_SOURCE_FALLBACK), 2: (PRAGUE, TZ_SOURCE_FALLBACK)}
    assert any("nepodařilo načíst" in r.getMessage() for r in caplog.records)


def test_sjednocene_okno_pro_dotaz_pokryva_vsechny_zony_a_pro_prahu_je_stejne():
    now = _utc(2026, 9, 23, 12, 0)
    jen_praha = ops._union_night_window(now, {PRAGUE}, TH)
    assert jen_praha == night_window(now)  # ⭐ tentýž dotaz jako před 23. 9.

    start, end = ops._union_night_window(now, {PRAGUE, NEW_YORK, TOKYO}, TH)
    for tz in (PRAGUE, NEW_YORK, TOKYO):
        s, e = night_window(now, tz=tz)
        assert start <= s and e <= end


# ═════════════════════════════════════════════════════════════════════════════
# 4) Přechod letního času (DST) ⇒ okno se neposune o hodinu špatně
# ═════════════════════════════════════════════════════════════════════════════
#
# PROČ: fixní offset (UTC+1/UTC+2) by v noci změny času dal okno 22:00–09:00
# nebo 22:00–07:00 místo 22:00–08:00 na stěnových hodinách pacienta.

def test_prazska_noc_prechodu_na_letni_cas_ma_9_hodin_a_konci_v_8_lokalne():
    # 29. 3. 2026 02:00 CET → 03:00 CEST. „Teď" = 10:00 CEST = 08:00 UTC.
    now = _utc(2026, 3, 29, 8, 0)
    start, end = night_window(now, tz=PRAGUE)
    assert start == _utc(2026, 3, 28, 21, 0)  # 22:00 CET
    assert end == _utc(2026, 3, 29, 6, 0)     # 08:00 CEST
    assert end - start == timedelta(hours=9)
    assert end.astimezone(PRAGUE).hour == 8 and start.astimezone(PRAGUE).hour == 22


def test_prazska_noc_prechodu_na_zimni_cas_ma_11_hodin():
    # 25. 10. 2026 03:00 CEST → 02:00 CET. „Teď" = 10:00 CET = 09:00 UTC.
    now = _utc(2026, 10, 25, 9, 0)
    start, end = night_window(now, tz=PRAGUE)
    assert end - start == timedelta(hours=11)
    assert end.astimezone(PRAGUE).hour == 8 and start.astimezone(PRAGUE).hour == 22


def test_newyorska_noc_prechodu_na_zimni_cas_sedi_na_stenove_hodiny():
    # 1. 11. 2026 02:00 EDT → 01:00 EST. „Teď" = 10:00 EST = 15:00 UTC.
    now = _utc(2026, 11, 1, 15, 0)
    start, end = night_window(now, tz=NEW_YORK)
    assert start == _utc(2026, 11, 1, 2, 0)   # 22:00 EDT 31. 10.
    assert end == _utc(2026, 11, 1, 13, 0)    # 08:00 EST 1. 11.
    assert end - start == timedelta(hours=11)
    assert start.astimezone(NEW_YORK).hour == 22 and end.astimezone(NEW_YORK).hour == 8


# ═════════════════════════════════════════════════════════════════════════════
# 5) 🔴 KOTVA: alarmová cesta glykémie se nezměnila
# ═════════════════════════════════════════════════════════════════════════════
#
# PROČ: zóna pacienta je jen tlumení DOHLEDOVÝCH hlášení. Kdyby si někdo
# „při té příležitosti" sáhl na hypo/hyper vyhodnocení, byl by to zásah do
# bezpečnostní funkce zabalený jako drobnost s časovým pásmem.

def test_dohled_nesaha_na_alarmovou_cestu_ani_na_bolus():
    src = (BACKEND_ROOT / "services" / "patient_ops_service.py").read_text(encoding="utf-8")
    for forbidden in (
        "worst_case_per_source", "get_alarm_worst_case", "cgm_source_priority",
        "notification_service", "send_notification", "proactive_alerts",
        "suggest_bolus", "calculate_bolus", "bolus_calculator",
        "GlucoseReading.value",
    ):
        assert forbidden not in src, f"do dohledu se dostalo {forbidden!r}"


def test_alarmova_cesta_nezna_dohled_ani_jeho_nocni_okno():
    for rel in ("services/cgm_source_priority.py", "repositories/glucose_reading_repo.py"):
        src = (BACKEND_ROOT / rel).read_text(encoding="utf-8")
        for forbidden in ("patient_ops_service", "night_window", "resolve_patient_zone",
                          "TZ_SOURCE_"):
            assert forbidden not in src, f"{rel}: alarmová cesta nesmí znát {forbidden!r}"


def test_zona_je_dolozeni_a_nevstupuje_do_stavu_ani_duvodu():
    now = _utc(2026, 9, 23, 12, 0)
    for source in (TZ_SOURCE_PATIENT, TZ_SOURCE_FALLBACK, None):
        r = evaluate_patient(
            now=now, label="P-abcdef", cgm_last_at=now - timedelta(minutes=3),
            night_timestamps=[now - timedelta(hours=h) for h in range(1, 12)],
            heartbeat=_healthy_hb(now), thresholds=TH, tz=NEW_YORK, tz_source=source,
        )
        assert r["night_window"]["tz_source"] == source
        assert not any("tz" in reason or "zon" in reason for reason in r["reasons"])
        assert r["state"] in ops.STATE_ORDER


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
