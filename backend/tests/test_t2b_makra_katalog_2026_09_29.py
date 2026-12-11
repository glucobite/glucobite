"""T2-B (2026-09-29): makroživiny u jídel, snímek výživy, denní souhrn, import/export katalogu.

Body plánu: T1-09, T1-10 (server), T1-34; rozhodnutí O4a A, O4b A, O5 A.
Formát: docs/tester1/FORMAT-KATALOG-JSON.md.

⭐ Každý test tu „dnes (před T2-B) spadne" — pole, endpointy ani migrace
neexistovaly. Hlídá se hlavně:
  * neznámé ≠ 0 (DK11) — chybějící hodnota je null, součet dne jen ze známých,
  * staré APK (bez nových polí) funguje beze změny,
  * ⛔ makra NEVSTUPUJÍ do návrhu dávky (E2E + statická pojistka),
  * import je přísný (zbraň proti appce) a nic nezmizí potichu.
"""
import importlib.util
import inspect
import json
import pathlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from models.meal import Meal
from models.meal_event import MealEvent
from models.user_profile import UserProfile
from schemas import meal_catalog as rules
from services import meal_nutrition

ROOT = pathlib.Path(__file__).resolve().parents[2]
# G-2 (19. 11. 2026): test_import_vzoroveho_souboru, test_export_round_trip, test_vzor_ma_5_polozek_* -> test_t2b_makra_katalog_soukrome_2026_11_19.py
# (čtou soukromý docs/tester1/katalog-vzor.json, veřejný export je nenese).
MEALS = "/api/v1/meals/"
IMPORT = "/api/v1/meals/import"
EXPORT = "/api/v1/meals/export"
DAY = "/api/v1/statistics/nutrition/day"


def _file(items, **extra):
    return {"format": rules.FORMAT_ID, "version": 1, "items": items, **extra}


def _item(name="Test jídlo", **kw):
    it = {"name": name, "portion": 100, "unit": "g"}
    it.update(kw)
    return it


async def _import(client, headers, doc, **params):
    body = doc if isinstance(doc, (bytes, str)) else json.dumps(doc)
    return await client.post(
        IMPORT, content=body, params=params,
        headers={**headers, "Content-Type": "application/json"},
    )


