"""V2b-B (25. 9. 2026) — katalog potravin: slévání (C17), USDA (NUT01),
`&amp;` v názvech (NEW15), sloučení tvarohu 34 → 11 (NEW14), úspěšnost (MU03).

Rozhodnutí (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md):
- Q10 A (C17): hledání podle jména jen pro záznamy BEZ barcode a se stejným
  source_id; slité záznamy označit (datový skript), ať se znovu stáhnou.
- D005 (NUT01): USDA ⇒ výrazné upozornění „sacharidy včetně vlákniny",
  číslo se NEMĚNÍ, vlákninu neodečítat, bez potvrzování.
- K4-3 (NEW15): ukládat čistý text (bez HTML entit), escapovat až při výstupu.
- K4-3, K5-4 (NEW14): tvaroh 34 → 11 datovým skriptem; 34 jen deaktivovat.
- MU03: úspěšnost = successful / evaluated.

⭐ „Zelený test, který neumí spadnout, netvrdí nic." Každý ⭐ test tady spadl
proti kódu před V2b-B (viz záznam vlny `vlny/zaznamy/V2b-B.md`).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.bolus_suggestion import BolusSuggestion
from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.public_food import PublicFood
from services import food_lookup_service as fls
from utils.text import sanitize_text


# ═══════════════════════════════════════════════════════════════════════════
# Falešné OFF / USDA API (žádná síť)
# ═══════════════════════════════════════════════════════════════════════════

class _FakeResp:
    def __init__(self, status_code: int, body: dict):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _fake_client_factory(off_products: dict[str, dict] | None = None,
                         usda_foods: list[dict] | None = None,
                         calls: list | None = None):
    off_products = off_products or {}
    usda_foods = usda_foods or []

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            if calls is not None:
                calls.append(url)
            if "/api/v2/product/" in url:
                code = url.rsplit("/", 1)[-1].removesuffix(".json")
                p = off_products.get(code)
                if p is None:
                    return _FakeResp(200, {"status": 0})
                return _FakeResp(200, {"status": 1, "product": p})
            if "/foods/search" in url:
                return _FakeResp(200, {"foods": usda_foods})
            if "search.pl" in url:
                return _FakeResp(200, {"products": []})
            return _FakeResp(404, {})

    return _FakeClient


def _jogurt(code: str, carbs: float) -> dict:
    return {
        "code": code,
        "product_name": "Jogurt bílý",
        "brands": "Mlékárna",
        "nutriments": {"carbohydrates_100g": carbs},
        "completeness": 0.9,
    }


# ═══════════════════════════════════════════════════════════════════════════
# C17 — slévání výrobků stejného názvu (Q10 A)
# ═══════════════════════════════════════════════════════════════════════════

async def test_c17_sken_b_neprepise_jogurt_a(db: AsyncSession, monkeypatch):
    """⭐ Modelová situace Q10: jogurt A (5 g/100 g) a B (14 g/100 g), stejný název.

    Před opravou: sken B našel podle jména řádek A, přepsal mu sacharidy na 14
    (barcode zůstal A) ⇒ další sken A vrátil 14 g ⇒ 150 g jogurtu A = 2,1 U
    místo 0,8 U (ICR 10 g/U).
    """
    monkeypatch.setattr(fls.httpx, "AsyncClient", _fake_client_factory(
        off_products={"8590000000001": _jogurt("8590000000001", 5.0),
                      "8590000000002": _jogurt("8590000000002", 14.0)}))

    a = await fls.lookup_barcode(db, "8590000000001")
    assert a["carbs_per_100g"] == 5.0
    b = await fls.lookup_barcode(db, "8590000000002")
    assert b["carbs_per_100g"] == 14.0

    a2 = await fls.lookup_barcode(db, "8590000000001")
    assert a2["carbs_per_100g"] == 5.0, "sken B přepsal jogurt A (C17)"
    assert a2["barcode"] == "8590000000001"
    assert a2["source_id"] == "8590000000001"

    # 150 g jogurtu A při ICR 10 g/U
    davka_a = round(150 * a2["carbs_per_100g"] / 100 / 10, 1)
    assert davka_a == 0.8

    rows = (await db.execute(
        select(PublicFood).where(PublicFood.name == "Jogurt bílý")
    )).scalars().all()
    assert sorted(r.barcode for r in rows) == ["8590000000001", "8590000000002"]
    for r in rows:
        assert r.barcode == r.source_id


async def test_c17_usda_stejny_nazev_jine_fdcid_dva_radky(db: AsyncSession):
    """USDA: stejný název, jiné fdcId ⇒ dva řádky (Q10 A: jen stejné source_id)."""
    base = {"name": "Yogurt, plain", "source": "usda", "confidence": "A"}
    await fls._upsert_food(db, {**base, "source_id": "111", "carbs_per_100g": 4.7})
    await fls._upsert_food(db, {**base, "source_id": "222", "carbs_per_100g": 12.0})
    await db.flush()
    rows = (await db.execute(
        select(PublicFood).where(PublicFood.name == "Yogurt, plain")
    )).scalars().all()
    assert sorted(r.carbs_per_100g for r in rows) == [4.7, 12.0]


async def test_c17_bez_barcode_stejne_source_id_se_aktualizuje(db: AsyncSession):
    """Stejný záznam (bez barcode, stejné source_id) se dál aktualizuje, nevzniká duplikát."""
    base = {"name": "Rice, white", "source": "usda", "source_id": "333", "confidence": "A"}
    await fls._upsert_food(db, {**base, "carbs_per_100g": 28.0})
    await db.flush()
    await fls._upsert_food(db, {**base, "carbs_per_100g": 28.2})
    await db.flush()
    rows = (await db.execute(
        select(PublicFood).where(PublicFood.name == "Rice, white")
    )).scalars().all()
    assert len(rows) == 1
    assert rows[0].carbs_per_100g == 28.2


async def test_c17_radek_s_barcode_se_podle_jmena_nenajde(db: AsyncSession):
    """⭐ Řádek, který má barcode, se podle jména nikdy nepřepíše (ani daty bez barcode)."""
    db.add(PublicFood(barcode="8590000000009", name="Tvaroh", source="off",
                      source_id="8590000000009", carbs_per_100g=3.5, confidence="B",
                      last_fetched_at=datetime.now(timezone.utc)))
    await db.flush()
    await fls._upsert_food(db, {"name": "Tvaroh", "source": "off", "source_id": None,
                                "barcode": None, "carbs_per_100g": 40.0})
    await db.flush()
    rows = (await db.execute(select(PublicFood).where(PublicFood.name == "Tvaroh"))).scalars().all()
    puvodni = [r for r in rows if r.barcode == "8590000000009"]
    assert len(puvodni) == 1 and puvodni[0].carbs_per_100g == 3.5


# ── skript katalog_slite_stale ─────────────────────────────────────────────

async def _slity_radek(db: AsyncSession) -> tuple[PublicFood, PublicFood]:
    now = datetime.now(timezone.utc)
    slity = PublicFood(barcode="8591111111111", name="Jogurt slitý", source="off",
                       source_id="8592222222222", carbs_per_100g=14.0,
                       confidence="B", last_fetched_at=now)
    cisty = PublicFood(barcode="8593333333333", name="Jogurt čistý", source="off",
                       source_id="8593333333333", carbs_per_100g=5.0,
                       confidence="B", last_fetched_at=now)
    db.add_all([slity, cisty])
    await db.flush()
    return slity, cisty


async def test_c17_skript_nanecisto_zaloha_ostre_idempotentni(db: AsyncSession, tmp_path):
    from scripts import katalog_slite_stale as skript

    slity, cisty = await _slity_radek(db)

    r0 = await skript.proved(db, rezim="nanecisto", zaloha_dir=tmp_path)
    assert slity.id in r0["id"] and cisty.id not in r0["id"]
    assert r0["zmeneno"] == 0 and r0["zaloha"] is None
    await db.refresh(slity)
    assert slity.last_fetched_at is not None

    r1 = await skript.proved(db, rezim="zaloha", zaloha_dir=tmp_path)
    assert r1["zmeneno"] == 0 and r1["zaloha"]
    data = json.loads(Path(r1["zaloha"]).read_text(encoding="utf-8"))
    assert any(row["id"] == slity.id for row in data["public_foods"])
    await db.refresh(slity)
    assert slity.last_fetched_at is not None

    r2 = await skript.proved(db, rezim="ostre", zaloha_dir=tmp_path)
    assert r2["zmeneno"] >= 1 and r2["zaloha"]
    await db.refresh(slity)
    await db.refresh(cisty)
    assert slity.last_fetched_at is None
    assert cisty.last_fetched_at is not None

    r3 = await skript.proved(db, rezim="ostre", zaloha_dir=tmp_path)
    assert slity.id not in r3["id"] and r3["zmeneno"] == 0


async def test_c17_slity_radek_se_pri_skenu_stahne_znovu(db: AsyncSession, monkeypatch, tmp_path):
    """Po skriptu: sken A ⇒ cache miss ⇒ znovu z OFF ⇒ správná data A (5 g)."""
    from scripts import katalog_slite_stale as skript

    slity, _ = await _slity_radek(db)
    await skript.proved(db, rezim="ostre", zaloha_dir=tmp_path)

    # Než se přestáhne, hledání v cache ho vrací s příznakem needs_refresh.
    monkeypatch.setattr(fls, "_can_search_off", lambda: False)
    hledani = await fls.search_foods(db, "Jogurt slit", limit=5)
    hit = [r for r in hledani["results"] if r["id"] == slity.id][0]
    assert hit["needs_refresh"] is True

    calls: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _fake_client_factory(
        off_products={"8591111111111": {**_jogurt("8591111111111", 5.0),
                                        "product_name": "Jogurt slitý"}}, calls=calls))
    a = await fls.lookup_barcode(db, "8591111111111")
    assert calls, "slitý řádek se musí stáhnout znovu"
    assert a["carbs_per_100g"] == 5.0
    assert a["source_id"] == "8591111111111"
    assert a["needs_refresh"] is False


# ═══════════════════════════════════════════════════════════════════════════
# NUT01 — USDA: sacharidy včetně vlákniny (D005)
# ═══════════════════════════════════════════════════════════════════════════

async def test_nut01_usda_nese_priznak_vlakniny_cislo_beze_zmeny(db: AsyncSession, monkeypatch):
    """⭐ USDA položka nese příznak „sacharidy včetně vlákniny", číslo se nemění."""
    monkeypatch.setenv("USDA_API_KEY", "test-klic-neni-skutecny")
    monkeypatch.setattr(fls.httpx, "AsyncClient", _fake_client_factory(usda_foods=[{
        "description": "Oats, raw",
        "fdcId": 444,
        "foodNutrients": [
            {"nutrientName": "Carbohydrate, by difference", "value": 66.3},
            {"nutrientName": "Fiber, total dietary", "value": 10.6},
        ],
    }]))
    res = await fls.lookup_usda(db, "oats")
    assert len(res) == 1
    assert res[0]["carbs_per_100g"] == 66.3          # ⛔ vláknina se neodečítá
    assert res[0]["fiber_per_100g"] == 10.6
    assert res[0]["carbs_include_fiber"] is True
    assert res[0]["carbs_note"]

    # Stejná položka z cache (hledání) nese příznak taky.
    monkeypatch.setattr(fls, "_can_search_off", lambda: False)
    hledani = await fls.search_foods(db, "Oats", limit=5)
    hit = [r for r in hledani["results"] if r["name"] == "Oats, raw"][0]
    assert hit["carbs_include_fiber"] is True
    assert hit["carbs_per_100g"] == 66.3


