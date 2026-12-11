# -*- coding: utf-8 -*-
"""⭐ Vyhodnocení alarmů v2 — „nevíme“ ⛔ není „planý poplach“ (V1-G2, 25. 9. 2026).

## Proč (NEW01 · NEW02 · C16 — ROZHODNUTI-FINAL sekce 5)

Monitor ``tasks/notification_outcome_monitor`` z 24. 9. zapisoval ``miss``
(= planý poplach) i tehdy, když v 60min okně po alarmu přišlo **jediné** čtení
(výpadek CGM, Libre dosync později) — a četl ⛔ všechny zdroje najednou (jeden
nízký údaj druhého senzoru nebo ručního glukometru = ``hit``).

⭐⭐ Doktrína: *„Naměřená 0 je výsledek; chybějící údaj je neznalost.“* (DK11)

Co tenhle soubor zamyká:
  * NEW01 — ``miss`` jen při dostatečném pokrytí okna (max. mezera ≤ 15 min až
    do konce okna, jeden zdroj); jinak ❔ ``unknown`` (sloupec ``outcome`` zůstane
    NULL a zkusí se znovu; ``na`` až když okno vypadne z dosyncu).
  * NEW02 — klasifikace z PRIORITNÍHO zdroje (DK2); počet zdrojů, min/max po
    zdrojích, příznak rozporu (> 1 mmol/l současně) ⇒ ❔ ``unknown``.
  * C16 — totéž okno i pro starý sloupec ``outcome``; zásah (rescue) v okně
    ⛔ není ``miss``; ``bolus_outcome_monitor`` hlídá ROZLOŽENÍ, ne jen počet.
  * Záznam nese NOVOU verzi kontraktu ``notif-outcome-v2-…``; v1 řádky se
    ⛔ nepřepisují.

⚠️ Modelová čísla ze zadání: 1 čtení 5,0 · Dexcom 12 bodů · mezera 25 min ·
Libre 3,5 + Dexcom 5,0 současně.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import database
from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.notification_log import NotificationLog
from models.rescue_event import RescueEvent
from models.user_profile import UserProfile
from tasks import bolus_outcome_monitor as bom
from tasks import notification_outcome_monitor as nom
from tasks import task_registry as reg

DEX = "dexcom_share"
LIBRE = "libre_api"


# ── pomůcky ────────────────────────────────────────────────────────────────

class _Ctx:
    """``AsyncSessionLocal()`` → testovací session (savepoint z fixture ``db``)."""

    def __init__(self, db):
        self._db = db

    async def __aenter__(self):
        return self._db

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def prostredi(db, monkeypatch):
    """Monitor jde přes testovací session; záznam výsledku zapnutý + souhlas."""
    from config import settings

    reg.reset_for_tests()
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _Ctx(db))
    monkeypatch.setattr(settings, "task_outcome_recording_enabled", True, raising=False)

    async def _souhlas(_db, _uid):
        return True

    monkeypatch.setattr(nom, "_ma_souhlas_care_analytics", _souhlas)
    yield db
    reg.reset_for_tests()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _cteni(uid, ts, value, source=DEX, **kw):
    return GlucoseReading(
        user_id=uid, value=value, timestamp=ts, source=source,
        idempotency_key=str(uuid.uuid4()), **kw,
    )


async def _alarm(db, uid, fired, typ="low", **kw) -> NotificationLog:
    n = NotificationLog(user_id=uid, type=typ, fired_at=fired, cgm_value=kw.pop("cgm_value", 5.0), **kw)
    db.add(n)
    await db.flush()
    return n


async def _rada(db, uid, start, minuty, value, source=DEX):
    for m in minuty:
        v = value(m) if callable(value) else value
        db.add(_cteni(uid, start + timedelta(minutes=m), v, source))
    await db.flush()


async def _znovu(db, n) -> NotificationLog:
    return (await db.execute(
        select(NotificationLog).where(NotificationLog.id == n.id)
    )).scalar_one()


def _eval(n) -> dict:
    return (n.extra or {}).get(nom.EXTRA_KLIC) or {}


def _soucty() -> dict:
    t = reg.snapshot()["tasks"][reg.TASK_NOTIFICATION_OUTCOME]
    return {"hit": t["outcome_hit"], "miss": t["outcome_miss"], "unknown": t["outcome_unknown"]}


PLNE_OKNO = list(range(0, 60, 5))  # Dexcom: 12 bodů po 5 min (0 … 55)


# ═══════════════════════════════════════════════════════════════════════════
# NEW01 — „miss“ jen při dostatečném pokrytí okna
# ═══════════════════════════════════════════════════════════════════════════

async def test_new01_jedno_cteni_5_0_neni_plany_poplach(prostredi, test_user):
    """⭐ Hypo alarm, v okně JEDINÉ čtení 5,0 (výpadek CGM) ⇒ ⛔ ne ``miss``.
    Dosync může ještě přijít ⇒ sloupec ``outcome`` zůstane NULL (zkusí se znovu)."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [10], 5.0)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome != nom.OUTCOME_MISS, "jediné čtení v okně ⇒ planý poplach (NEW01)"
    assert n.outcome is None, "při nedostatku dat se má zkusit znovu (outcome NULL)"
    assert _soucty()["miss"] == 0