async def _create_meal(client, headers, **kw):
    payload = {
        "key": kw.pop("key", f"t2b_{uuid.uuid4().hex[:8]}"),
        "name": kw.pop("name", "Rýže"),
        "default_portion_unit": kw.pop("unit", "g"),
        "default_portion_value": kw.pop("value", 100.0),
    }
    payload.update(kw)
    r = await client.post(MEALS, headers=headers, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


# ═══════════════════════════════════════════════════════════════════════════
# A. Migrace 0095
# ═══════════════════════════════════════════════════════════════════════════

def _migrace_0095():
    p = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0095_makra_jidel_a_snimek.py")
    spec = importlib.util.spec_from_file_location("mig0095", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_0095_navazuje_na_0094():
    m = _migrace_0095()
    assert (m.revision, m.down_revision) == ("0095", "0094")


def test_migrace_0095_jen_nullable_bez_defaultu():
    m = _migrace_0095()
    assert len(m.COLUMNS) == 13
    # Model a migrace mají stejné sloupce (schéma testů vzniká z modelu).
    for table, column, _t, _c in m.COLUMNS:
        model = Meal if table == "meals" else MealEvent
        col = model.__table__.columns[column]
        assert col.nullable, f"{table}.{column} musí být nullable (NULL = nevím)"
        assert col.server_default is None and col.default is None, column


async def test_migrace_0095_upgrade_downgrade_idempotentni(db, test_user, test_meal):
    """Downgrade ×2 → upgrade ×2 na skutečné PostgreSQL (DDL v transakci testu).
    Existující jídlo i záznam jídla přežijí beze změny (DK9 — jen přidává)."""
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    m = _migrace_0095()
    ev = MealEvent(
        user_id=test_user.id, meal_id=test_meal.id, meal_name_snapshot="Pizza",
        idempotency_key=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc),
        portion_value=2.0, portion_unit="porce", source="test",
    )
    db.add(ev)
    await db.flush()
    conn = await db.connection()
    # Revize 30. 9. 2026 (poučení B4-BRANA-VISENI): DDL na meals/meal_events
    # v bráně G5 (jeden proces) ⛔ nesmí viset na cizím zámku ⇒ spadne za 5 s.
    await db.execute(sa.text("SET LOCAL lock_timeout = '5s'"))

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    def _stav(sync_conn):
        insp = sa.inspect(sync_conn)
        return (
            {c["name"] for c in insp.get_columns("meals")},
            {c["name"] for c in insp.get_columns("meal_events")},
            {c["name"] for c in insp.get_check_constraints("meals")},
        )

    await conn.run_sync(_beh, ["downgrade", "downgrade"])
    meals_cols, ev_cols, checks = await conn.run_sync(_stav)
    assert not {"kcal", "protein_g", "fat_g", "fiber_g", "portion_grams", "source"} & meals_cols
    assert not {c for c in ev_cols if c.startswith("nutrition_")}
    assert "ck_meals_kcal_nonneg" not in checks
    await conn.run_sync(_beh, ["upgrade", "upgrade"])
    meals_cols, ev_cols, checks = await conn.run_sync(_stav)
    assert {"kcal", "protein_g", "fat_g", "fiber_g", "portion_grams", "source"} <= meals_cols
    assert {"nutrition_kcal", "nutrition_source", "nutrition_snapshot_at"} <= ev_cols
    assert "ck_meals_kcal_nonneg" in checks
    row = (await db.execute(sa.text(
        "SELECT name, default_portion_value, kcal FROM meals WHERE id = :i"),
        {"i": test_meal.id})).one()
    assert (row[0], float(row[1]), row[2]) == ("Testovací Pizza", 1.0, None)
    row = (await db.execute(sa.text(
        "SELECT portion_value, nutrition_kcal FROM meal_events WHERE id = :i"),
        {"i": ev.id})).one()
    assert (float(row[0]), row[1]) == (2.0, None)


# ═══════════════════════════════════════════════════════════════════════════
# B. Katalog: makra v create / update / list, staré APK
# ═══════════════════════════════════════════════════════════════════════════

async def test_makra_post_get_vrati_totez_prazdne_null(client: AsyncClient, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=28, kcal=130,
                           protein_g=2.7, fat_g=0, portion_grams=None)
    r = await client.get(f"{MEALS}{m['id']}", headers=auth_headers)
    d = r.json()
    assert (d["carbs_grams"], d["kcal"], d["protein_g"], d["fat_g"]) == (28, 130, 2.7, 0)
    # ⭐ DK11: neposlané = null, ⛔ ne 0; 0 je známá hodnota.
    assert d["fiber_g"] is None and d["portion_grams"] is None and d["source"] is None
    lst = (await client.get(MEALS, headers=auth_headers, params={"page_size": 100})).json()
    item = next(i for i in lst["items"] if i["id"] == m["id"])
    assert item["kcal"] == 130 and item["fiber_g"] is None


async def test_stare_apk_create_bez_novych_poli(client: AsyncClient, auth_headers):
    """Přesně to, co dnes posílá mobil (`sync_service.dart::_pushLocalMeals`)."""
    r = await client.post(MEALS, headers=auth_headers, json={
        "name": "Chleba", "key": "chleba", "category_id": None,
        "default_portion_value": 1.0, "default_portion_unit": "ks", "carbs_grams": 15.0,
    })
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["carbs_grams"] == 15.0
    for k in ("kcal", "protein_g", "fat_g", "fiber_g", "portion_grams", "source"):
        assert d[k] is None


async def test_put_bez_maker_nic_nesmaze_vyslovne_null_ano(client: AsyncClient, auth_headers):
    m = await _create_meal(client, auth_headers, kcal=300, fat_g=10, fiber_g=2)
    # Staré APK: PUT bez nových polí ⇒ makra zůstanou.
    r = await client.put(f"{MEALS}{m['id']}", headers=auth_headers,
                         json={"name": "Rýže jasmínová", "carbs_grams": 30})
    assert r.status_code == 200, r.text
    assert (r.json()["kcal"], r.json()["fat_g"], r.json()["fiber_g"]) == (300, 10, 2)
    # Výslovné null = „nevím", číslo = nová hodnota.
    r = await client.put(f"{MEALS}{m['id']}", headers=auth_headers,
                         json={"kcal": None, "fat_g": 12})
    assert (r.json()["kcal"], r.json()["fat_g"], r.json()["fiber_g"]) == (None, 12, 2)


@pytest.mark.parametrize("pole,hodnota", [
    ("kcal", -1), ("kcal", 5001), ("protein_g", -0.1), ("fat_g", 2001),
    ("fiber_g", -5), ("portion_grams", 0), ("source", "hacker"),
])
async def test_makra_mimo_meze_422(client: AsyncClient, auth_headers, pole, hodnota):
    r = await client.post(MEALS, headers=auth_headers, json={
        "name": "Mimo meze", "key": f"mimo_{uuid.uuid4().hex[:6]}", pole: hodnota,
    })
    assert r.status_code == 422, r.text


async def test_makra_nan_422(client: AsyncClient, auth_headers):
    r = await client.post(
        MEALS, headers={**auth_headers, "Content-Type": "application/json"},
        content='{"name":"NaN jidlo","key":"nan_jidlo","kcal":NaN}',
    )
    assert r.status_code == 422


async def test_bezna_cesta_source_import_ma_prisna_pravidla(client: AsyncClient, auth_headers):
    """T1-34: validace i na běžné cestě zakládání (telefon může importovat lokálně)."""
    zle = [
        {"name": "<b>Pizza</b>", "default_portion_unit": "g", "default_portion_value": 100},
        {"name": "Pizza www.pizza.cz", "default_portion_unit": "g", "default_portion_value": 100},
        {"name": "Cukr", "default_portion_unit": "g", "default_portion_value": 100,
         "carbs_grams": 150},
        {"name": "Kilo", "default_portion_unit": "kg", "default_portion_value": 1},
    ]
    for i, z in enumerate(zle):
        r = await client.post(MEALS, headers=auth_headers,
                              json={**z, "key": f"zle_{i}", "source": "import"})
        assert r.status_code == 422, (z, r.text)
    # Tatáž „zlá" sacharidová hodnota BEZ source=import projde jako dřív
    # (⛔ nová pravidla nesmí rozbít frontu syncu starých APK).
    r = await client.post(MEALS, headers=auth_headers, json={
        "name": "Cukr", "key": "cukr_stary", "default_portion_unit": "g",
        "default_portion_value": 100, "carbs_grams": 150,
    })
    assert r.status_code == 201, r.text
    r = await client.post(MEALS, headers=auth_headers, json={
        "name": "Rohlík", "key": "rohlik_imp", "default_portion_unit": "ks",
        "default_portion_value": 1, "portion_grams": 43, "carbs_grams": 24.5,
        "kcal": 125, "source": "import",
    })
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "import"


# ═══════════════════════════════════════════════════════════════════════════
# C. ⛔ Makra nevstupují do výpočtu dávky
# ═══════════════════════════════════════════════════════════════════════════

_VOLATILE = {"suggestion_id", "generated_at", "expires_at", "id", "created_at"}


def _bez_volatilnich(x):
    if isinstance(x, dict):
        return {k: _bez_volatilnich(v) for k, v in x.items() if k not in _VOLATILE}
    if isinstance(x, list):
        return [_bez_volatilnich(v) for v in x]
    return x


async def test_navrh_davky_stejny_s_makry_i_bez(client: AsyncClient, auth_headers, db, test_user):
    """Regrese (plán T2-B bod 2): návrh dávky je stejný s makry i bez nich."""
    db.add(UserProfile(user_id=test_user.id, icr=10.0, isf_manual=2.0))
    await db.flush()
    m = await _create_meal(client, auth_headers, name="Těstoviny", unit="g",
                           value=100.0, carbs_grams=60.0)
    body = {
        "meal_id": m["id"], "portions": 150, "carbs_grams": 90.0,
        "current_cgm": 7.2, "current_iob": 0.0, "current_trend": "stable",
        "cgm_fresh": True,
        "current_cgm_timestamp": datetime.now(timezone.utc).isoformat(),
    }
    r1 = await client.post("/api/v1/bolus-calculator/suggest", headers=auth_headers, json=body)
    assert r1.status_code == 200, r1.text
    r = await client.put(f"{MEALS}{m['id']}", headers=auth_headers, json={
        "kcal": 4999, "protein_g": 90, "fat_g": 2000, "fiber_g": 2000, "portion_grams": 5000,
    })
    assert r.status_code == 200, r.text
    r2 = await client.post("/api/v1/bolus-calculator/suggest", headers=auth_headers, json=body)
    assert r2.status_code == 200, r2.text
    assert _bez_volatilnich(r1.json()) == _bez_volatilnich(r2.json())


def test_bolus_kod_makra_necte():
    """Statická pojistka: bolusová cesta nesmí číst nové sloupce (ani snímek)."""
    import routers.bolus_calculator as br
    import services.bolus_calculator_service as bs

    zakazane = ("kcal", "protein_g", "fat_g", "fiber_g", "portion_grams", "nutrition_")
    for mod in (br, bs):
        src = inspect.getsource(mod)
        for z in zakazane:
            assert z not in src, f"{mod.__name__} čte '{z}' — makra do dávky ⛔"


# ═══════════════════════════════════════════════════════════════════════════
# D. Snímek výživy u zapsaného jídla (O4b A)
# ═══════════════════════════════════════════════════════════════════════════

async def _event(client, headers, **kw):
    payload = {
        "timestamp": kw.pop("timestamp", datetime.now(timezone.utc).isoformat()),
        "portion_value": kw.pop("portion_value", 150.0),
        "portion_unit": kw.pop("portion_unit", "g"),
        "idempotency_key": str(uuid.uuid4()),
    }
    payload.update(kw)
    r = await client.post("/api/v1/meal-events/", headers=headers, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


async def test_snimek_stare_apk_z_katalogu_neznama_zustane_null(client, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=60, kcal=350, fat_g=0)
    ev = await _event(client, auth_headers, meal_id=m["id"], portion_value=150)
    assert ev["nutrition_source"] == "catalog"
    assert ev["nutrition_carbs_g"] == 90 and ev["nutrition_kcal"] == 525
    assert ev["nutrition_fat_g"] == 0          # známá nula zůstane nulou
    assert ev["nutrition_protein_g"] is None   # ⛔ neznámé ≠ 0
    assert ev["nutrition_snapshot_at"] is not None


async def test_snimek_od_klienta_ma_prednost(client, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=60, kcal=350)
    ev = await _event(client, auth_headers, meal_id=m["id"],
                      nutrition_carbs_g=80, nutrition_kcal=None)
    assert ev["nutrition_source"] == "client"
    assert ev["nutrition_carbs_g"] == 80 and ev["nutrition_kcal"] is None


async def test_snimek_nesedi_jednotka_nic_se_nehada(client, auth_headers):
    m = await _create_meal(client, auth_headers, unit="ks", value=1, carbs_grams=25, kcal=120)
    ev = await _event(client, auth_headers, meal_id=m["id"], portion_value=150, portion_unit="g")
    assert ev["nutrition_source"] is None
    assert all(ev[c] is None for c in meal_nutrition.EVENT_NUTRITION_COLUMNS)


async def test_snimek_oprava_katalogu_historii_neprepise(client, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=60, kcal=350)
    ev = await _event(client, auth_headers, meal_id=m["id"], portion_value=100)
    await client.put(f"{MEALS}{m['id']}", headers=auth_headers, json={"kcal": 999})
    r = await client.get(f"/api/v1/meal-events/{ev['id']}", headers=auth_headers)
    assert r.json()["nutrition_kcal"] == 350


async def test_snimek_uprava_porce_preskaluje(client, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=60, kcal=350)
    ev = await _event(client, auth_headers, meal_id=m["id"], portion_value=100)
    await client.put(f"{MEALS}{m['id']}", headers=auth_headers, json={"kcal": 999})
    r = await client.put(f"/api/v1/meal-events/{ev['id']}", headers=auth_headers,
                         json={"portion_value": 200})
    assert r.status_code == 200, r.text
    # Škáluje se SNÍMEK (350 z doby zápisu), ne dnešní katalog (999).
    assert r.json()["nutrition_kcal"] == 700 and r.json()["nutrition_carbs_g"] == 120


async def test_sync_push_stare_apk_a_nove_apk(client, auth_headers):
    m = await _create_meal(client, auth_headers, carbs_grams=60, kcal=350)
    now = datetime.now(timezone.utc).isoformat()
    stare = {"meal_id": m["id"], "idempotency_key": str(uuid.uuid4()), "timestamp": now,
             "portion_value": 50, "portion_unit": "g", "source": "mobile"}
    nove = {**stare, "idempotency_key": str(uuid.uuid4()),
            "nutrition_carbs_g": 31, "nutrition_kcal": 170}
    r = await client.post("/api/v1/sync/push/", headers=auth_headers,
                          json={"meal_events": [stare, nove]})
    assert r.status_code == 200, r.text
    assert r.json()["meal_events"]["accepted"] == 2
    feed = (await client.get("/api/v1/sync/pull/v2", headers=auth_headers)).json()
    by_key = {e["idempotency_key"]: e for e in feed["meal_events"]}
    a, b = by_key[stare["idempotency_key"]], by_key[nove["idempotency_key"]]
    assert (a["nutrition_source"], a["nutrition_carbs_g"], a["nutrition_kcal"]) == ("catalog", 30, 175)
    assert (b["nutrition_source"], b["nutrition_carbs_g"], b["nutrition_kcal"]) == ("client", 31, 170)
    assert b["nutrition_fat_g"] is None


async def test_sync_push_zaporny_snimek_422(client, auth_headers):
    r = await client.post("/api/v1/sync/push/", headers=auth_headers, json={"meal_events": [{
        "meal_name_override": "X jídlo", "idempotency_key": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(), "portion_value": 1,
        "portion_unit": "porce", "nutrition_kcal": -5,
    }]})
    assert r.status_code == 422


# ═══════════════════════════════════════════════════════════════════════════
# E. Denní souhrn výživy (O5 A) — neznámé ≠ 0
# ═══════════════════════════════════════════════════════════════════════════

async def test_denni_souhrn_nezname_neni_nula(client, auth_headers):
    s_kcal = await _create_meal(client, auth_headers, name="S kcal", carbs_grams=50, kcal=400)
    bez_kcal = await _create_meal(client, auth_headers, name="Bez kcal", carbs_grams=20)
    # Poledne v Praze (profil bez zóny ⇒ Europe/Prague).
    den = datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc)
    await _event(client, auth_headers, meal_id=s_kcal["id"], portion_value=100,
                 timestamp=den.isoformat())
    await _event(client, auth_headers, meal_id=bez_kcal["id"], portion_value=100,
                 timestamp=(den + timedelta(hours=2)).isoformat())
    # 23:30 místního času předchozího dne (21:30 UTC) do 28. 9. NEPATŘÍ.
    await _event(client, auth_headers, meal_id=s_kcal["id"], portion_value=100,
                 timestamp=datetime(2026, 9, 27, 21, 30, tzinfo=timezone.utc).isoformat())
    # 00:30 místního 28. 9. (22:30 UTC 27. 9.) do 28. 9. PATŘÍ.
    await _event(client, auth_headers, meal_name_override="Neznámé jídlo", portion_value=1,
                 portion_unit="porce",
                 timestamp=datetime(2026, 9, 27, 22, 30, tzinfo=timezone.utc).isoformat())

    r = await client.get(DAY, headers=auth_headers, params={"date": "2026-09-28"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["timezone"] == "Europe/Prague"
    assert d["meal_count"] == 3 and d["is_complete"] is False
    kcal = d["nutrients"]["kcal"]
    assert (kcal["sum"], kcal["known_count"], kcal["unknown_count"], kcal["is_complete"]) == (
        400, 1, 2, False)
    carbs = d["nutrients"]["carbs_g"]
    assert (carbs["sum"], carbs["known_count"], carbs["unknown_count"]) == (70, 2, 1)
    # Žádná známá hodnota ⇒ součet null, ⛔ ne 0.
    assert d["nutrients"]["protein_g"]["sum"] is None
    assert d["fully_known_count"] == 0


async def test_denni_souhrn_prazdny_den_a_zle_datum(client, auth_headers):
    r = await client.get(DAY, headers=auth_headers, params={"date": "2020-01-01"})
    assert r.status_code == 200
    d = r.json()
    assert d["meal_count"] == 0 and d["nutrients"]["kcal"]["sum"] is None
    for zle in ("2026-13-01", "29.9.2026", "x"):
        r = await client.get(DAY, headers=auth_headers, params={"date": zle})
        assert r.status_code == 422, zle


def test_summarize_day_ciste():
    from types import SimpleNamespace as NS

    evs = [NS(nutrition_carbs_g=10, nutrition_kcal=None, nutrition_protein_g=0,
              nutrition_fat_g=1, nutrition_fiber_g=0),
           NS(nutrition_carbs_g=5, nutrition_kcal=50, nutrition_protein_g=1,
              nutrition_fat_g=1, nutrition_fiber_g=1)]
    s = meal_nutrition.summarize_day(evs)
    assert s["nutrients"]["kcal"] == {"sum": 50, "known_count": 1, "unknown_count": 1,
                                      "is_complete": False}
    assert s["nutrients"]["protein_g"]["sum"] == 1 and s["fully_known_count"] == 1


# ═══════════════════════════════════════════════════════════════════════════
# F. Import katalogu — vzor, validace, limity, duplicity
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("item,kod", [
    ({"name": "X", "portion": 1, "unit": "ks"}, "name_length"),
    ({"name": "A" * 121, "portion": 1, "unit": "ks"}, "name_length"),
    ({"name": "<script>alert(1)</script>", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Pizza &lt;b&gt;", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Pizza https://evil.example", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Pizza z pizza.cz", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Piz​za", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Piz\nza", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": "Pizza‮", "portion": 1, "unit": "ks"}, "name_forbidden_chars"),
    ({"name": 123, "portion": 1, "unit": "ks"}, "name_invalid"),
    ({"name": "Pizza", "portion": 1}, "missing_field"),
    ({"name": "Pizza", "portion": None, "unit": "ks"}, "missing_field"),
    ({"name": "Pizza", "portion": 1, "unit": "kg"}, "unit_invalid"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "photo": "x"}, "unknown_field"),
    ({"name": "Pizza", "portion": "1", "unit": "ks"}, "number_invalid"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "kcal": True}, "number_invalid"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "carbs_g": "20"}, "number_invalid"),
    ({"name": "Pizza", "portion": 0, "unit": "ks"}, "out_of_range"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "kcal": 5001}, "out_of_range"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "fat_g": -1}, "out_of_range"),
    ({"name": "Pizza", "portion": 1, "unit": "ks", "portion_grams": 0}, "out_of_range"),
    ({"name": "Cukr", "portion": 100, "unit": "g", "carbs_g": 100.5}, "exceeds_portion_grams"),
    ({"name": "Rohlík", "portion": 1, "unit": "ks", "portion_grams": 43,
      "carbs_g": 50}, "exceeds_portion_grams"),
    ({"name": "Sirup", "portion": 10, "unit": "ml", "carbs_g": 16}, "exceeds_portion_grams"),
    ({"name": "Sýr", "portion": 100, "unit": "g", "carbs_g": 40, "protein_g": 40,
      "fat_g": 40}, "macros_exceed_portion"),
    ({"name": "Rýže", "portion": 100, "unit": "g", "portion_grams": 150}, "portion_grams_mismatch"),
    ("jen text", "item_invalid"),
    ([1, 2], "item_invalid"),
])
def test_validate_item_odmitne(item, kod):
    ok, err = rules.validate_item(item)
    assert ok is None and err is not None and err.code == kod, (item, err)


