"""V2a-A1 — oprava dávky z trvalé fronty mobilu (M05/M19) + párování dávka↔návrh (C19).

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **Q2a (M05 + M19):** opravy dávek (množství, čas, typ, prostřik) jdou do
  trvalé fronty; server je **opravdu přepíše**; server se nasazuje dřív než appka.
* **Q9 (M18 + C19):** přijatý návrh beze změny se musí spárovat — cílové
  množství pro párování = přijaté množství (``actual_dose``), jinak
  ``suggested_dose`` (+ ``override_amount`` jako ROZDÍL), nikdy
  ``override_amount`` jako absolutní množství.

KONTRAKT PRO MOBIL (V2a-M2)
---------------------------
``POST /api/v1/insulin/doses/`` se stejným ``idempotency_key`` a
``update_existing: true`` ⇒ server přepíše amount / insulin_type / timestamp /
is_prime existujícího řádku. Odpověď nese ``mutation_ack_version == 1``; bez
něj (starý server) mobil opravu NEpotvrdí. Podrobně: záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V2a-A1.md``.

⭐ Každý ⭐ test na kódu před opravou SPADL (viz záznam V2a-A1).
Modelová čísla jsou testovací, ne doporučení dávky.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

import services.insulin_service as insulin_service_mod
from models.bolus_suggestion import BolusSuggestion
from models.insulin_dose import InsulinDose
from services import bolus_calculator_service as bcs
from services.dose_enrichment import _suggestion_target_amount
from services.iob_service import calculate_iob_at_time

URL = "/api/v1/insulin/doses/"


# ── pomůcky ────────────────────────────────────────────────────────────────

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _polozka(amount: float, ts: datetime, key: str, **kw) -> dict:
    return {
        "amount": amount,
        "insulin_type": kw.pop("insulin_type", "rapid"),
        "insulin_name": kw.pop("insulin_name", "NovoRapid"),
        "timestamp": ts.isoformat(),
        "source": kw.pop("source", "manual"),
        "idempotency_key": key,
        **kw,
    }


@pytest.fixture
def invalidace(monkeypatch):
    """Zachytí post-commit invalidaci (jinak by šla na ostrý engine na pozadí)."""
    volani: list[tuple] = []

    async def _fake(user_id, old_ts, new_ts=None, recompute_iob=True):
        volani.append((user_id, old_ts, new_ts, recompute_iob))

    monkeypatch.setattr(
        insulin_service_mod, "invalidate_after_dose_mutation", _fake, raising=False
    )
    return volani


async def _davka(db, uid, key) -> InsulinDose:
    return (await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == uid, InsulinDose.idempotency_key == key
        ).execution_options(populate_existing=True)
    )).scalar_one()


# ═══════════════════════════════════════════════════════════════════════════
# M05 / M19 — oprava z fronty server opravdu přepíše
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_m05_oprava_8_na_3_u_server_prepise_a_opakovani_je_idempotentni(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Dávka 8 U, oprava na 3 U (update_existing) ⇒ server 3 U.

    Dnes: server na existujícím klíči mění jen is_prime/odkaz na návrh,
    ``amount`` zůstane 8 U a odpověď (duplicate_count=1) mobil vezme jako
    potvrzení ⇒ oprava se tiše ztratí.
    """
    key = str(uuid.uuid4())
    ts = _now() - timedelta(minutes=70)
    r = await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    assert r.json()["accepted_count"] == 1

    oprava = _polozka(3.0, ts, key, update_existing=True)
    r = await client.post(URL, json={"doses": [oprava]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mutation_ack_version"] == 1, "bez verze mobil opravu nepotvrdí"
    assert body["accepted_count"] == 0
    assert body["duplicate_count"] == 1
    assert body["rejected_items"] == []
    assert (await _davka(db, test_user.id, key)).amount == 3.0
    assert len(invalidace) == 1, "změna množství ⇒ přepočet IOB/jídel/ISF"
    assert invalidace[0][3] is True

    # Opakované doručení téže opravy z fronty (timeout, restart) ⇒ beze změny.
    r = await client.post(URL, json={"doses": [oprava]}, headers=auth_headers)
    assert r.status_code == 201
    # PA-P1 (O48): aditivní počítadlo `rejected_invalid_count` — tvar
    # odpovědi se dál hlídá CELÝ (vědomě doplněn nový klíč).
    assert r.json() == {
        "accepted_count": 0, "duplicate_count": 1,
        "rejected_items": [], "rejected_invalid_count": 0,
        "mutation_ack_version": 1,
    }
    assert (await _davka(db, test_user.id, key)).amount == 3.0
    assert len(invalidace) == 1, "no-op opakování nic nepřepočítává"


@pytest.mark.asyncio
async def test_m05_oprava_casu_a_typu_se_propise(client, auth_headers, db, test_user, invalidace):
    """⭐ Oprava času i typu se na serveru opravdu projeví."""
    key = str(uuid.uuid4())
    ts = _now() - timedelta(hours=3)
    novy_ts = ts - timedelta(minutes=40)
    await client.post(URL, json={"doses": [_polozka(4.0, ts, key)]}, headers=auth_headers)

    r = await client.post(URL, json={"doses": [_polozka(
        4.0, novy_ts, key, insulin_type="long", update_existing=True,
    )]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    d = await _davka(db, test_user.id, key)
    assert d.insulin_type == "long"
    assert d.timestamp == novy_ts
    # IOB se přepočítá od DŘÍVĚJŠÍHO z obou časů.
    assert invalidace and invalidace[0][1] == novy_ts


@pytest.mark.asyncio
async def test_m05_obed_60_g_icr_10_po_oprave_je_navrh_3_9_u(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Modelová situace z otázek: dávka 8 U před 70 min, opravená na 3 U,
    oběd 60 g, ICR 10 ⇒ ICR část 6 U − IOB.

    Dnes server počítá IOB z 8 U (≈ 5,6 U) a rekonciliace IOB bere
    ``max(server, klient)`` ⇒ návrh ≈ 0,4 U. Po opravě ≈ 3,9 U.
    (Test prochází stejnými funkcemi jako ``suggest_dose``: serverový IOB
    ``_compute_server_iob`` + ``_reconcile_iob_authority``.)
    """
    key = str(uuid.uuid4())
    ts = _now() - timedelta(minutes=70)
    await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)
    await client.post(URL, json={"doses": [_polozka(3.0, ts, key, update_existing=True)]},
                      headers=auth_headers)

    server_iob = await bcs._compute_server_iob(db, test_user.id)
    klient = SimpleNamespace(amount=3.0, insulin_type="rapid", insulin_name="NovoRapid",
                             insulin_subtype=None, timestamp=ts, is_prime=False,
                             is_deleted=False)
    client_iob, _ = calculate_iob_at_time([klient], _now())
    iob, _ok, _reason = bcs._reconcile_iob_authority(
        client_iob=client_iob, server_iob=server_iob,
        client_unsynced_iob=0.0, client_dose_count_5h=1, client_max_dose_ts=ts,
    )
    navrh = round(60.0 / 10.0 - iob, 1)
    assert navrh == pytest.approx(3.9, abs=0.15), (server_iob, client_iob, navrh)


@pytest.mark.asyncio
async def test_m05_obycejny_replay_bez_update_existing_nemeni_mnozstvi(
    client, auth_headers, db, test_user, invalidace
):
    """Opakovaný NFC sken / starý klient (bez update_existing) NESMÍ vrátit
    opravené množství na hodnotu z pera. (Ochrana, projde i dnes.)"""
    key = str(uuid.uuid4())
    ts = _now() - timedelta(hours=2)
    await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)
    await client.post(URL, json={"doses": [_polozka(3.0, ts, key, update_existing=True)]},
                      headers=auth_headers)
    r = await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)
    assert r.json()["duplicate_count"] == 1
    assert (await _davka(db, test_user.id, key)).amount == 3.0


@pytest.mark.asyncio
async def test_m05_oprava_pred_prvnim_zalozenim_rovnou_zalozi(
    client, auth_headers, db, test_user, invalidace
):
    """Oprava offline dřív, než dávka vůbec došla na server ⇒ založí se rovnou
    opravený obsah (accepted_count=1)."""
    key = str(uuid.uuid4())
    r = await client.post(URL, json={"doses": [_polozka(
        3.0, _now() - timedelta(hours=1), key, update_existing=True)]}, headers=auth_headers)
    assert r.json()["accepted_count"] == 1
    assert r.json()["mutation_ack_version"] == 1
    assert (await _davka(db, test_user.id, key)).amount == 3.0


@pytest.mark.asyncio
async def test_m05_oprava_smazane_davky_se_odmitne(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Oprava nesmí vzkřísit smazanou dávku ⇒ rejected ``dose_deleted``."""
    key = str(uuid.uuid4())
    ts = _now() - timedelta(hours=2)
    await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)
    d = await _davka(db, test_user.id, key)
    d.is_deleted = True
    await db.flush()

    r = await client.post(URL, json={"doses": [_polozka(3.0, ts, key, update_existing=True)]},
                          headers=auth_headers)
    assert r.json()["rejected_items"] == [{"index": 0, "reason": "dose_deleted"}]
    d = await _davka(db, test_user.id, key)
    assert d.amount == 8.0 and d.is_deleted is True


@pytest.mark.asyncio
async def test_m05_zmena_mnozstvi_nad_100_u_se_odmitne_cela(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Zachovaná mez editace z PATCH (≤ 100 U) — nad ní se odmítne celá
    oprava (ani čas se nezmění). 100 U projde."""
    key = str(uuid.uuid4())
    ts = _now() - timedelta(hours=2)
    await client.post(URL, json={"doses": [_polozka(8.0, ts, key)]}, headers=auth_headers)

    r = await client.post(URL, json={"doses": [_polozka(
        100.1, ts - timedelta(minutes=5), key, update_existing=True)]}, headers=auth_headers)
    assert r.json()["rejected_items"] == [
        {"index": 0, "reason": "edited_amount_exceeds_100_units"}
    ]
    d = await _davka(db, test_user.id, key)
    assert d.amount == 8.0 and d.timestamp == ts

    r = await client.post(URL, json={"doses": [_polozka(100.0, ts, key, update_existing=True)]},
                          headers=auth_headers)
    assert r.json()["rejected_items"] == []
    assert (await _davka(db, test_user.id, key)).amount == 100.0


@pytest.mark.asyncio
async def test_m05_patch_umi_i_prostrik(client, auth_headers, db, test_user, monkeypatch):
    """⭐ PATCH /insulin/doses/{id} přijme i ``is_prime`` (Q2a: oprava prostřiku)."""
    import routers.insulin as ri

    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(ri, "invalidate_after_dose_mutation", _nic)
    key = str(uuid.uuid4())
    await client.post(URL, json={"doses": [_polozka(2.0, _now() - timedelta(hours=1), key)]},
                      headers=auth_headers)
    d = await _davka(db, test_user.id, key)
    r = await client.patch(f"{URL}{d.id}", json={"is_prime": True}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["is_prime"] is True
    assert (await _davka(db, test_user.id, key)).is_prime is True


# ═══════════════════════════════════════════════════════════════════════════
# C19 — párování dávka↔návrh podle PŘIJATÉHO množství
# ═══════════════════════════════════════════════════════════════════════════

def test_c19_cil_parovani_je_prijate_mnozstvi():
    """⭐ override_amount je ROZDÍL (confirm: actual − suggested), ne množství."""
    prijat_beze_zmeny = SimpleNamespace(suggested_dose=6.0, actual_dose=6.0, override_amount=0.0)
    prijat_8_z_6 = SimpleNamespace(suggested_dose=6.0, actual_dose=8.0, override_amount=2.0)
    jen_navrh = SimpleNamespace(suggested_dose=6.0, actual_dose=None, override_amount=None)
    rozdil_bez_actual = SimpleNamespace(suggested_dose=6.0, actual_dose=None, override_amount=-1.0)
    assert _suggestion_target_amount(prijat_beze_zmeny) == 6.0
    assert _suggestion_target_amount(prijat_8_z_6) == 8.0
    assert _suggestion_target_amount(jen_navrh) == 6.0
    assert _suggestion_target_amount(rozdil_bez_actual) == 5.0


async def _navrh(db, uid, suggested, actual, override) -> BolusSuggestion:
    s = BolusSuggestion(user_id=uid, suggested_dose=suggested, actual_dose=actual,
                        override_amount=override, current_cgm=7.0)
    db.add(s)
    await db.flush()
    return s


@pytest.mark.asyncio
async def test_c19_navrh_6_u_prijaty_beze_zmeny_se_s_davkou_6_u_sparuje(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Návrh 6 U přijatý beze změny (override_amount = 0,0), dávka 6 U ⇒
    spárováno. Dnes cíl = 0,0 ⇒ „nepřijato" ⇒ nespárováno."""
    s = await _navrh(db, test_user.id, 6.0, 6.0, 0.0)
    key = str(uuid.uuid4())
    await client.post(URL, json={"doses": [_polozka(6.0, _now() - timedelta(minutes=2), key)]},
                      headers=auth_headers)
    assert (await _davka(db, test_user.id, key)).bolus_suggestion_id == s.id


@pytest.mark.asyncio
async def test_c19_potvrzenych_8_z_6_se_s_davkou_8_u_sparuje(
    client, auth_headers, db, test_user, invalidace
):
    """⭐ Potvrzeno 8 U z návrhu 6 U (override_amount = +2,0), dávka 8 U ⇒
    spárováno. Dnes cíl = 2,0 ⇒ |8 − 2| > tolerance ⇒ nespárováno."""
    s = await _navrh(db, test_user.id, 6.0, 8.0, 2.0)
    key = str(uuid.uuid4())
    await client.post(URL, json={"doses": [_polozka(8.0, _now() - timedelta(minutes=2), key)]},
                      headers=auth_headers)
    assert (await _davka(db, test_user.id, key)).bolus_suggestion_id == s.id
