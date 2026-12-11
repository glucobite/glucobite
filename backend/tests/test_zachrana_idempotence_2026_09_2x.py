"""V4-F1 (audit 2026-09-23) — záchrana idempotentně (M20) + jídlo s 0 g (FOOD02).

M20 — ZTRACENÁ ODPOVĚĎ NESMÍ ZDVOJIT LÉČBU HYPOGLYKÉMIE
--------------------------------------------------------
Modelová situace: hypo 3,2 mmol/l, zapíšeš 15 g hroznového cukru, síť vypadne
těsně po odeslání. Server záznam uloží, telefon odpověď nedostane ⇒ příští sync
pošle totéž znovu. Dnes: server má 2× 15 g ⇒ deník ukazuje 30 g a report
léčby hypoglykémie je nadhodnocený.

Oprava: mobil posílá ``idempotency_key`` (stabilní klíč řádku). Server při
existujícím klíči (u TÉHOŽ uživatele) ⛔ nic nového nezakládá a vrátí
PŮVODNÍ záznam (``idempotent_replay: true``). Bez klíče (stará APK 1.15.0)
beze změny — každý POST = nový záznam.

FOOD02 — ZNÁMÁ NULA SACHARIDŮ NENÍ CHYBA
----------------------------------------
Káva bez cukru / voda = 0 g. Dnes ``gt=0`` ⇒ HTTP 422 ⇒ položka katalogu se
na server nikdy nedostane a mobil ji posílá pořád dokola. Oprava ``ge=0``;
NaN/Inf dál odmítá ``FiniteFloatModel``, záporné číslo ``ge=0``.
⭐ Na výpočet dávky to nemá vliv: katalogových 0 g bere návrh dávky stejně
jako „nevíme" (``_is_finite_positive`` — jen informativní kontrola).

Spuštění (sandbox):
    GB_PGDATA=/tmp/pg_v4f1 bash scripts/dev-sandbox-postgres.sh \
        backend/tests/test_zachrana_idempotence_2026_09_2x.py
"""
import importlib.util
import math
import pathlib

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import func, select

from models.meal import Meal
from models.rescue_event import RescueEvent
from models.user import User
from schemas.meal import MealCreate, MealUpdate
from utils.security import hash_password

_PW = "TestPassword123!"
KLIC = "rescue:1:17:1790000000"


async def _pocet(db, user_id: int) -> int:
    return (await db.execute(
        select(func.count()).select_from(RescueEvent)
        .where(RescueEvent.user_id == user_id)
    )).scalar()


def _telo(**navic) -> dict:
    telo = {
        "timestamp": "2026-09-26T03:10:00+00:00",
        "item_key": None,
        "unit_type": "tableta",
        "amount": 3,
        "carbs_grams": 15,
        "carb_type": "glucose",
        "note": "noc",
    }
    telo.update(navic)
    return {k: v for k, v in telo.items() if v is not None}


# ─── M20: idempotence POST /rescue/log ───────────────────────────────────────

async def test_m20_stejny_klic_dvakrat_jeden_zaznam(client, auth_headers, db, test_user):
    """⭐ Dnes spadne: dva POSTy se stejným klíčem ⇒ dnes 2 řádky (30 g)."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    assert r1.json()["id"] == r2.json()["id"], "opakování musí vrátit PŮVODNÍ záznam"
    assert await _pocet(db, test_user.id) == 1, "ztracená odpověď nesmí zdvojit léčbu"
    assert r1.json().get("idempotent_replay") is False
    assert r2.json().get("idempotent_replay") is True
    assert r2.json().get("idempotency_key") == KLIC


async def test_m20_bez_klice_jako_dnes_dva_zaznamy(client, auth_headers, db, test_user):
    """Kompatibilita se starou APK (1.15.0 klíč neposílá): 2 POSTy = 2 záznamy."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers, json=_telo())
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers, json=_telo())
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["id"] != r2.json()["id"]
    assert await _pocet(db, test_user.id) == 2


async def test_m20_prazdne_tele_se_ulozi_i_s_klicem(client, auth_headers, db, test_user):
    """„Záznam musí jít uložit i jen tak" platí dál i s klíčem."""
    r = await client.post("/api/v1/rescue/log", headers=auth_headers,
                          json={"idempotency_key": KLIC})
    assert r.status_code == 200, r.text
    assert await _pocet(db, test_user.id) == 1