def test_validate_item_projde_a_orizne():
    ok, err = rules.validate_item({"name": "  Kuře   s  rýží ", "portion": 1, "unit": " PORCE ",
                                   "carbs_g": 0, "kcal": None})
    assert err is None
    assert (ok.name, ok.unit, ok.carbs_g, ok.kcal) == ("Kuře s rýží", "porce", 0.0, None)
    # med v ml: 142 g/100 ml, sacharidy 116 g ⇒ v mezích hustoty 1,5
    ok, err = rules.validate_item({"name": "Med", "portion": 100, "unit": "ml", "carbs_g": 116})
    assert err is None


async def test_import_po_polozkach_nic_nezmizi(client, auth_headers):
    items = [_item("Dobrá"), _item("<b>zlá</b>"), "ne-objekt", _item("Dobrá 2", kcal=-1),
             _item("Ještě dobrá", kcal=100)]
    r = await _import(client, auth_headers, _file(items))
    assert r.status_code == 200, r.text
    d = r.json()
    assert [i["index"] for i in d["items"]] == [0, 1, 2, 3, 4]
    assert [i["status"] for i in d["items"]] == [
        "created", "rejected", "rejected", "rejected", "created"]
    assert d["items"][1]["reason_code"] == "name_forbidden_chars" and d["items"][1]["reason"]
    assert d["items"][3]["field"] == "kcal"
    assert d["summary"]["created"] == 2 and d["summary"]["rejected"] == 3


