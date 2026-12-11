"""V5-Z2 — NEW22 serverová strana + P4 (c): neznámý zdroj glykémie se odmítá
PO POLOŽKÁCH, ne celou dávkou (audit 2026-09-23, vlna V5).

Rozhodnutí majitele **O2 → odstranit most Juggluco úplně** (konec V1, 25. 9.):
    „nepoužívám → možná bych to z aplikace kompletně vymazal"
+ zásada **O2 c** (DK11): server má neznámý zdroj odmítat **po položkách**
(`rejected_items`), ⛔ ne 422 na celou dávku — jedna položka nesmí potichu
zablokovat ostatní glykémie z telefonu.

Co tu hlídáme:

1. ⭐ Dávka „Libre + Juggluco + mock" ⇒ 201, dvě uložené, Juggluco v
   `rejected_items` s kódem `unknown_source` (dnes 422 a neuloží se NIC).
2. ⭐ Odmítnutí je VIDĚT (DK11): WARNING do logu + počet v odpovědi.
3. Kontrakt staré APK 1.15: `rejected_items[].index` + `reason` zůstávají,
   `accepted + duplicate + rejected == odeslané` (jinak mobil nechá vše čekat).
4. Historické řádky se zdrojem `juggluco*` se ⛔ nemažou a dál se čtou
   (glykémie, statistiky, report, CSV, GDPR export) — regresní pojistky.
5. Alarmová cesta: uložená priorita `juggluco` ⇒ „bez priority" (nespadne).

⭐ Testy označené „regresní pojistka" dnes procházejí (chrání, aby odstranění
zdroje nic nerozbilo); ostatní dnes spadnou.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from models.glucose_reading import GlucoseReading
from models.user_profile import UserProfile

URL = "/api/v1/glucose/readings/"


def _r(value: float, source: str, *, minut_zpet: int = 0) -> dict:
    return {
        "value": value,
        "timestamp": (
            datetime.now(timezone.utc) - timedelta(minutes=minut_zpet)
        ).isoformat(),
        "source": source,
        "idempotency_key": str(uuid.uuid4()),
    }


async def _pocet(db, user_id: int, source: str | None = None) -> int:
    q = select(func.count()).select_from(GlucoseReading).where(
        GlucoseReading.user_id == user_id
    )
    if source is not None:
        q = q.where(GlucoseReading.source == source)
    return (await db.execute(q)).scalar_one()


# ═════════════════════════════════════════════════════════════════════════════
# 1) Příjem — odmítnutí po položkách
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_juggluco_polozka_odmitnuta_zbytek_ulozen(client, auth_headers, db, test_user):
    """Modelová situace: telefon má ve frontě 3 glykémie — Libre 6,2, Juggluco
    6,1 (starý most) a ruční 5,9. Dnes: 422 ⇒ na server nejde ANI Libre.
    Po opravě: Libre a ruční uložené, Juggluco odmítnutý s důvodem."""
    body = {"readings": [
        _r(6.2, "libre_api", minut_zpet=10),
        _r(6.1, "juggluco_bridge", minut_zpet=9),
        _r(5.9, "manual", minut_zpet=8),
    ]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 2
    assert data["duplicate_count"] == 0
    assert len(data["rejected_items"]) == 1
    rej = data["rejected_items"][0]
    assert rej["index"] == 1
    assert rej["code"] == "unknown_source"
    assert rej["permanent"] is True
    assert "juggluco_bridge" in rej["reason"]
    assert data["rejected_unknown_source_count"] == 1

    assert await _pocet(db, test_user.id) == 2
    assert await _pocet(db, test_user.id, "libre_api") == 1
    assert await _pocet(db, test_user.id, "manual") == 1
    assert await _pocet(db, test_user.id, "juggluco_bridge") == 0


@pytest.mark.asyncio
async def test_cela_davka_neznamych_zdroju_neni_422(client, auth_headers, db, test_user):
    """I dávka jen z neznámých zdrojů ⇒ 201 + každá položka v `rejected_items`
    (⛔ ne 422, který mobil nerozliší od rozbitého požadavku)."""
    body = {"readings": [_r(6.0, "juggluco"), _r(6.1, "xdrip_neco")]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 0
    assert [r["index"] for r in data["rejected_items"]] == [0, 1]
    assert {r["code"] for r in data["rejected_items"]} == {"unknown_source"}
    assert data["rejected_unknown_source_count"] == 2
    assert await _pocet(db, test_user.id) == 0


@pytest.mark.asyncio
async def test_kontrakt_stare_apk_1_15_pocty_sedi(client, auth_headers):
    """Mobil 1.15 (`sync_service._pushGlucoseReadings`) označí odeslané jen když
    `accepted + duplicate + len(rejected) == odeslané` a čte `index`."""
    prvni = _r(6.2, "libre_api")
    await client.post(URL, json={"readings": [prvni]}, headers=auth_headers)
    body = {"readings": [prvni, _r(6.1, "juggluco_bridge"), _r(5.0, "dexcom_share")]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["accepted_count"] == 1
    assert data["duplicate_count"] == 1
    assert data["accepted_count"] + data["duplicate_count"] + len(data["rejected_items"]) == 3
    for r in data["rejected_items"]:
        assert isinstance(r["index"], int)
        assert isinstance(r["reason"], str) and r["reason"]


@pytest.mark.asyncio
async def test_zname_zdroje_se_prijmou_vsechny(client, auth_headers):
    """Regresní pojistka: každý zdroj z registru projde beze změny."""
    from schemas.glucose import KNOWN_GLUCOSE_SOURCES

    body = {"readings": [
        _r(6.0, s, minut_zpet=i) for i, s in enumerate(sorted(KNOWN_GLUCOSE_SOURCES))
    ]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == len(KNOWN_GLUCOSE_SOURCES)
    assert data["rejected_items"] == []
    assert data["rejected_unknown_source_count"] == 0


@pytest.mark.asyncio
async def test_jina_chyba_polozky_zustava_422(client, auth_headers):
    """Rozsah změny V5-Z2: po položkách jen NEZNÁMÝ ZDROJ (O2 c).

    ⭐ PA-P1 — vědomá změna podle rozhodnutí **O138 → B** (27. 9. 2026): i
    hodnota mimo rozsah chodí po položkách, ale s JINÝM kódem
    (``out_of_range``), ⛔ ne ``unknown_source`` — počítadlo neznámého zdroje
    se nesmí plést. (Jméno testu ponecháno kvůli dohledatelnosti v záznamech.)
    """
    resp = await client.post(
        URL, json={"readings": [_r(50.0, "libre_api")]}, headers=auth_headers
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert [r["code"] for r in data["rejected_items"]] == ["out_of_range"]
    assert data["rejected_unknown_source_count"] == 0
    assert data["accepted_count"] == 0


@pytest.mark.asyncio
async def test_prilis_dlouhy_zdroj_je_422(client, auth_headers):
    """Zdroj delší než DB sloupec (50) je rozbitá položka, ne „neznámý zdroj".

    ⭐ PA-P1 — vědomá změna podle rozhodnutí **O138 → B**: rozbitá položka se
    odmítá PO POLOŽKÁCH jako ``invalid_item`` (trvale), ⛔ ne 422 na celou
    dávku a ⛔ ne ``unknown_source``. (Jméno testu ponecháno.)
    """
    resp = await client.post(
        URL, json={"readings": [_r(6.0, "x" * 51)]}, headers=auth_headers
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert [(r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        ("invalid_item", True)
    ]
    assert data["rejected_unknown_source_count"] == 0


# ═════════════════════════════════════════════════════════════════════════════
# 2) DK11 — odmítnutí je vidět
# ═════════════════════════════════════════════════════════════════════════════

class _SpionLog:
    def __init__(self):
        self.udalosti: list[tuple[str, str, dict]] = []

    def _zapis(self, uroven):
        def f(event, **kw):
            self.udalosti.append((uroven, event, kw))
        return f

    def __getattr__(self, jmeno):
        if jmeno in ("warning", "info", "error", "debug", "exception"):
            return self._zapis(jmeno)
        raise AttributeError(jmeno)


@pytest.mark.asyncio
async def test_odmitnuti_je_warning_v_logu(client, auth_headers, monkeypatch):
    from services import glucose_service

    spion = _SpionLog()
    monkeypatch.setattr(glucose_service, "logger", spion)
    body = {"readings": [_r(6.2, "libre_api"), _r(6.1, "juggluco_bridge")]}
    resp = await client.post(URL, json=body, headers=auth_headers)
    assert resp.status_code == 201

    varovani = [u for u in spion.udalosti if u[1] == "glucose.batch_item_unknown_source"]
    assert len(varovani) == 1
    uroven, _, kw = varovani[0]
    assert uroven == "warning"
    assert kw["source"] == "juggluco_bridge"
    assert kw["error_code"] == "unknown_source"
    souhrn = [u for u in spion.udalosti if u[1] == "glucose.batch_processed"]
    assert souhrn and souhrn[0][2]["rejected_unknown_source"] == 1


def test_nove_klice_logu_jsou_na_allowlistu():
    """Jinak z nich v telemetrii zbyde jen `dropped_keys` (V5-B Předat 4)."""
    from utils.log_redaction import LOG_CONTEXT_ALLOWLIST

    for klic in ("index", "rejected_unknown_source", "error_code", "source"):
        assert klic in LOG_CONTEXT_ALLOWLIST, klic


# ═════════════════════════════════════════════════════════════════════════════
# 3) Historická data se zdrojem juggluco — nemažou se, čtou se (pojistky)
# ═════════════════════════════════════════════════════════════════════════════

async def _historie(db, user_id: int) -> None:
    now = datetime.now(timezone.utc)
    for i in range(36):  # 3 h po 5 min, dva zdroje souběžně
        ts = now - timedelta(minutes=5 * i + 30)
        db.add(GlucoseReading(
            user_id=user_id, value=6.0 + (i % 5) * 0.3, timestamp=ts,
            source="juggluco_bridge", idempotency_key=str(uuid.uuid4()),
        ))
        db.add(GlucoseReading(
            user_id=user_id, value=6.1 + (i % 4) * 0.3, timestamp=ts,
            source="libre_api", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


@pytest.mark.asyncio
async def test_historicka_juggluco_data_se_ctou(client, auth_headers, db, test_user):
    """Regresní pojistka (NEW22): odstranění zdroje z registru nesmí shodit čtení."""
    await _historie(db, test_user.id)

    r = await client.get(URL, params={"limit": 1440}, headers=auth_headers)
    assert r.status_code == 200, r.text
    zdroje = {i["source"] for i in r.json()["items"]}
    assert "juggluco_bridge" in zdroje

    for cesta, params in (
        ("/api/v1/statistics/cgm-stats", {"days": 1}),
        ("/api/v1/statistics/data-quality", {"days": 7}),
        ("/api/v1/statistics/daily-tir", {"days": 7}),
        ("/api/v1/export/report-data", {"days": 7}),
        ("/api/v1/export/agp-data", {"days": 7}),
    ):
        resp = await client.get(cesta, params=params, headers=auth_headers)
        assert resp.status_code == 200, f"{cesta}: {resp.status_code} {resp.text[:300]}"

    csv = await client.get("/api/v1/export/csv/cgm", params={"days": 1}, headers=auth_headers)
    assert csv.status_code == 200
    assert "juggluco_bridge" in csv.text

    exp = await client.get("/api/v1/data/export", params={"format": "json"}, headers=auth_headers)
    assert exp.status_code == 200
    assert "juggluco_bridge" in exp.text

    # ⛔ nic se nesmazalo
    assert await _pocet(db, test_user.id, "juggluco_bridge") == 36


# ═════════════════════════════════════════════════════════════════════════════
# 4) Alarmová cesta — uložená priorita `juggluco` ⇒ „bez priority"
# ═════════════════════════════════════════════════════════════════════════════

def test_ulozena_priorita_juggluco_je_bez_priority():
    from services import cgm_source_priority as csp

    for preferred in ("juggluco", "juggluco_bridge"):
        pref = csp.parse_preference({"cgm": {"mode": "prefer", "preferred": preferred}})
        assert pref.is_latest is True
        assert pref == csp.DEFAULT_PREFERENCE
        assert csp.preferred_source_values(pref) is None
        # uložit novou takovou prioritu nejde
        assert csp.normalize_preference_payload({"mode": "prefer", "preferred": preferred}) is None


def test_alarmovy_vyber_ignoruje_juggluco_a_bere_libre():
    """Simulace noci: v DB leží čerstvý bod `juggluco_bridge` 3,1 (starý most)
    a Libre 3,4. Juggluco NENÍ senzor z registru ⇒ do arbitráže nepatří, alarm
    jede z Libre (3,4 ⇒ hypo alarm pořád přijde). Nespadne."""
    from types import SimpleNamespace

    from services import cgm_source_priority as csp

    now = datetime.now(timezone.utc)
    body = [
        SimpleNamespace(value=3.1, timestamp=now - timedelta(minutes=1), source="juggluco_bridge"),
        SimpleNamespace(value=3.4, timestamp=now - timedelta(minutes=2), source="libre_api"),
    ]
    pref = csp.parse_preference({"cgm": {"mode": "prefer", "preferred": "juggluco"}})
    vybrano = csp.select_for_alarm(body, pref, now=now)
    assert vybrano is not None
    assert vybrano.source_id == "libre_linkup"
    assert vybrano.value == pytest.approx(3.4)


@pytest.mark.asyncio
async def test_hypo_risk_s_ulozenou_prioritou_juggluco(client, auth_headers, db, test_user):
    """Serverové hypo-risk skóre (vstup alarmové cesty) nespadne na uložené
    prioritě `juggluco` a použije Libre."""
    db.add(UserProfile(
        user_id=test_user.id,
        data_source_preferences={"cgm": {"mode": "prefer", "preferred": "juggluco"}},
    ))
    now = datetime.now(timezone.utc)
    for i in range(6):
        db.add(GlucoseReading(
            user_id=test_user.id, value=5.0 - i * 0.1, timestamp=now - timedelta(minutes=5 * i + 1),
            source="libre_api", idempotency_key=str(uuid.uuid4()),
        ))
        db.add(GlucoseReading(
            user_id=test_user.id, value=9.0, timestamp=now - timedelta(minutes=5 * i),
            source="juggluco_bridge", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()
    resp = await client.get("/api/v1/statistics/hypo-risk", headers=auth_headers)
    assert resp.status_code == 200, resp.text