async def test_new01_dexcom_12_bodu_bez_hypa_je_miss_a_nese_v2(prostredi, test_user):
    """⭐ Plné pokrytí (Dexcom 12 bodů) a žádné hypo ⇒ ``miss`` je oprávněný.
    Záznam nese NOVOU verzi kontraktu v2 a údaj o pokrytí."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 5.5)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == nom.OUTCOME_MISS
    z = _eval(n)
    assert z.get("kontrakt", "").startswith("notif-outcome-v2-"), z
    assert z["vysledek"] == "miss"
    assert z["pokryti_ok"] is True
    assert z["max_mezera_min"] <= 15
    assert z["zdroj"] is None  # v1 význam: zdroj POTVRZENÍ — u miss žádné není
    assert z["zdroj_klasifikace"] == "dexcom_share"
    assert z["pocet_zdroju"] == 1
    assert z["rozpor"] is False
    assert _soucty() == {"hit": 0, "miss": 1, "unknown": 0}


async def test_new01_mezera_25_min_je_nevime(prostredi, test_user):
    """⭐ Uprostřed okna díra 25 min ⇒ nevíme, co se v ní dělo ⇒ ⛔ ne ``miss``."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [0, 5, 10, 15, 40, 45, 50, 55, 60], 6.0)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome != nom.OUTCOME_MISS, "mezera 25 min ⇒ planý poplach (NEW01)"
    assert n.outcome is None


async def test_new01_konec_okna_bez_dat_je_nevime(prostredi, test_user):
    """🪤 Pokrytí se měří „až do konce okna“: data jen v první půlce ⇒ nevíme."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [0, 5, 10, 15, 20, 25, 30], 6.0)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome is None


async def test_new01_po_vyprseni_dosyncu_je_na_a_nevime_ne_miss(prostredi, test_user):
    """⭐ Když už dosync nepřijde (okno vypadává z lookbacku), řádek se uzavře
    jako ``na`` / ❔ ``unknown`` — ⛔ nikdy ``miss`` a ⛔ nezmizí potichu."""
    db = prostredi
    po = getattr(nom, "NEVIME_UZAVRIT_PO", timedelta(days=13))
    fired = _now() - po - timedelta(hours=1)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [10], 5.0)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == nom.OUTCOME_NA, n.outcome
    z = _eval(n)
    assert z["vysledek"] == reg.OUTCOME_UNKNOWN
    assert z["duvod"] == "malo_dat"
    assert z["kontrakt"].startswith("notif-outcome-v2-")
    s = _soucty()
    assert s["miss"] == 0 and s["unknown"] == 1
    # ⭐ unknown se ⛔ nepočítá do úspěšnosti: hit/(hit+miss) ⇒ nic k počítání
    t = reg.snapshot()["tasks"][reg.TASK_NOTIFICATION_OUTCOME]
    assert t["outcome_hit_rate_pct"] is None


async def test_new01_prazdne_okno_se_po_vyprseni_uzavre_jako_nevime(prostredi, test_user):
    """„Nic nezmizí potichu“: okno úplně bez dat se po vypršení dosyncu uzavře
    jako ❔ (dřív zůstalo NULL navždy a vypadlo z lookbacku)."""
    db = prostredi
    po = getattr(nom, "NEVIME_UZAVRIT_PO", timedelta(days=13))
    fired = _now() - po - timedelta(hours=1)
    n = await _alarm(db, test_user.id, fired)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == nom.OUTCOME_NA
    assert _eval(n)["vysledek"] == reg.OUTCOME_UNKNOWN


async def test_new01_namereny_hit_i_z_jedineho_cteni_plati(prostredi, test_user):
    """⭐ Naměřené hypo je výsledek: jediné čtení 3,5 z CGM ⇒ ``hit`` (⛔ neztrácí
    se, jen ``miss`` potřebuje pokrytí)."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [20], 3.5)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == nom.OUTCOME_HIT
    assert _eval(n)["pokryti_ok"] is False
    assert _eval(n)["lead_min"] == 20.0