async def test_import_nan_v_souboru_odmitne_polozku(client, auth_headers):
    body = ('{"format":"glucobite-meal-catalog","version":1,"items":['
            '{"name":"NaN jídlo","portion":1,"unit":"ks","kcal":NaN},'
            '{"name":"Inf jídlo","portion":Infinity,"unit":"ks"}]}')
    d = (await _import(client, auth_headers, body)).json()
    assert [i["reason_code"] for i in d["items"]] == ["number_invalid", "number_invalid"]


@pytest.mark.parametrize("doc,kod", [
    ({"format": "jiny", "version": 1, "items": []}, "format_invalid"),
    ({"format": rules.FORMAT_ID, "version": 2, "items": []}, "version_unsupported"),
    ({"format": rules.FORMAT_ID, "version": "1", "items": []}, "version_unsupported"),
    ({"format": rules.FORMAT_ID, "version": True, "items": []}, "version_unsupported"),
    ({"format": rules.FORMAT_ID, "version": 1}, "format_invalid"),
    ({"format": rules.FORMAT_ID, "version": 1, "items": {}}, "format_invalid"),
    ({"format": rules.FORMAT_ID, "version": 1, "items": [], "script": "x"}, "unknown_field"),
    ([], "format_invalid"),
])
async def test_import_zla_obalka_422(client, auth_headers, doc, kod):
    r = await _import(client, auth_headers, doc)
    assert r.status_code == 422, r.text
    assert r.json()["error"] == kod and r.json()["message"]