async def test_m20_prazdny_nebo_prilis_dlouhy_klic_se_ignoruje(
        client, auth_headers, db, test_user):
    """Fail-open (docstring routeru): vadný klíč ⛔ neodmítne záznam léčby hypa,
    jen se nepoužije ⇒ chová se jako bez klíče."""
    for spatny in ("", "   ", "x" * 101):
        r = await client.post("/api/v1/rescue/log", headers=auth_headers,
                              json=_telo(idempotency_key=spatny))
        assert r.status_code == 200, r.text
        assert r.json().get("idempotency_key") is None
    assert await _pocet(db, test_user.id) == 3


async def test_m20_opakovani_s_jinym_telem_vrati_puvodni(client, auth_headers, db, test_user):
    """Klíč = identita události. Druhý POST (mezitím doplněná poznámka v
    telefonu) ⛔ nepřepíše ani nezaloží nic — vrátí PŮVODNÍ stav a mobil pak
    rozdíl dorovná PATCHem (``idempotent_replay`` ⇒ porovnat)."""
    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC, note="noc"))
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC, note="noc, pak ještě džus"))
    assert r2.json()["id"] == r1.json()["id"]
    assert r2.json()["note"] == "noc"
    assert r2.json()["idempotent_replay"] is True
    assert await _pocet(db, test_user.id) == 1


@pytest_asyncio.fixture
async def druhy_uzivatel(db) -> User:
    u = User(email="zachrana_b@glucobite.local", username="zachrana_b",
             hashed_password=hash_password(_PW), is_active=True, is_admin=False)
    db.add(u)
    await db.flush()
    return u


async def test_m20_klic_plati_jen_v_ramci_uzivatele(
        client, auth_headers, db, test_user, druhy_uzivatel):
    """Stejný klíč u jiného účtu ⛔ nesmí vrátit cizí záznam (únik dat)."""
    r_a = await client.post("/api/v1/rescue/log", headers=auth_headers,
                            json=_telo(idempotency_key=KLIC))
    login = await client.post("/api/v1/auth/login",
                              json={"email": "zachrana_b@glucobite.local", "password": _PW})
    assert login.status_code == 200, login.text
    hb = {"Authorization": f"Bearer {login.json()['access_token']}"}
    r_b = await client.post("/api/v1/rescue/log", headers=hb,
                            json=_telo(idempotency_key=KLIC, note="b"))
    assert r_b.status_code == 200, r_b.text
    assert r_b.json()["id"] != r_a.json()["id"]
    assert r_b.json()["idempotent_replay"] is False
    assert await _pocet(db, test_user.id) == 1
    assert await _pocet(db, druhy_uzivatel.id) == 1


async def test_m20_soubeh_unikatni_index_vrati_puvodni(
        client, auth_headers, db, test_user, monkeypatch):
    """Dva souběžné POSTy: oba nenajdou klíč, druhý narazí na unikátní index ⇒
    ⛔ ne 500, ale PŮVODNÍ záznam. Souběh simulujeme tím, že první vyhledání
    klíče „nic nenajde"."""
    from routers import rescue as rescue_router

    r1 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    puvodni = rescue_router._najit_podle_klice
    volani = {"n": 0}

    async def _nejdriv_nic(db_, user_id, klic):
        volani["n"] += 1
        if volani["n"] == 1:
            return None
        return await puvodni(db_, user_id, klic)

    monkeypatch.setattr(rescue_router, "_najit_podle_klice", _nejdriv_nic)
    r2 = await client.post("/api/v1/rescue/log", headers=auth_headers,
                           json=_telo(idempotency_key=KLIC))
    assert r2.status_code == 200, r2.text
    assert r2.json()["id"] == r1.json()["id"]
    assert r2.json()["idempotent_replay"] is True
    assert await _pocet(db, test_user.id) == 1


async def test_m20_list_vraci_klic_pro_parovani_v_mobilu(client, auth_headers):
    """Pull (``/rescue/list``) nese klíč ⇒ mobil spáruje serverový řádek se
    svým lokálním, i když odpověď na POST nedostal."""
    await client.post("/api/v1/rescue/log", headers=auth_headers,
                      json=_telo(idempotency_key=KLIC))
    lst = await client.get("/api/v1/rescue/list", headers=auth_headers, params={
        "start_date": "2026-09-25T00:00:00+00:00",
        "end_date": "2026-09-27T00:00:00+00:00",
    })
    assert lst.status_code == 200, lst.text
    assert [r.get("idempotency_key") for r in lst.json()] == [KLIC]