# ═══════════════════════════════════════════════════════════════════════════
# NEW02 — rozpor senzorů + klasifikace z prioritního zdroje
# ═══════════════════════════════════════════════════════════════════════════

async def test_new02_libre_3_5_a_dexcom_5_0_soucasne_je_rozpor(prostredi, test_user):
    """⭐ Libre 3,5 a Dexcom 5,0 ve stejných chvílích ⇒ rozpor (> 1 mmol/l).
    ⛔ Výsledek nesmí být čistý ``hit`` (dnes: min přes všechny zdroje = hit)."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 3.5, LIBRE)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 5.0, DEX)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    z = _eval(n)
    assert n.outcome != nom.OUTCOME_HIT, "rozpor senzorů ⇒ čistý hit (NEW02)"
    assert z.get("rozpor") is True, z
    assert z["pocet_zdroju"] == 2
    assert z["vysledek"] != "hit"
    assert z["duvod"] == "rozpor"
    # min/max po zdrojích (id z registru zdrojů)
    assert z["zdroje"]["libre_linkup"]["min"] == 3.5
    assert z["zdroje"]["dexcom_share"]["max"] == 5.0


async def test_new02_klasifikuje_prioritni_zdroj(prostredi, test_user):
    """⭐ DK2: dvě CGM ⇒ platí prioritní. Prioritní Dexcom 4,4–4,6 (bez hypa),
    Libre sklouzne na 3,7 (rozdíl < 1 ⇒ ⛔ rozpor) ⇒ ``miss`` z Dexcomu.
    Dnes: min přes VŠECHNY zdroje ⇒ ``hit`` z neprioritního Libre."""
    db = prostredi
    db.add(UserProfile(
        user_id=test_user.id,
        data_source_preferences={"cgm": {"mode": "prefer", "preferred": "dexcom_share"}},
    ))
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 4.5, DEX)
    await _rada(db, test_user.id, fired, PLNE_OKNO, lambda m: 3.7 if m == 30 else 4.4, LIBRE)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    z = _eval(n)
    assert n.outcome == nom.OUTCOME_MISS, n.outcome
    assert z["zdroj_klasifikace"] == "dexcom_share"
    assert z["pocet_zdroju"] == 2 and z["rozpor"] is False


async def test_new02_prioritni_libre_s_hypem_je_hit(prostredi, test_user):
    """Zrcadlo: táž data, prioritní Libre ⇒ ``hit`` (lead 30 min, zdroj Libre)."""
    db = prostredi
    db.add(UserProfile(
        user_id=test_user.id,
        data_source_preferences={"cgm": {"mode": "prefer", "preferred": "libre_linkup"}},
    ))
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 4.5, DEX)
    await _rada(db, test_user.id, fired, PLNE_OKNO, lambda m: 3.7 if m == 30 else 4.4, LIBRE)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    z = _eval(n)
    assert n.outcome == nom.OUTCOME_HIT
    assert z["zdroj"] == LIBRE and z["lead_min"] == 30.0


async def test_new02_jen_rucni_glukometr_je_nevime(prostredi, test_user):
    """⭐ Okno jen s ručním glukometrem (3,5) ⇒ ❔ ⛔ ne ``hit`` (dnes hit) —
    prst není průběžné měření senzoru a pokrytí okna z něj nevznikne."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, [15, 45], 3.5, "manual")

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome is None, n.outcome


async def test_new02_kalibrace_a_smazane_se_nepocitaji(prostredi, test_user):
    """Kalibrace ani smazané čtení nejsou měření senzoru (filtr jako
    ``glucose_reading_repo``)."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 5.5)
    db.add(_cteni(test_user.id, fired + timedelta(minutes=12), 3.0, is_calibration=True))
    db.add(_cteni(test_user.id, fired + timedelta(minutes=13), 3.0, is_deleted=True))
    await db.flush()

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == nom.OUTCOME_MISS


# ═══════════════════════════════════════════════════════════════════════════
# C16 — zásah (rescue) v okně ⛔ není miss; staré v1 řádky se nepřepisují
# ═══════════════════════════════════════════════════════════════════════════

async def test_c16_rescue_v_okne_neni_miss(prostredi, test_user):
    """⭐ Hypo alarm, pacient hned snědl hroznový cukr ⇒ glykémie nespadla.
    To ⛔ není planý poplach — alarm zafungoval a zásah výsledek zakryl."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 4.4)
    db.add(RescueEvent(user_id=test_user.id, timestamp=fired + timedelta(minutes=5),
                       carbs_grams=15))
    await db.flush()

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome != nom.OUTCOME_MISS, "zásah v okně ⇒ planý poplach (C16)"
    assert n.outcome == nom.OUTCOME_NA
    z = _eval(n)
    assert z["vysledek"] == reg.OUTCOME_UNKNOWN and z["duvod"] == "zasah"
    assert z["zasah"] is True
    assert _soucty()["miss"] == 0