async def test_import_limity(client, auth_headers):
    r = await _import(client, auth_headers, _file([_item(f"Jídlo {i}") for i in range(501)]))
    assert r.status_code == 422 and r.json()["error"] == "too_many_items"
    r = await _import(client, auth_headers, b"{not json")
    assert r.status_code == 422 and r.json()["error"] == "json_invalid"
    r = await _import(client, auth_headers, b"\xff\xfe\x00")
    assert r.status_code == 422 and r.json()["error"] == "json_invalid"
    r = await _import(client, auth_headers, "[" * 200_000 + "]" * 200_000)
    assert r.status_code == 422
    velky = json.dumps(_file([_item("Velké jídlo")])) + " " * rules.MAX_BYTES
    r = await _import(client, auth_headers, velky)
    assert r.status_code == 413 and r.json()["error"] == "payload_too_large"
    assert (await client.get(MEALS, headers=auth_headers)).json()["total"] == 0


async def test_import_duplicity_preskocit_a_doplnit(client, auth_headers):
    rohlik = await _create_meal(client, auth_headers, name="Rohlík", unit="ks", value=1,
                                carbs_grams=24, kcal=None)
    pizza = await _create_meal(client, auth_headers, name="Pizza", unit="porce", value=1)
    items = [
        {"name": "ROHLÍK", "portion": 1, "unit": "ks", "carbs_g": 30, "kcal": 125},   # 0 dup
        {"name": "  rohlík ", "portion": 1, "unit": "ks"},                            # 1 dup v souboru
        {"name": "Pizza", "portion": 2, "unit": "porce", "kcal": 900},                # 2 jiná porce
        {"name": "Nové", "portion": 1, "unit": "ks"},                                 # 3 nové
        {"name": "Ryze", "portion": 1, "unit": "ks"},                                 # 4 diakritika ≠
    ]
    d = (await _import(client, auth_headers, _file(items))).json()
    st = [(i["status"], i["reason_code"]) for i in d["items"]]
    assert st == [("skipped_duplicate", "duplicate_existing"),
                  ("skipped_duplicate", "duplicate_in_file"),
                  ("skipped_duplicate", "duplicate_existing"),
                  ("created", None), ("created", None)]
    assert d["items"][0]["meal_id"] == rohlik["id"]

    # Výslovně vybrané duplicity: doplnit JEN prázdná pole.
    d = (await _import(client, auth_headers, _file(items[:3]),
                       fill_empty=[0, 2])).json()
    assert d["items"][0]["status"] == "filled"
    assert d["items"][0]["filled_fields"] == ["kcal"]
    assert d["items"][2]["status"] == "rejected"
    assert d["items"][2]["reason_code"] == "fill_portion_mismatch"
    r = (await client.get(f"{MEALS}{rohlik['id']}", headers=auth_headers)).json()
    assert r["carbs_grams"] == 24 and r["kcal"] == 125   # sacharidy ⛔ nepřepsané
    assert (await client.get(f"{MEALS}{pizza['id']}", headers=auth_headers)).json()["kcal"] is None
    # Podruhé už není co doplnit.
    d = (await _import(client, auth_headers, _file(items[:1]), fill_empty=[0])).json()
    assert d["items"][0]["reason_code"] == "nothing_to_fill"