# ─── migrace 0091: navazuje na 0090, jen přidává, idempotentní oběma směry ──

def _migrace_0091():
    p = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0091_rescue_idempotency_key.py")
    spec = importlib.util.spec_from_file_location("mig0091", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_0091_navazuje_na_0090():
    m = _migrace_0091()
    assert (m.revision, m.down_revision) == ("0091", "0090")


async def test_migrace_0091_upgrade_downgrade_idempotentni(db, test_user):
    """Skutečná PostgreSQL uvnitř transakce testu (DDL se na konci vrátí).
    Schéma testu vzniká z modelu (sloupec už je) ⇒ downgrade ×2 → upgrade ×2;
    stávající řádek léčby přežije beze změny (DK9: jen přidávající)."""
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    m = _migrace_0091()
    ev = RescueEvent(user_id=test_user.id, timestamp=sa.func.now(),
                     unit_type="kostky", amount=2)
    db.add(ev)
    await db.flush()
    conn = await db.connection()

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    def _stav(sync_conn):
        insp = sa.inspect(sync_conn)
        sloupce = {c["name"] for c in insp.get_columns("rescue_events")}
        indexy = {i["name"]: i for i in insp.get_indexes("rescue_events")}
        return sloupce, indexy

    await conn.run_sync(_beh, ["downgrade", "downgrade"])
    sloupce, indexy = await conn.run_sync(_stav)
    assert "idempotency_key" not in sloupce
    assert m.INDEX not in indexy
    await conn.run_sync(_beh, ["upgrade", "upgrade"])
    sloupce, indexy = await conn.run_sync(_stav)
    assert "idempotency_key" in sloupce
    assert indexy[m.INDEX]["unique"], "klíč musí být unikátní v rámci uživatele"
    assert indexy[m.INDEX]["column_names"] == ["user_id", "idempotency_key"]
    zbylo = (await db.execute(sa.text(
        "SELECT unit_type, amount FROM rescue_events WHERE id = :i"), {"i": ev.id})).one()
    assert (zbylo[0], float(zbylo[1])) == ("kostky", 2.0)


# ─── FOOD02: 0 g sacharidů je platná známá hodnota ───────────────────────────

def test_food02_meal_create_nula_projde():
    """⭐ Dnes spadne: ``gt=0`` ⇒ ValidationError pro kávu bez cukru."""
    m = MealCreate(name="Káva bez cukru", key="kava_bez_cukru", carbs_grams=0)
    assert m.carbs_grams == 0


def test_food02_meal_update_nula_projde():
    """⭐ Dnes spadne: oprava sacharidů na 0 g v katalogu ⇒ 422."""
    assert MealUpdate(carbs_grams=0).carbs_grams == 0


@pytest.mark.parametrize("spatne", [-0.5, -1, math.nan, math.inf, 2000.5])
def test_food02_zaporne_a_nekonecne_dal_neprojde(spatne):
    with pytest.raises(ValidationError):
        MealCreate(name="Chyba", key="chyba", carbs_grams=spatne)
    with pytest.raises(ValidationError):
        MealUpdate(carbs_grams=spatne)


def test_food02_neznama_hodnota_zustava_none():
    """„Nevím" (None) ≠ 0 g — DK11: chybějící údaj je neznalost."""
    assert MealCreate(name="Guláš", key="gulas").carbs_grams is None


async def test_food02_api_ulozi_jidlo_s_nulou(client, auth_headers, db):
    """⭐ Dnes spadne (422): celý řetěz router → service → DB uloží 0,0 g
    (ne NULL — nula je ZNÁMÁ hodnota)."""
    r = await client.post("/api/v1/meals/", headers=auth_headers, json={
        "name": "Káva bez cukru", "key": "kava_nula_food02", "carbs_grams": 0,
    })
    assert r.status_code == 201, r.text
    assert r.json()["carbs_grams"] == 0
    row = (await db.execute(select(Meal).where(Meal.key == "kava_nula_food02"))).scalar_one()
    assert row.carbs_grams == 0 and row.carbs_grams is not None
