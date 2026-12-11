"""V4-OPRAVY (revize V4, nález 3) — replay SMAZANÉHO záznamu léčby hypa.

Modelová situace
----------------
Hypo 3,2 mmol/l, v telefonu zapíšeš 15 g hroznového cukru. POST na server
projde, ale odpověď se ztratí (výpadek sítě). Mezitím záznam smažeš na webu
(server ho soft-smaže). Telefon pošle POST znovu se stejným
``idempotency_key``.

Dnes: server vrátí PŮVODNÍ (smazaný) záznam jako běžný replay, mobil ho
přepne na ``pending_update`` a PATCH na smazaný záznam dostane 404 — navždy.
Řádek visí v telefonu jako „neodeslaný", sync léčby je trvale „částečný"
a na serveru smazaný záznam je v telefonu dál vidět.

Oprava: odpověď nese ``is_deleted`` (aditivní pole). Replay smazaného
záznamu ⇒ ``is_deleted: true`` ⇒ mobil lokální řádek ukončí jako „smazaný
na serveru" (stejně jako tombstone z feedu) a zapíše o tom informaci.
⛔ Server smazaný záznam NEVZKŘÍSÍ (žádný nový řádek).

Spuštění (sandbox):
    GB_PGDATA=/tmp/pg_v4o bash scripts/dev-sandbox-postgres.sh \
        backend/tests/test_v4_opravy_zachrana_smazana_2026_09_26.py
"""
from sqlalchemy import func, select

from models.rescue_event import RescueEvent

KLIC = "rescue:1:42:1790000100"


def _telo(**navic) -> dict:
    telo = {
        "timestamp": "2026-09-26T03:10:00+00:00",
        "unit_type": "tableta",
        "amount": 3,
        "carbs_grams": 15,
        "carb_type": "glucose",
    }
    telo.update(navic)
    return telo


async def _radky(db, user_id: int) -> int:
    return (await db.execute(
        select(func.count()).select_from(RescueEvent)
        .where(RescueEvent.user_id == user_id)
    )).scalar()


async def test_replay_smazaneho_zaznamu_nese_is_deleted(
        client, auth_headers, db, test_user):
    """⭐ Dnes spadne: odpověď pole ``is_deleted`` vůbec nemá ⇒ mobil nepozná,
    že záznam na serveru už není, a PATCHuje ho do nekonečna (404)."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    assert r1.status_code == 200, r1.text
    rid = r1.json()["id"]

    d = await client.delete(f"/api/v1/rescue/{rid}", headers=auth_headers)
    assert d.status_code == 204, d.text

    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    assert r2.status_code == 200, r2.text
    telo = r2.json()
    assert telo["id"] == rid
    assert telo["idempotent_replay"] is True
    assert telo.get("is_deleted") is True, (
        "replay smazaného záznamu musí říct, že je smazaný"
    )
    # ⛔ Nevzkříšen: pořád jediný řádek a pořád smazaný.
    assert await _radky(db, test_user.id) == 1
    ev = (await db.execute(
        select(RescueEvent).where(RescueEvent.id == rid)
    )).scalar_one()
    await db.refresh(ev)
    assert ev.is_deleted is True


async def test_bezny_zapis_i_replay_nesmazaneho_is_deleted_false(
        client, auth_headers):
    """Regrese: živý záznam (nový i replay) má ``is_deleted: false``."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    assert r1.json().get("is_deleted") is False
    assert r2.json().get("is_deleted") is False
    assert r2.json()["idempotent_replay"] is True


async def test_patch_smazaneho_vraci_404_s_textem(client, auth_headers):
    """Kontrakt pro mobil: PATCH smazaného záznamu = 404 s textem
    ``Rescue event not found`` (pole ``error``). Mobil podle PŘESNĚ tohoto
    textu pozná „na serveru už není" (⛔ ne 404 z proxy / špatné cesty) a řádek
    ukončí jako smazaný na serveru. Stráž, aby se text nezměnil potichu."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    rid = r1.json()["id"]
    await client.delete(f"/api/v1/rescue/{rid}", headers=auth_headers)

    p = await client.patch(f"/api/v1/rescue/{rid}", headers=auth_headers,
                           json={"note": "doplněno v telefonu"})
    assert p.status_code == 404
    # Globální handler chyb vrací `{"error": …, "status_code": 404}`.
    assert p.json().get("error") == "Rescue event not found"


async def test_list_nevraci_smazane_a_nese_is_deleted_false(
        client, auth_headers):
    """Regrese: ``/rescue/list`` smazané nevrací; živé mají ``is_deleted``
    False (tvar odpovědi je sdílený)."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC + "x"))
    await client.delete(f"/api/v1/rescue/{r1.json()['id']}",
                        headers=auth_headers)
    lst = await client.get(
        "/api/v1/rescue/list", headers=auth_headers,
        params={"start_date": "2026-09-25T00:00:00+00:00",
                "end_date": "2026-09-27T00:00:00+00:00"},
    )
    assert lst.status_code == 200, lst.text
    ids = [x["id"] for x in lst.json()]
    assert ids == [r2.json()["id"]]
    assert lst.json()[0].get("is_deleted") is False