async def test_import_dry_run_nic_nezapise(client, auth_headers):
    d = (await _import(client, auth_headers, _file([_item("A jídlo"), _item("<x>")]),
                       dry_run="true")).json()
    assert d["dry_run"] is True
    assert [i["status"] for i in d["items"]] == ["created", "rejected"]
    assert d["items"][0]["meal_id"] is None
    assert (await client.get(MEALS, headers=auth_headers)).json()["total"] == 0


async def test_import_strop_sacharidu_uzivatele(client, auth_headers, db, test_user):
    db.add(UserProfile(user_id=test_user.id, carbs_max_g=100))
    await db.flush()
    d = (await _import(client, auth_headers, _file([
        _item("Hodně", portion=1, unit="porce", carbs_g=150)]))).json()
    assert d["items"][0]["reason_code"] == "carbs_over_user_limit"


async def test_import_klic_koliduje_se_smazanym(client, auth_headers):
    m = await _create_meal(client, auth_headers, name="Guláš", key="gulas", unit="porce", value=1)
    await client.delete(f"{MEALS}{m['id']}", headers=auth_headers)
    d = (await _import(client, auth_headers, _file([
        {"name": "Guláš", "portion": 1, "unit": "porce"}]))).json()
    assert d["items"][0]["status"] == "created"   # smazané není duplicita
    novy = (await client.get(f"{MEALS}{d['items'][0]['meal_id']}", headers=auth_headers)).json()
    assert novy["key"] == "gulas_2"