async def test_c16_smazany_rescue_se_nepocita(prostredi, test_user):
    db = prostredi
    fired = _now() - timedelta(hours=3)
    n = await _alarm(db, test_user.id, fired)
    await _rada(db, test_user.id, fired, PLNE_OKNO, 4.4)
    db.add(RescueEvent(user_id=test_user.id, timestamp=fired + timedelta(minutes=5),
                       carbs_grams=15, is_deleted=True))
    await db.flush()

    await nom._evaluate_user(test_user.id)

    assert (await _znovu(db, n)).outcome == nom.OUTCOME_MISS


async def test_v1_radky_se_neprepisuji(prostredi, test_user):
    """⛔ Staré (v1) vyhodnocené řádky zůstávají, jak jsou."""
    db = prostredi
    fired = _now() - timedelta(hours=3)
    v1 = {"vysledek": "miss", "kontrakt": "notif-outcome-v1-2026-09-24"}
    n = await _alarm(db, test_user.id, fired, outcome="miss",
                     extra={nom.EXTRA_KLIC: dict(v1)})
    await _rada(db, test_user.id, fired, [10], 5.0)

    await nom._evaluate_user(test_user.id)

    n = await _znovu(db, n)
    assert n.outcome == "miss"
    assert _eval(n) == v1


def test_verze_kontraktu_v2_a_v1_zustava_pojmenovana():
    assert nom.VYSLEDEK_KONTRAKT_VERZE.startswith("notif-outcome-v2-2026-09-2")
    assert nom.VYSLEDEK_KONTRAKT_VERZE_V1 == "notif-outcome-v1-2026-09-24"


# ═══════════════════════════════════════════════════════════════════════════
# Čisté pomůcky (bez DB)
# ═══════════════════════════════════════════════════════════════════════════

def test_max_mezera_pocita_i_zacatek_a_konec_okna():
    t0 = datetime(2026, 9, 25, 2, 0, tzinfo=timezone.utc)
    konec = t0 + timedelta(minutes=60)
    body = [t0 + timedelta(minutes=m) for m in PLNE_OKNO]
    assert nom._max_mezera_min(body, t0, konec) == 5.0
    assert nom._max_mezera_min([t0 + timedelta(minutes=10)], t0, konec) == 50.0
    assert nom._max_mezera_min([], t0, konec) == 60.0


# ═══════════════════════════════════════════════════════════════════════════
# C16 — bolus_outcome_monitor: ROZLOŽENÍ, ne jen počet
# ═══════════════════════════════════════════════════════════════════════════

async def _bolus(db, uid, dose_ts):
    sug = BolusSuggestion(user_id=uid, suggested_dose=3.0, current_cgm=7.0)
    db.add(sug)
    await db.flush()
    db.add(InsulinDose(
        user_id=uid, amount=3.0, insulin_type="rapid", insulin_name="Fiasp",
        timestamp=dose_ts, source="manual", idempotency_key=str(uuid.uuid4()),
        bolus_suggestion_id=sug.id,
    ))
    await db.flush()
    return sug


async def _sug_znovu(db, sug):
    return (await db.execute(
        select(BolusSuggestion).where(BolusSuggestion.id == sug.id)
    )).scalar_one()


async def test_c16_bolus_8_cteni_nahromadenych_na_zacatku_je_null(prostredi, test_user):
    """⭐ 8 čtení v prvních 35 min ze 4 h ⇒ počet (≥ 6) sedí, rozložení ne ⇒
    outcome zůstane NULL (dnes se spočítá z první půlhodiny)."""
    db = prostredi
    dose_ts = _now() - timedelta(hours=5)
    sug = await _bolus(db, test_user.id, dose_ts)
    await _rada(db, test_user.id, dose_ts, range(0, 40, 5), 7.0)

    await bom._evaluate_user(test_user.id)

    assert (await _sug_znovu(db, sug)).outcome is None


async def test_c16_bolus_plne_pokryti_se_spocita(prostredi, test_user):
    db = prostredi
    dose_ts = _now() - timedelta(hours=5)
    sug = await _bolus(db, test_user.id, dose_ts)
    await _rada(db, test_user.id, dose_ts, range(0, 241, 5), 7.0)

    await bom._evaluate_user(test_user.id)

    sug = await _sug_znovu(db, sug)
    assert sug.outcome is not None
    assert sug.outcome["n_readings"] == 49