async def test_nut01_off_polozka_priznak_nevime(db: AsyncSession, monkeypatch):
    """OFF: definici sacharidů neznáme ⇒ None (DK11: chybějící údaj = neznalost, ne „ne")."""
    monkeypatch.setattr(fls.httpx, "AsyncClient", _fake_client_factory(
        off_products={"8594444444444": _jogurt("8594444444444", 5.0)}))
    a = await fls.lookup_barcode(db, "8594444444444")
    assert a["carbs_include_fiber"] is None
    assert a["carbs_per_100g"] == 5.0


# ═══════════════════════════════════════════════════════════════════════════
# NEW15 — `&amp;` v názvech (K4-3)
# ═══════════════════════════════════════════════════════════════════════════

def test_new15_sanitize_ampersand_zustava_cisty():
    """⭐ Před opravou: 'A & B' → 'A &amp; B' (a dvojí volání → '&amp;amp;')."""
    assert sanitize_text("A & B") == "A & B"
    assert sanitize_text("Nüsse - Allmonds roasted & salted") == "Nüsse - Allmonds roasted & salted"
    # Dvojí sanitizace (router + service) nesmí nic přidat.
    assert sanitize_text(sanitize_text("A & B")) == "A & B"
    # Už poškozený text se vyčistí.
    assert sanitize_text("roasted &amp;amp; salted") == "roasted & salted"


