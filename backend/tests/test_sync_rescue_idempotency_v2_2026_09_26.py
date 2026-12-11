"""V4-Z (PŘEDAT V4-F1) — v2 change-feed nese ``idempotency_key`` léčby hypa.

Proč: V4-F1 (M20) zavedl ``rescue_events.idempotency_key`` (migrace 0091)
a mobil podle něj páruje serverový řádek se svým lokálním
(``sync_service.dart`` → ``_upsertRescueFromServer`` /
``_sparovatZachranuPodleKlice``). Klíč ale nesl jen ``/rescue/list``;
v2 feed (``GET /api/v1/sync/pull/v2``) ho zahazoval, protože
``SyncRescueEventChange`` pole neměl.

Modelová situace: hypo 3,2 mmol/l, zapíšeš 15 g hroznového cukru, síť
vypadne těsně po odeslání. Server záznam uloží, telefon odpověď nedostane.
Příští pull v2 přinese serverový řádek — bez klíče ho mobil nespáruje se
svým lokálním (spoléhá jen na úklid dvojníka při pushi). S klíčem ho
spáruje hned.

Zpětná kompatibilita: pole je ADITIVNÍ a nullable ⇒ stará APK (1.15.0)
ho ignoruje jako JSON navíc; záznam bez klíče má ``null``.

Spuštění (sandbox):
    GB_PGDATA=/tmp/pg_v4z bash scripts/dev-sandbox-postgres.sh \
        backend/tests/test_sync_rescue_idempotency_v2_2026_09_26.py
"""
from schemas.sync import SyncRescueEventChange

V2 = "/api/v1/sync/pull/v2"
KLIC = "rescue:1:17:1790000000"


def _telo(**navic) -> dict:
    telo = {
        "timestamp": "2026-09-26T03:10:00+00:00",
        "unit_type": "tableta",
        "amount": 3,
        "carbs_grams": 15,
        "carb_type": "glucose",
        "note": "noc",
    }
    telo.update(navic)
    return telo


async def _feed_rescue(client, headers) -> list:
    r = await client.get(V2, params={"streams": "rescue_events"}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["rescue_events"]


def test_schema_klic_je_volitelny_a_aditivni():
    """Nepovinné pole ⇒ validace ORM řádku bez klíče neselže a starý
    klient dostane jen JSON navíc."""
    pole = SyncRescueEventChange.model_fields
    assert "idempotency_key" in pole
    assert not pole["idempotency_key"].is_required()
    assert pole["idempotency_key"].default is None


async def test_v2_feed_nese_klic_pro_parovani_v_mobilu(client, auth_headers):
    """⭐ Dnes by spadl: ``idempotency_key`` ve feedu vůbec není (KeyError /
    None) ⇒ mobil nemá podle čeho spárovat."""
    r = await client.post("/api/v1/rescue/log", headers=auth_headers,
                          json=_telo(idempotency_key=KLIC))
    assert r.status_code in (200, 201), r.text

    polozky = await _feed_rescue(client, auth_headers)
    assert [p.get("idempotency_key") for p in polozky] == [KLIC]


async def test_v2_feed_bez_klice_je_null_jako_stara_apk(client, auth_headers):
    """Zápis ze staré APK (bez klíče) ⇒ ve feedu ``null``, nic jiného se
    nemění (gramy, id, smazání)."""
    r = await client.post("/api/v1/rescue/log", headers=auth_headers,
                          json=_telo())
    assert r.status_code in (200, 201), r.text

    polozky = await _feed_rescue(client, auth_headers)
    assert len(polozky) == 1
    p = polozky[0]
    assert "idempotency_key" in p
    assert p["idempotency_key"] is None
    assert p["carbs_grams"] == 15
    assert p["is_deleted"] is False


async def test_v2_feed_opakovany_post_je_jeden_radek_s_klicem(client, auth_headers):
    """Ztracená odpověď ⇒ druhý POST se stejným klíčem ⇒ ve feedu pořád
    JEDEN řádek (idempotence V4-F1) a nese klíč."""
    for _ in range(2):
        r = await client.post("/api/v1/rescue/log", headers=auth_headers,
                              json=_telo(idempotency_key=KLIC))
        assert r.status_code in (200, 201), r.text

    polozky = await _feed_rescue(client, auth_headers)
    assert [p.get("idempotency_key") for p in polozky] == [KLIC]
