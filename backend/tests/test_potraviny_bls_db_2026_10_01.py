"""⭐ POTRAVINY-BLS (1. 10. 2026) — import BLS 4.0 do `public_foods` a hledání (s DB).

Záznam: docs/tester1/zaznamy/POTRAVINY-BLS.md. Statické testy:
tests/test_potraviny_bls_2026_10_01.py.

„Dnes spadne → po opravě projde": před POTRAVINY-BLS chybí `scripts/import_bls.py`
(ImportError) a hledání „knedlik" / „houskový knedlík" / „chleba" BLS řádky
nenajde (bez diakritiky / slovosled / synonyma).

    cd <repo> && GB_PGDATA=/tmp/pg_bls bash scripts/dev-sandbox-postgres.sh \
        tests/test_potraviny_bls_db_2026_10_01.py
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from models.public_food import PublicFood
from scripts import import_bls
from services import bls_katalog
from services import food_lookup_service as fls


def _vyber(*kody: str) -> list[dict]:
    podle = {p["kod"]: p for p in bls_katalog.nacti()["polozky"]}
    return [podle[k] for k in kody]


async def _pocet_bls(db) -> int:
    return (await db.execute(
        select(func.count()).select_from(PublicFood).where(PublicFood.source == "bls")
    )).scalar_one()


@pytest.fixture
def bez_off(monkeypatch):
    """Hledání jen v lokálním katalogu — OFF se nevolá (žádná síť)."""
    monkeypatch.setattr(fls, "_can_search_off", lambda: False)
    monkeypatch.setattr(fls, "_can_search_off_svet", lambda: False)
    monkeypatch.delenv("USDA_API_KEY", raising=False)


# ═══════════════════════════════════════════════════════════════════════════
# Import: počet, nanečisto, idempotence
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_nanecisto_nic_nezapise(db):
    s = await import_bls.proved(db, apply=False)
    assert s["novych"] == len(bls_katalog.nacti()["polozky"])
    assert await _pocet_bls(db) == 0


@pytest.mark.asyncio
async def test_ostre_vlozi_vse_a_druhy_beh_nic(db):
    n = len(bls_katalog.nacti()["polozky"])
    s1 = await import_bls.proved(db, apply=True)
    assert s1["novych"] == n and s1["beze_zmeny"] == 0
    assert await _pocet_bls(db) == n

    s2 = await import_bls.proved(db, apply=True)
    assert s2["novych"] == 0
    assert s2["beze_zmeny"] == n
    assert s2["zmenene"] == [] and s2["prepsano"] == 0
    assert await _pocet_bls(db) == n  # ⛔ žádná duplicita

    # stabilní klíč bls:<kód> je jedinečný
    duplicity = (await db.execute(
        select(PublicFood.source_id).where(PublicFood.source == "bls")
        .group_by(PublicFood.source_id).having(func.count() > 1)
    )).scalars().all()
    assert duplicity == []


@pytest.mark.asyncio
async def test_radek_ma_cesky_nazev_zdroj_a_null_ne_nulu(db):
    # H151000 kokosová voda: BLS vláknina „-"; M032100 mozzarella: vláknina „<LOD"
    await import_bls.proved(db, apply=True, polozky=_vyber("E608032", "H151000", "M032100"))
    radky = {r.source_id: r for r in (await db.execute(
        select(PublicFood).where(PublicFood.source == "bls"))).scalars().all()}
    knedlik = radky["bls:E608032"]
    assert knedlik.name_cs == "Knedlík houskový (český), vařený"
    assert knedlik.name == knedlik.name_cs
    assert abs(knedlik.carbs_per_100g - 25.33) < 0.01
    assert knedlik.confidence == "A" and knedlik.category
    assert knedlik.barcode is None and knedlik.brand is None
    assert radky["bls:H151000"].fiber_per_100g is None   # ⛔ ne 0
    assert radky["bls:M032100"].fiber_per_100g is None   # ⛔ ne 0
    assert radky["bls:M032100"].carbs_per_100g is not None


# ═══════════════════════════════════════════════════════════════════════════
# Import nepřepíše cizí ani ručně upravené řádky
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_neprepise_off_ani_seed_se_stejnym_jmenem(db):
    rohlik_bls = _vyber("B511000")[0]
    db.add(PublicFood(name=rohlik_bls["nazev"], source="off", barcode="8590000000011",
                      source_id="8590000000011", carbs_per_100g=60.0, confidence="B"))
    db.add(PublicFood(name="Rohliky", name_cs="Rohliky", source="manual",
                      carbs_per_100g=52.0, confidence="A"))
    await db.flush()
    await import_bls.proved(db, apply=True, polozky=[rohlik_bls])
    off = (await db.execute(select(PublicFood).where(PublicFood.source == "off"))).scalar_one()
    seed = (await db.execute(select(PublicFood).where(PublicFood.source == "manual"))).scalar_one()
    assert off.carbs_per_100g == 60.0 and off.barcode == "8590000000011"
    assert seed.carbs_per_100g == 52.0 and seed.name == "Rohliky"
    assert await _pocet_bls(db) == 1


@pytest.mark.asyncio
async def test_prevzaty_radek_jineho_zdroje_se_nemeni_ani_neduplikuje(db):
    db.add(PublicFood(name="Rohlík ručně", source="manual", source_id="bls:B511000",
                      carbs_per_100g=99.0, confidence="A"))
    await db.flush()
    s = await import_bls.proved(db, apply=True, polozky=_vyber("B511000"))
    assert s["cizi_zdroj"] == ["bls:B511000"] and s["novych"] == 0
    radky = (await db.execute(
        select(PublicFood).where(PublicFood.source_id == "bls:B511000"))).scalars().all()
    assert len(radky) == 1 and radky[0].carbs_per_100g == 99.0


@pytest.mark.asyncio
async def test_rucne_upraveny_bls_radek_se_bez_volby_neprepise(db):
    polozky = _vyber("E608032")
    await import_bls.proved(db, apply=True, polozky=polozky)
    radek = (await db.execute(
        select(PublicFood).where(PublicFood.source_id == "bls:E608032"))).scalar_one()
    radek.carbs_per_100g = 30.0  # ruční úprava správcem
    radek.name_cs = "Knedlík houskový – náš"
    await db.flush()

    s = await import_bls.proved(db, apply=True, polozky=polozky)
    assert s["prepsano"] == 0
    assert s["zmenene"][0]["source_id"] == "bls:E608032"
    assert set(s["zmenene"][0]["pole"]) == {"carbs_per_100g", "name_cs"}
    await db.refresh(radek)
    assert radek.carbs_per_100g == 30.0 and radek.name_cs == "Knedlík houskový – náš"

    s = await import_bls.proved(db, apply=True, prepsat_zmenene=True, polozky=polozky)
    assert s["prepsano"] == 1
    await db.refresh(radek)
    assert abs(radek.carbs_per_100g - 25.33) < 0.01
    assert radek.name_cs == "Knedlík houskový (český), vařený"
    assert await _pocet_bls(db) == 1


# ═══════════════════════════════════════════════════════════════════════════
# Hledání: knedlík / rohlík s CZ názvem a source=bls
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize("dotaz", ["knedlík", "knedlik", "Knedlík houskový", "houskový knedlík",
                                   "knedliky"])
async def test_hledani_najde_knedlik(db, bez_off, dotaz):
    await import_bls.proved(db, apply=True)
    out = await fls.search_foods(db, dotaz, limit=20)
    sids = [r.get("source_id") for r in out["results"]]
    assert "bls:E608032" in sids, (dotaz, [r["name_cs"] for r in out["results"]])
    hit = next(r for r in out["results"] if r.get("source_id") == "bls:E608032")
    assert hit["source"] == "bls"
    assert hit["name_cs"] == "Knedlík houskový (český), vařený"
    assert hit["carbs_include_fiber"] is False and hit["needs_refresh"] is False


@pytest.mark.asyncio
async def test_hledani_rohlik_chleba_ryze(db, bez_off):
    await import_bls.proved(db, apply=True)
    for dotaz, sid in (("rohlík", "bls:B511000"), ("rohlik", "bls:B511000"),
                       ("chleba", "bls:B271000"), ("rýže vařená", "bls:C352032")):
        out = await fls.search_foods(db, dotaz, limit=20)
        sids = [r.get("source_id") for r in out["results"]]
        assert sid in sids, (dotaz, [r["name_cs"] for r in out["results"]])


@pytest.mark.asyncio
async def test_presna_shoda_je_nahore(db, bez_off):
    await import_bls.proved(db, apply=True)
    out = await fls.search_foods(db, "Rýže bílá, vařená", limit=20)
    assert out["results"][0]["source_id"] == "bls:C352032"
    out = await fls.search_foods(db, "knedlík", limit=20)
    # prefixová shoda („Knedlík …") před položkami, kde je knedlík jinde v názvu
    prvni = [r["name_cs"] for r in out["results"][:5]]
    assert all(n.lower().startswith("knedlík") for n in prvni), prvni


@pytest.mark.asyncio
async def test_api_search_tvar_odpovedi_beze_zmeny(client, db, bez_off, monkeypatch):
    # ⭐ U14 / B3 (18. 10. 2026): `bez_off` vypíná OFF přes omezovač
    # (`_can_search_off` = False) a ten teď ADITIVNĚ hlásí
    # `source_unavailable` + `reason: "off_rate_limited"`. Tenhle test hlídá
    # tvar, když OFF FUNGUJE ⇒ OFF tu „odpoví, nic nového" (bez sítě).
    async def _off_odpovedel_nic(query, page_size, *, cz):
        return "ok", []

    monkeypatch.setattr(fls, "_can_search_off", lambda: True)
    monkeypatch.setattr(fls, "_off_hledej", _off_odpovedel_nic)
    await import_bls.proved(db, apply=True, polozky=_vyber("E608032", "B511000"))
    db.add(PublicFood(name="Knedliky houskove", name_cs="Knedliky houskove", source="manual",
                      carbs_per_100g=36.0, confidence="B"))
    await db.flush()
    r = await client.get("/api/v1/foods/search", params={"q": "knedlík"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"results", "total", "sources"}
    bls = [x for x in body["results"] if x["source"] == "bls"]
    assert bls and bls[0]["name_cs"] == "Knedlík houskový (český), vařený"
    # tvar položky = food_to_dict (stejné klíče jako OFF / seed)
    seed = next(x for x in body["results"] if x["source"] == "manual")
    assert set(bls[0]) == set(seed)
    assert {"carbs_per_100g", "source", "source_id", "confidence", "name_cs",
            "carbs_include_fiber", "carbs_note", "needs_refresh"} <= set(bls[0])