def test_new15_sanitize_idempotentni():
    for vstup in ["A & B", "<b>x</b>", "3 < 5 > 2", "&lt;b&gt;x&lt;/b&gt;",
                  "Kuře &amp; rýže", "“uvozovky” 'a' \"b\"", "a&amp;amp;amp;b"]:
        jednou = sanitize_text(vstup)
        assert sanitize_text(jednou) == jednou, vstup


def test_new15_xss_ochrana_zustava():
    """Ochrana proti XSS: žádný tag se do DB nedostane — ani zakódovaný entitami."""
    assert sanitize_text("<b>x</b>") == "x"
    assert sanitize_text("<img src=x onerror=alert(1)>ahoj") == "ahoj"
    for vstup in ["<script>alert(1)</script>Oběd",
                  "&lt;script&gt;alert(1)&lt;/script&gt;Oběd",
                  "&amp;lt;img src=x onerror=alert(1)&amp;gt;Oběd",
                  "&lt;!-- x --&gt;Oběd",
                  # řídicí znak uvnitř tagu (před opravou se mazal až na konci)
                  "<\x01script>alert(1)</script>Oběd",
                  "&lt;&#1;script&gt;alert(1)&lt;/script&gt;Oběd"]:
        out = sanitize_text(vstup)
        assert "<script" not in out.lower() and "<img" not in out.lower() and "<!--" not in out, (vstup, out)
        assert "Oběd" in out
    # Neukončený tag (bleach ho nechá jako text) nesmí zůstat jako „<img".
    for vstup in ["x <img src=x onerror=alert(1)", "&lt;img src=x onerror=alert(1)"]:
        out = sanitize_text(vstup)
        assert "<img" not in out and sanitize_text(out) == out, (vstup, out)
    assert sanitize_text("3 < 5") == "3 < 5"
    assert sanitize_text("<3") == "<3"
    # Řídicí znaky pryč, tab/nový řádek zůstávají.
    assert sanitize_text("a\x00b\tc\nd") == "ab\tc\nd"