@pytest.mark.rate_limit_on
async def test_import_rate_limit(client, auth_headers):
    for _ in range(10):
        r = await _import(client, auth_headers, _file([]))
        assert r.status_code == 200
    r = await _import(client, auth_headers, _file([]))
    assert r.status_code == 429


async def test_import_cizi_uzivatel_neni_duplicita(client, auth_headers, db):
    from models.user import User

    cizi = User(email="cizi@glucobite.local", username="cizi", hashed_password="x",
                is_active=True)
    db.add(cizi)
    await db.flush()
    db.add(Meal(user_id=cizi.id, key="tajne", name="Tajné jídlo", name_normalized="tajne jidlo",
                default_portion_unit="ks", default_portion_value=1.0))
    await db.flush()
    d = (await _import(client, auth_headers, _file([
        {"name": "Tajné jídlo", "portion": 1, "unit": "ks"}]))).json()
    assert d["items"][0]["status"] == "created"


# ═══════════════════════════════════════════════════════════════════════════
# G. Export + round-trip
# ═══════════════════════════════════════════════════════════════════════════


async def test_export_verne_i_nestandardni_jednotku(client, auth_headers):
    await _create_meal(client, auth_headers, name="Plátek sýra", unit="plátek", value=1)
    e = (await client.get(EXPORT, headers=auth_headers)).json()
    assert e["items"][0]["unit"] == "plátek"          # ⛔ nic se potichu neupravuje
    # Import ji odmítne S DŮVODEM (jednotka mimo výčet) — ⛔ ne potichu.
    d = (await _import(client, auth_headers, _file(e["items"]))).json()
    assert (d["items"][0]["status"], d["items"][0]["reason_code"]) == (
        "rejected", "unit_invalid")


