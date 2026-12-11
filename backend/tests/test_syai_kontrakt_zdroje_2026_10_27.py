"""SYAI-1 (vlna Syai + R1 + Tvůj server, 27. 10. 2026) — serverová strana
nového CGM zdroje Syai (runbook vlny ``docs/RUNBOOK-VLNA-SYAI-R1-SERVER-2026-10-25.md`` §3.4).

KONTRAKT (⛔ ID se už NIKDY nemění):
  * ID zdroje v registru (guard / priorita / katalog) = ``syai``,
  * ``glucose_readings.source`` = ``syai_app``,
  * ``idempotency_key`` = ``syai_{date_ms // 1000}`` (telefon = jediný zapisovatel),
  * senzor ``syai_tag`` = 14 dní, rodina ``syai``,
  * popisek v reportu „Syai Tag".
Mobil drží protějšek v ``syai_kontrakt_zdroje_2026_10_27_test.dart``.

⭐ „Dnes spadne → po opravě projde": před vlnou server ``syai_app`` neznal ⇒
každá Syai glykémie z telefonu by skončila v ``rejected_items`` jako
``unknown_source`` (V5-Z2) a Syai by chyběl v alarmech serveru i v reportu.

⛔ Co se NEMĚNÍ (hlídá se tu taky): rozsah 0,5–40 mmol/L a ≤ 15 min do budoucna
platí pro Syai STEJNOU existující cestou jako pro Libre / Dexcom (⛔ nová
pravidla); hypo hodnota se guardem neoznačí nikdy; výpočet dávky beze změny
(otisky ``test_f9_nesaha_na_matematiku_2026_10_23.py``).

Čisté testy (bez DB) + DB testy příjmu a hypo-risku (fixtura ``db``).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from services import cgm_ingest_guard as guard
from services import cgm_source_priority as csp

SYAI_ID = "syai"
SYAI_SOURCE = "syai_app"


# ═════════════════════════════════════════════════════════════════════════════
# 1) Registr zdrojů a schéma příjmu (čisté)
# ═════════════════════════════════════════════════════════════════════════════

def test_syai_je_v_registru_zdroju_s_hodnotou_syai_app_2026_10_27():
    g = guard.get_guard_by_id(SYAI_ID)
    assert g is not None, "guard `syai` chybí ⇒ Syai nezná priorita, katalog ani statistiky"
    assert g.label == "Syai"
    assert g.source_values == (SYAI_SOURCE,)
    assert guard.get_guard_for_source(SYAI_SOURCE).id == SYAI_ID
    # Broadcast o senzoru nic neříká ⇒ jen heuristiky (jako Dexcom).
    assert g.provider_reports_sensor_state is False


def test_dosavadni_zdroje_v_registru_beze_zmeny_2026_10_27():
    """Regresní pojistka: Libre / Dexcom se přidáním Syai nezměnily."""
    libre = guard.get_guard_by_id("libre_linkup")
    dexcom = guard.get_guard_by_id("dexcom_share")
    assert libre.source_values == ("libre_api", "libre2", "libre3", "libre_ble")
    assert dexcom.source_values == ("dexcom_share", "dexcom_g7")
    assert guard.get_guard_for_source("manual") is None


def test_syai_zna_priorita_a_katalog_zdroju_2026_10_27():
    assert SYAI_ID in csp.known_source_ids()
    assert csp.source_id_for_reading(SYAI_SOURCE) == SYAI_ID
    katalog = {c["id"]: c for c in csp.source_catalog()}
    assert SYAI_ID in katalog
    # Uložená preference „prioritní Syai" se nezahodí jako neznámý zdroj.
    norm = csp.normalize_preference_payload({"mode": "prefer", "preferred": SYAI_ID})
    assert norm == {"mode": "prefer", "preferred": SYAI_ID}


def test_syai_app_je_znamy_zdroj_prijmu_2026_10_27():
    from schemas.glucose import KNOWN_GLUCOSE_SOURCES, GlucoseReadingItem

    assert SYAI_SOURCE in KNOWN_GLUCOSE_SOURCES
    item = GlucoseReadingItem(
        value=5.6,
        timestamp=datetime.now(timezone.utc),
        source=SYAI_SOURCE,
        idempotency_key="syai_1793000000",
    )
    assert item.source == SYAI_SOURCE


@pytest.mark.parametrize("hodnota", [0.4, 40.1])
def test_syai_rozsah_jako_dexcom_2026_10_27(hodnota):
    """K-VLNA-5: Syai = 0,5–40 mmol/L stejnou EXISTUJÍCÍ cestou (⛔ nová pravidla)."""
    from schemas.glucose import GlucoseReadingItem

    for zdroj in (SYAI_SOURCE, "dexcom_share"):
        with pytest.raises(ValidationError):
            GlucoseReadingItem(
                value=hodnota, timestamp=datetime.now(timezone.utc),
                source=zdroj, idempotency_key="k",
            )


def test_syai_hranice_rozsahu_projdou_2026_10_27():
    from schemas.glucose import GlucoseReadingItem

    for hodnota in (0.5, 40.0):
        GlucoseReadingItem(
            value=hodnota, timestamp=datetime.now(timezone.utc),
            source=SYAI_SOURCE, idempotency_key="k",
        )


def test_syai_budouci_cas_odmitnut_jako_u_ostatnich_2026_10_27():
    from schemas.glucose import GlucoseReadingItem

    with pytest.raises(ValidationError):
        GlucoseReadingItem(
            value=6.0,
            timestamp=datetime.now(timezone.utc) + timedelta(minutes=16),
            source=SYAI_SOURCE, idempotency_key="k",
        )


def test_idempotency_klic_syai_se_vejde_do_sloupce_2026_10_27():
    """`syai_{epoch_s}` (15 znaků) ≤ 36 (schéma i DB sloupec)."""
    from schemas.glucose import GlucoseReadingItem

    klic = f"syai_{1_793_000_000_000 // 1000}"
    assert len(klic) <= 36
    GlucoseReadingItem(value=6.0, timestamp=datetime.now(timezone.utc),
                       source=SYAI_SOURCE, idempotency_key=klic)


# ═════════════════════════════════════════════════════════════════════════════
# 2) Guard kvality — hypo se neoznačí nikdy, zamrzlá řada jako Dexcom
# ═════════════════════════════════════════════════════════════════════════════

NOW = datetime(2026, 10, 27, 3, 0, tzinfo=timezone.utc)


@dataclass
class _R:
    value: float
    timestamp: datetime
    raw_value: Optional[int] = None


def _rada(n: int, value: float, step_min: int = 5) -> list[_R]:
    start = NOW - timedelta(minutes=step_min * n)
    return [_R(value=value, timestamp=start + timedelta(minutes=i * step_min)) for i in range(n)]


def test_syai_hypo_zamrzla_rada_se_neoznaci_2026_10_27():
    """⛔ Alarmy mají přednost před čistotou dat: 3,2 × 24 bodů ⇒ 0 příznaků."""
    res = guard.evaluate(guard.get_guard_by_id(SYAI_ID), _rada(24, 3.2), now=NOW)
    assert len(res.flags) == 24
    assert res.flagged == 0


def test_syai_zamrzla_rada_nad_hypo_se_oznaci_ale_neztrati_2026_10_27():
    res = guard.evaluate(guard.get_guard_by_id(SYAI_ID), _rada(24, 8.4), now=NOW)
    assert len(res.flags) == 24          # nic se nezahazuje
    assert res.flagged > 0
    assert set(f for f in res.flags if f) == {"frozen"}


# ═════════════════════════════════════════════════════════════════════════════
# 3) Senzor, report, datový kontrakt (čisté)
# ═════════════════════════════════════════════════════════════════════════════

def test_syai_senzor_14_dni_rodina_syai_2026_10_27():
    from services import sensor_lifetime as sl

    assert sl.default_duration_days("syai_tag") == 14
    assert sl.default_duration_days("syai") == 14
    assert sl.family_of("syai_tag") == "syai"
    assert sl.family_of("SYAI") == "syai"
    # regrese
    assert sl.family_of("libre3") == "libre"
    assert sl.family_of("dexcom_g7") == "dexcom"
    assert sl.family_of("neco_jineho") is None


def test_syai_popisek_v_reportu_2026_10_27():
    from routers.export_report import _cgm_source_label

    assert _cgm_source_label(SYAI_SOURCE) == "Syai Tag"
    assert _cgm_source_label(SYAI_ID) == "Syai Tag"
    assert _cgm_source_label("dexcom_share") == "Dexcom"
    assert _cgm_source_label("libre_api") == "FreeStyle Libre 2+"
    assert _cgm_source_label(None) == "FreeStyle Libre 2+"


def test_syai_rodina_datoveho_kontraktu_striktni_10_min_2026_10_27():
    from services import cgm_data_contract as cdc

    assert cdc._source_family(SYAI_SOURCE) == "syai"
    cfg = cdc.ContractConfig()
    assert cfg.path_gap_for("syai") == timedelta(minutes=10)
    assert cfg.path_gap_for("libre") == timedelta(minutes=16)


# ═════════════════════════════════════════════════════════════════════════════
# 4) DB: příjem z telefonu (V5-Z2) a hypo-risk se Syai
# ═════════════════════════════════════════════════════════════════════════════

URL = "/api/v1/glucose/readings/"


def _r(value: float, source: str, *, minut_zpet: int = 0, klic: str | None = None) -> dict:
    return {
        "value": value,
        "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=minut_zpet)).isoformat(),
        "source": source,
        "idempotency_key": klic or str(uuid.uuid4()),
    }


async def _pocet(db, user_id: int, source: str) -> int:
    from models.glucose_reading import GlucoseReading

    q = select(func.count()).select_from(GlucoseReading).where(
        GlucoseReading.user_id == user_id, GlucoseReading.source == source,
    )
    return (await db.execute(q)).scalar_one()


async def test_syai_z_telefonu_se_ulozi_neni_unknown_source_2026_10_27(
    client, auth_headers, db, test_user,
):
    """🔴 Dnes spadne: `syai_app` ⇒ `rejected_items` / `unknown_source`.
    🟢 Po opravě: uloženo vedle Libre, nic odmítnuto."""
    body = {"readings": [
        _r(6.2, "libre_api", minut_zpet=6),
        _r(3.1, SYAI_SOURCE, minut_zpet=5, klic="syai_1793000000"),
    ]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 2
    assert data["rejected_items"] == []
    assert await _pocet(db, test_user.id, SYAI_SOURCE) == 1


async def test_syai_dedup_stejny_klic_jednou_2026_10_27(client, auth_headers, db, test_user):
    """Tentýž bod Syai odeslaný 2× (fronta ze dvou izolátů / opakovaný push) ⇒ 1 řádek."""
    bod = _r(5.5, SYAI_SOURCE, minut_zpet=3, klic="syai_1793000300")
    r1 = await client.post(URL, json={"readings": [bod]}, headers=auth_headers)
    r2 = await client.post(URL, json={"readings": [bod]}, headers=auth_headers)
    assert r1.status_code == r2.status_code == 201
    assert r2.json()["duplicate_count"] == 1
    assert await _pocet(db, test_user.id, SYAI_SOURCE) == 1


async def test_syai_mimo_rozsah_odmitnut_po_polozkach_2026_10_27(client, auth_headers, db, test_user):
    """Rozsah stejnou cestou jako Libre: položka mimo 0,5–40 ⇒ jen ona odmítnuta."""
    body = {"readings": [
        _r(45.0, SYAI_SOURCE, minut_zpet=4),
        _r(6.0, SYAI_SOURCE, minut_zpet=3),
    ]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 1
    assert [r["index"] for r in data["rejected_items"]] == [0]
    assert await _pocet(db, test_user.id, SYAI_SOURCE) == 1


_seq = {"n": 0}


def _reading(user_id: int, value: float, minutes_ago: float, source: str):
    from models.glucose_reading import GlucoseReading

    _seq["n"] += 1
    return GlucoseReading(
        user_id=user_id, value=value,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
        source=source,
        idempotency_key=f"sy27-{source[:6]}-{_seq['n']}-{int(minutes_ago * 60)}",
        is_calibration=False,
    )


async def test_syai_hypo_jen_na_syai_zazvoni_2026_10_27(db, test_user):
    """🔔 Libre 6,0 a Syai 3,2 (oba čerstvé), priorita nenastavená ⇒ hypo-risk
    bere 3,2 (O1 → c: nejhorší z čerstvých). Bez registru by Syai hodnota
    zmizela za Libre."""
    from routers.statistics import calculate_risk_score

    uid = test_user.id
    for r in [
        _reading(uid, 6.0, 0.5, "libre_api"),
        _reading(uid, 6.0, 2, "libre_api"),
        _reading(uid, 6.0, 4, "libre_api"),
        _reading(uid, 3.2, 3, SYAI_SOURCE),
        _reading(uid, 3.8, 8, SYAI_SOURCE),
        _reading(uid, 4.4, 13, SYAI_SOURCE),
    ]:
        db.add(r)
    await db.flush()

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2