def test_new15_report_escapuje_ampersand():
    """Escapuje se až při výstupu do HTML (report `_esc`)."""
    from routers.report_html import _esc
    assert _esc(sanitize_text("Rice & Chicken")) == "Rice &amp; Chicken"
    assert _esc(sanitize_text('x" onmouseover="alert(1)')) == "x&quot; onmouseover=&quot;alert(1)"


async def test_new15_api_ulozi_nazev_bez_entity(client, auth_headers, db: AsyncSession):
    """⭐ Celý řetěz router → service → DB: název s & se uloží jako &."""
    resp = await client.post("/api/v1/meals/", headers=auth_headers, json={
        "name": "Nüsse - Allmonds roasted & salted",
        "key": "nusse_amp_test",
    })
    assert resp.status_code in (200, 201), resp.text
    assert resp.json()["name"] == "Nüsse - Allmonds roasted & salted"
    row = (await db.execute(select(Meal).where(Meal.key == "nusse_amp_test"))).scalar_one()
    assert "&amp;" not in row.name


async def test_new15_skript_opravi_existujici_nazvy(db: AsyncSession, test_user, tmp_path):
    from scripts import oprava_amp_nazvu as skript

    m = Meal(user_id=test_user.id, key="amp_legacy", name="Nüsse roasted &amp;amp; salted",
             name_normalized="nusse roasted &amp;amp; salted", default_portion_unit="porce",
             default_portion_value=1.0, notes="Tom &amp; Jerry")
    ok = Meal(user_id=test_user.id, key="amp_ok", name="Čistý & název",
              name_normalized="cisty & nazev", default_portion_unit="porce",
              default_portion_value=1.0)
    db.add_all([m, ok])
    await db.flush()
    db.add(MealAlias(meal_id=m.id, alias="ořechy &amp; sůl", alias_normalized="orechy &amp; sul"))
    db.add(MealEvent(user_id=test_user.id, meal_id=m.id, meal_name_snapshot="Nüsse &amp; salted",
                     idempotency_key=str(uuid.uuid4()), timestamp=datetime.now(timezone.utc),
                     portion_value=1.0, portion_unit="porce"))
    await db.flush()

    r0 = await skript.proved(db, rezim="nanecisto", zaloha_dir=tmp_path)
    assert r0["kandidatu"] >= 4 and r0["zmeneno"] == 0
    await db.refresh(m)
    assert "&amp;" in m.name

    r1 = await skript.proved(db, rezim="ostre", zaloha_dir=tmp_path)
    assert r1["zmeneno"] >= 4 and r1["zaloha"]
    await db.refresh(m)
    await db.refresh(ok)
    assert m.name == "Nüsse roasted & salted"
    assert m.name_normalized == "nusse roasted & salted"
    assert m.notes == "Tom & Jerry"
    assert ok.name == "Čistý & název"
    alias = (await db.execute(select(MealAlias).where(MealAlias.meal_id == m.id))).scalar_one()
    assert alias.alias == "ořechy & sůl" and alias.alias_normalized == "orechy & sul"
    ev = (await db.execute(select(MealEvent).where(MealEvent.meal_id == m.id))).scalar_one()
    assert ev.meal_name_snapshot == "Nüsse & salted"

    r2 = await skript.proved(db, rezim="ostre", zaloha_dir=tmp_path)
    assert r2["kandidatu"] == 0 and r2["zmeneno"] == 0


# ═══════════════════════════════════════════════════════════════════════════
# NEW14 — sloučení „Tvaroh + semínka - bez přídavku" 34 → 11 (K4-3, K5-4)
# ═══════════════════════════════════════════════════════════════════════════

TVAROH = "Tvaroh + semínka - bez přídavku"


async def _dva_tvarohy(db: AsyncSession, user_id: int):
    cil = Meal(user_id=user_id, key="tvaroh_seminka", name=TVAROH, name_normalized="tvaroh + seminka - bez pridavku",
               default_portion_unit="porce", default_portion_value=1.0, carbs_grams=12.0)
    zdroj = Meal(user_id=user_id, key="tvaroh_seminka_druhy", name=TVAROH, name_normalized="tvaroh + seminka - bez pridavku",
                 default_portion_unit="porce", default_portion_value=1.0, carbs_grams=12.0)
    db.add_all([cil, zdroj])
    await db.flush()
    now = datetime.now(timezone.utc)
    ev_ids = []
    for i in range(3):
        ev = MealEvent(user_id=user_id, meal_id=zdroj.id, meal_name_snapshot=TVAROH,
                       idempotency_key=str(uuid.uuid4()), timestamp=now - timedelta(days=i),
                       portion_value=1.0, portion_unit="porce")
        db.add(ev)
        await db.flush()
        ev_ids.append(ev.id)
        db.add(MealProtocol(user_id=user_id, meal_id=zdroj.id, meal_event_id=ev.id, actions=[]))
    db.add(BolusSuggestion(user_id=user_id, meal_id=zdroj.id, suggested_dose=1.2))
    db.add(MealAlias(meal_id=zdroj.id, alias="tvaroh", alias_normalized="tvaroh"))
    db.add(MealAlias(meal_id=cil.id, alias="tvaroh", alias_normalized="tvaroh"))
    db.add(MealAlias(meal_id=zdroj.id, alias="snídaně tvaroh", alias_normalized="snidane tvaroh"))
    await db.flush()
    return cil, zdroj


async def _pocty_odkazu(db: AsyncSession, meal_id: int) -> dict:
    from sqlalchemy import func
    out = {}
    for model in (MealEvent, MealProtocol, BolusSuggestion, MealAlias):
        out[model.__tablename__] = (await db.execute(
            select(func.count()).select_from(model).where(model.meal_id == meal_id)
        )).scalar_one()
    return out


async def test_new14_nanecisto_nic_nezapise(db: AsyncSession, test_user, tmp_path):
    """⭐ Nanečisto: vypíše počty, nic nezapíše, žádný soubor."""
    from scripts import sloucit_tvaroh_34_do_11 as skript
    cil, zdroj = await _dva_tvarohy(db, test_user.id)
    pred = await _pocty_odkazu(db, zdroj.id)

    r = await skript.proved(db, rezim="nanecisto", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert r["odkazy"]["meal_events.meal_id"] == 3
    assert r["odkazy"]["meal_protocols.meal_id"] == 3
    assert r["odkazy"]["bolus_suggestions.meal_id"] == 1
    assert r["odkazy"]["meal_aliases.meal_id"] == 2
    assert r["zmeneno"] == 0 and r["zaloha"] is None
    assert await _pocty_odkazu(db, zdroj.id) == pred
    await db.refresh(zdroj)
    assert zdroj.is_active is True
    assert list(tmp_path.iterdir()) == []


async def test_new14_ostre_presune_vse_a_druhy_beh_nic(db: AsyncSession, test_user, tmp_path):
    """⭐ Ostře: vše z 34 na 11, 34 deaktivovaná (ne smazaná); 2. běh nic."""
    from scripts import sloucit_tvaroh_34_do_11 as skript
    cil, zdroj = await _dva_tvarohy(db, test_user.id)

    rz = await skript.proved(db, rezim="zaloha", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert rz["zaloha"] and rz["zmeneno"] == 0
    data = json.loads(Path(rz["zaloha"]).read_text(encoding="utf-8"))
    assert len(data["meal_events.meal_id"]) == 3
    assert {m["id"] for m in data["meals"]} == {zdroj.id, cil.id}

    r = await skript.proved(db, rezim="ostre", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert r["zmeneno"] > 0 and r["zaloha"]

    po_zdroj = await _pocty_odkazu(db, zdroj.id)
    # V2b-OPRAVY (revize V2b bod 11 / O-B-2, „nic natvrdo"): duplicitní alias
    # „tvaroh" (cíl ho už má) se ⛔ nemaže ani nepřesouvá — zůstává u zdroje.
    assert po_zdroj.pop("meal_aliases") == 1, po_zdroj
    assert all(v == 0 for v in po_zdroj.values()), po_zdroj
    po_cil = await _pocty_odkazu(db, cil.id)
    assert po_cil["meal_events"] == 3
    assert po_cil["meal_protocols"] == 3
    assert po_cil["bolus_suggestions"] == 1
    # alias „tvaroh" už cíl měl ⇒ bez duplicity; „snídaně tvaroh" přesunut
    aliasy = sorted((await db.execute(
        select(MealAlias.alias_normalized).where(MealAlias.meal_id == cil.id)
    )).scalars().all())
    assert aliasy == ["snidane tvaroh", "tvaroh"]

    await db.refresh(zdroj)
    await db.refresh(cil)
    assert zdroj.is_active is False                      # jen deaktivace
    assert "Sloučeno do" in (zdroj.notes or "")
    assert cil.is_active is True
    assert (await db.execute(select(Meal).where(Meal.id == zdroj.id))).scalar_one() is not None

    r2 = await skript.proved(db, rezim="ostre", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert r2["zmeneno"] == 0
    # V2b-OPRAVY: jediný zbylý odkaz je přeskočený duplicitní alias.
    assert r2["odkazy"].pop("meal_aliases.meal_id") == len(r2["aliasy_duplicitni"]) == 1
    assert all(v == 0 for v in r2["odkazy"].values())


async def test_new14_odmitne_cizi_uzivatele(db: AsyncSession, test_user, tmp_path):
    """Pojistka: položky různých uživatelů se neslučují (nic se nezapíše)."""
    from models.user import User
    from scripts import sloucit_tvaroh_34_do_11 as skript
    from utils.security import hash_password

    jiny = User(email="jiny@glucobite.local", username="jiny",
                hashed_password=hash_password("JinyHeslo123!"), is_active=True)
    db.add(jiny)
    await db.flush()
    cil, _ = await _dva_tvarohy(db, test_user.id)
    cizi = Meal(user_id=jiny.id, key="tvaroh_cizi", name=TVAROH, name_normalized="x",
                default_portion_unit="porce", default_portion_value=1.0)
    db.add(cizi)
    await db.flush()
    with pytest.raises(SystemExit):
        await skript.proved(db, rezim="ostre", z_id=cizi.id, do_id=cil.id, zaloha_dir=tmp_path)
    await db.refresh(cizi)
    assert cizi.is_active is True


# ═══════════════════════════════════════════════════════════════════════════
# MU03 — úspěšnost = successful / evaluated
# ═══════════════════════════════════════════════════════════════════════════

async def test_mu03_uspesnost_z_vyhodnocenych(client, auth_headers, db: AsyncSession, test_meal):
    """⭐ 5 vyhodnocených úspěšných + 3 nevyhodnocené ⇒ 100 % (5/5), ne 63 %."""
    for i in range(5):
        db.add(MealProtocol(user_id=test_meal.user_id, meal_id=test_meal.id, actions=[],
                            outcome_evaluated=True, success=True))
    for i in range(3):
        db.add(MealProtocol(user_id=test_meal.user_id, meal_id=test_meal.id, actions=[],
                            outcome_evaluated=False, success=None))
    await db.flush()

    resp = await client.get("/api/v1/meals/stats", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    row = [r for r in resp.json() if r["meal_id"] == test_meal.id][0]
    assert row["occurrence_count"] == 8
    assert row["evaluated_count"] == 5
    assert row["successful_count"] == 5
    assert row["success_rate"] == 1.0


async def test_mu03_bez_vyhodnoceni_uspesnost_nevime(client, auth_headers, db: AsyncSession, test_meal):
    """Nic nevyhodnoceno ⇒ success_rate None (neznalost, ⛔ ne 0 %)."""
    db.add(MealProtocol(user_id=test_meal.user_id, meal_id=test_meal.id, actions=[],
                        outcome_evaluated=False, success=None))
    await db.flush()
    resp = await client.get("/api/v1/meals/stats", headers=auth_headers)
    row = [r for r in resp.json() if r["meal_id"] == test_meal.id][0]
    assert row["evaluated_count"] == 0
    assert row["success_rate"] is None
