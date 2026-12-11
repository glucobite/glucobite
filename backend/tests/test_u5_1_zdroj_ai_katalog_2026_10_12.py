"""U5-1 (12. 10. 2026): původ „AI" u položek katalogu jídel.

Návrh: ``docs/NAVRH-U5-AI-ASISTENT-SIWC-2026-10.md`` §4 + rozhodnutí
majitele 11. 10. (bod 2: *„štítek zmizí, jakmile člověk makroživiny vědomě
potvrdí nebo upraví"*).

* ``POST /meals/import?source=ai`` ⇒ nově založené položky mají
  ``meals.source = 'ai'``; bez parametru dál ``import``; neznámá hodnota = 422.
  Obálka formátu v1 se NEMĚNÍ (původ je query parametr).
* Doplnění duplicity (``fill_empty``) původ existující položky ⛔ nemění.
* ``PUT /meals/{id}`` se ``"source": "manual"`` = výslovné potvrzení člověkem
  ⇒ ``ai`` → ``manual``. Úprava BEZ ``source`` (oblíbená, název, makra ze
  starého APK) štítek ⛔ neshodí; jiný původ (import…) se ⛔ nepřepíše; cizí
  položka ⇒ 404 a nic.
* ``MealSource`` (POST /meals) ``ai`` dál ⛔ nepřijímá — AI položka vzniká
  jen přes přísný import.

„Dnes (HEAD 89a1292e) padá": testy s ``source=ai`` (router i služba),
``source=xyz`` ⇒ 422, potvrzení ``ai`` → ``manual`` a ``MealUpdate(source=…)``
validace. Pojistky (default import, nesouvisející úprava, cizí jídlo, jiný
původ, POST /meals bez ``ai``) projdou dnes i po změně.

Testy běží bez DB (``--noconftest``): repozitáře / DB jsou falešné se stejnou
sémantikou jako skutečné (``get_by_id`` = vlastní a aktivní,
``get_by_id_any_state`` = vlastní v jakémkoli stavu).
"""
from __future__ import annotations

import asyncio
import json
import pathlib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

import routers.meals as meals_router
from database import get_db
from routers.auth import get_current_user
from schemas import meal_catalog as rules
from schemas.meal import MealCreate, MealRead, MealUpdate
from schemas.meal_catalog import MealImportResponse, MealImportSummary
from services import meal_catalog_io
from services.meal_service import MealService

MAJITEL = 1
CIZI = 2
BACKEND = pathlib.Path(__file__).resolve().parents[1]


def _run(coro):
    return asyncio.run(coro)


def _soubor(*nazvy):
    return {
        "format": rules.FORMAT_ID,
        "version": 1,
        "items": [{"name": n, "portion": 100, "unit": "g", "carbs_g": 20} for n in nazvy],
    }


# ═══════════════════════════════════════════════════════════════════════════
# A. Router POST /meals/import — query parametr `source`
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def import_klient(monkeypatch):
    zachyceno: list[dict] = []

    async def fake_import(db, user_id, items, **kw):
        zachyceno.append({"user_id": user_id, "items": items, **kw})
        return MealImportResponse(
            dry_run=kw.get("dry_run", False),
            summary=MealImportSummary(total=0, created=0, filled=0,
                                      skipped_duplicate=0, rejected=0),
            items=[],
        )

    monkeypatch.setattr(meal_catalog_io, "import_catalog", fake_import)
    monkeypatch.setattr(meals_router.rate_limit, "_check", lambda *a, **k: None)

    app = FastAPI()
    app.include_router(meals_router.router, prefix="/api/v1")

    async def fake_db():
        yield SimpleNamespace()

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=MAJITEL)
    return TestClient(app), zachyceno


def _post_import(klient, params=None, doc=None):
    return klient.post(
        "/api/v1/meals/import",
        params=params or {},
        content=json.dumps(doc or _soubor("Snickers")),
        headers={"Content-Type": "application/json"},
    )


def test_import_source_ai_preda_ai_2026_10_12(import_klient):
    klient, zachyceno = import_klient
    r = _post_import(klient, {"source": "ai"})
    assert r.status_code == 200, r.text
    assert zachyceno[-1]["source"] == "ai"


def test_import_bez_source_zustava_import_2026_10_12(import_klient):
    klient, zachyceno = import_klient
    r = _post_import(klient)
    assert r.status_code == 200, r.text
    assert zachyceno[-1].get("source", "import") == "import"


def test_import_neznamy_source_422_nic_se_neimportuje_2026_10_12(import_klient):
    klient, zachyceno = import_klient
    for spatne in ("xyz", "manual", "AI", ""):
        r = _post_import(klient, {"source": spatne})
        assert r.status_code == 422, (spatne, r.status_code, r.text)
    assert zachyceno == []


def test_import_obalka_v1_dal_prisna_neznamy_klic_422_2026_10_12(import_klient):
    """Původ ⛔ nesmí jít klíčem v obálce (formát v1 beze změny)."""
    klient, zachyceno = import_klient
    doc = {**_soubor("Snickers"), "source": "ai"}
    r = _post_import(klient, {"source": "ai"}, doc)
    assert r.status_code == 422, r.text
    assert zachyceno == []


# ═══════════════════════════════════════════════════════════════════════════
# B. Služba import_catalog — co se skutečně zapíše
# ═══════════════════════════════════════════════════════════════════════════

class FakeImportRepo:
    def __init__(self, existujici):
        self.existujici = existujici
        self.zalozene: list[dict] = []
        self.upravene: list[tuple] = []

    async def list_all_active(self, user_id):
        return [m for m in self.existujici if m.user_id == user_id and m.is_active]

    async def list_keys(self, user_id):
        return {m.key for m in self.existujici if m.user_id == user_id}

    async def create(self, **kw):
        self.zalozene.append(kw)
        return SimpleNamespace(id=100 + len(self.zalozene), **kw)

    async def update(self, meal, **fields):
        self.upravene.append((meal, fields))
        for k, v in fields.items():
            setattr(meal, k, v)
        return meal


class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeImportDb:
    def __init__(self):
        self.commity = 0

    def begin_nested(self):
        return _Nested()

    async def commit(self):
        self.commity += 1


class FakeAudit:
    zaznamy: list[dict] = []

    def __init__(self, db):
        pass

    async def log(self, **kw):
        FakeAudit.zaznamy.append(kw)


def _existujici_jidlo(nazev="Snickers", source="import", **kw):
    m = SimpleNamespace(
        id=7, user_id=MAJITEL, is_active=True, key="snickers", name=nazev,
        default_portion_unit="g", default_portion_value=100.0,
        carbs_grams=None, kcal=None, protein_g=None, fat_g=None, fiber_g=None,
        portion_grams=None, source=source,
    )
    for k, v in kw.items():
        setattr(m, k, v)
    return m


@pytest.fixture
def import_sluzba(monkeypatch):
    stav = {}

    def nastav(existujici=()):
        repo = FakeImportRepo(list(existujici))
        stav["repo"] = repo
        monkeypatch.setattr(meal_catalog_io, "MealRepository", lambda db: repo)

        async def strop(db, user_id):
            return 500.0

        monkeypatch.setattr(meal_catalog_io, "_carbs_max_for", strop)
        FakeAudit.zaznamy = []
        monkeypatch.setattr(meal_catalog_io, "AuditService", FakeAudit)
        return repo

    return nastav


def test_sluzba_source_ai_zalozi_polozky_ai_2026_10_12(import_sluzba):
    repo = import_sluzba()
    db = FakeImportDb()
    res = _run(meal_catalog_io.import_catalog(
        db, MAJITEL, _soubor("Snickers", "Rohlík")["items"], source="ai",
    ))
    assert res.summary.created == 2
    assert [z["source"] for z in repo.zalozene] == ["ai", "ai"]
    assert FakeAudit.zaznamy[-1]["new_value"]["source"] == "ai"


def test_sluzba_bez_source_zalozi_import_2026_10_12(import_sluzba):
    repo = import_sluzba()
    res = _run(meal_catalog_io.import_catalog(
        FakeImportDb(), MAJITEL, _soubor("Snickers")["items"],
    ))
    assert res.summary.created == 1
    assert repo.zalozene[0]["source"] == "import"


def test_sluzba_source_ai_dry_run_nic_nezapise_2026_10_12(import_sluzba):
    repo = import_sluzba()
    db = FakeImportDb()
    res = _run(meal_catalog_io.import_catalog(
        db, MAJITEL, _soubor("Snickers")["items"], dry_run=True, source="ai",
    ))
    assert res.dry_run is True and res.summary.created == 1
    assert repo.zalozene == [] and db.commity == 0


def test_sluzba_source_ai_doplneni_duplicity_puvod_nemeni_2026_10_12(import_sluzba):
    """`filled` doplní jen prázdná pole; původ existující položky zůstane."""
    puvodni = _existujici_jidlo(source="manual")
    repo = import_sluzba([puvodni])
    res = _run(meal_catalog_io.import_catalog(
        FakeImportDb(), MAJITEL, _soubor("Snickers")["items"],
        fill_empty_indexes=[0], source="ai",
    ))
    assert res.items[0].status == "filled"
    assert puvodni.carbs_grams == 20
    assert puvodni.source == "manual"
    assert all("source" not in f for _, f in repo.upravene)


def test_sluzba_neznamy_source_odmitne_2026_10_12(import_sluzba):
    import_sluzba()
    with pytest.raises(ValueError):
        _run(meal_catalog_io.import_catalog(
            FakeImportDb(), MAJITEL, _soubor("Snickers")["items"], source="xyz",
        ))


# ═══════════════════════════════════════════════════════════════════════════
# C. PUT /meals/{id} — potvrzení člověkem (ai → manual)
# ═══════════════════════════════════════════════════════════════════════════

class FakeMealRepo:
    def __init__(self, jidla):
        self.jidla = {j.id: j for j in jidla}

    async def get_by_id(self, meal_id, user_id):
        j = self.jidla.get(meal_id)
        return j if j and j.user_id == user_id and j.is_active else None

    async def get_by_id_any_state(self, meal_id, user_id):
        j = self.jidla.get(meal_id)
        return j if j and j.user_id == user_id else None

    async def update(self, meal, **fields):
        for k, v in fields.items():
            setattr(meal, k, v)
        return meal


class FakeUpdateDb:
    def __init__(self):
        self.commity = 0

    async def commit(self):
        self.commity += 1

    async def execute(self, *a, **k):  # _carbs_max_for: profil neexistuje
        return SimpleNamespace(scalar_one_or_none=lambda: None)


class FakeServiceAudit:
    def __init__(self):
        self.zaznamy: list[dict] = []

    async def log(self, **kw):
        self.zaznamy.append(kw)


def _jidlo(id_=1, *, user_id=MAJITEL, source="ai", aktivni=True):
    return SimpleNamespace(
        id=id_, user_id=user_id, is_active=aktivni, source=source,
        key=f"jidlo_{id_}", name="Snickers", name_normalized="snickers",
        category_id=None, category_snapshot=None,
        default_portion_unit="g", default_portion_value=50.0, notes=None,
        carbs_grams=30.0, kcal=245.0, protein_g=4.0, fat_g=12.0, fiber_g=1.0,
        portion_grams=None, is_favorite=False, photo_path=None,
        created_at=datetime(2026, 10, 12, tzinfo=timezone.utc),
        updated_at=datetime(2026, 10, 12, tzinfo=timezone.utc),
    )


def _sluzba(*jidla):
    db = FakeUpdateDb()
    service = MealService(db)
    service.repo = FakeMealRepo(jidla)
    service.audit = FakeServiceAudit()
    return service, db


def _put(service, meal_id, user_id, **telo):
    return _run(meals_router.update_meal(
        meal_id, MealUpdate(**telo), SimpleNamespace(id=user_id), service,
    ))


def test_potvrzeni_ai_na_manual_2026_10_12():
    j = _jidlo()
    service, db = _sluzba(j)
    out = _put(service, j.id, MAJITEL, source="manual")
    assert j.source == "manual"
    assert out.source == "manual"
    assert db.commity == 1
    assert service.audit.zaznamy[-1]["action"] == "meal.ai_confirmed"


def test_uprava_maker_s_potvrzenim_ai_na_manual_2026_10_12():
    j = _jidlo()
    service, _ = _sluzba(j)
    _put(service, j.id, MAJITEL, carbs_grams=28, kcal=250, source="manual")
    assert (j.source, j.carbs_grams, j.kcal) == ("manual", 28, 250)


def test_nesouvisejici_uprava_ai_nezmeni_2026_10_12():
    """Telefon posílá v PUT vždy celé tělo (sacharidy, makra, oblíbená) —
    bez výslovného `source` ⛔ nesmí štítek zmizet (oblíbená, fotka, staré APK)."""
    j = _jidlo()
    service, db = _sluzba(j)
    _put(service, j.id, MAJITEL, name="Snickers", carbs_grams=30, kcal=245,
         protein_g=4, fat_g=12, fiber_g=1, portion_grams=None, is_favorite=True)
    assert j.source == "ai" and j.is_favorite is True
    assert db.commity == 1
    assert service.audit.zaznamy == []


@pytest.mark.parametrize("puvod", ["import", "manual", "barcode", "food_db", None])
def test_potvrzeni_jiny_puvod_nemeni_2026_10_12(puvod):
    j = _jidlo(source=puvod)
    service, _ = _sluzba(j)
    _put(service, j.id, MAJITEL, source="manual", is_favorite=True)
    assert j.source == puvod
    assert service.audit.zaznamy == []


def test_potvrzeni_cizi_jidlo_404_a_nic_2026_10_12():
    cizi = _jidlo(user_id=CIZI)
    service, db = _sluzba(cizi)
    with pytest.raises(HTTPException) as e:
        _put(service, cizi.id, MAJITEL, source="manual")
    assert e.value.status_code == 404
    assert cizi.source == "ai" and db.commity == 0
    assert service.audit.zaznamy == []


def test_potvrzeni_neexistujici_jidlo_404_2026_10_12():
    service, db = _sluzba()
    with pytest.raises(HTTPException) as e:
        _put(service, 999, MAJITEL, source="manual")
    assert e.value.status_code == 404 and db.commity == 0


@pytest.mark.parametrize("spatne", ["ai", "import", "xyz", ""])
def test_meal_update_source_jen_manual_2026_10_12(spatne):
    with pytest.raises(ValidationError):
        MealUpdate(source=spatne)


def test_meal_update_bez_source_je_none_2026_10_12():
    """Staré APK pole nezná ⇒ ``None`` ⇒ beze změny."""
    assert MealUpdate(is_favorite=True).source is None
    assert MealUpdate(source="manual").source == "manual"


def test_post_meals_ai_dal_nepovoleno_2026_10_12():
    """Návrh §4.1 / ❔11: AI položka vzniká JEN přes import (přísná validace)."""
    with pytest.raises(ValidationError):
        MealCreate(name="Snickers", key="snickers", source="ai")


def test_meal_read_nese_ai_pro_pull_2026_10_12():
    """Telefon tahá katalog přes `GET /meals/` (MealRead) ⇒ `source` se
    rozšíří na ostatní zařízení stejně jako ostatní pole položky."""
    j = _jidlo()
    data = MealRead.model_validate(j).model_dump()
    assert data["source"] == "ai"


# ═══════════════════════════════════════════════════════════════════════════
# D. ⛔ Původ položky nevstupuje do výpočtu dávky (statická pojistka)
# ═══════════════════════════════════════════════════════════════════════════

DAVKOVE_SOUBORY = [
    "services/bolus_calculator_service.py",
    "services/meal_protocol_service.py",
    "services/historie_nabidky.py",
    "services/historie_rozpad.py",
    "services/isf_service.py",
    "routers/bolus_calculator.py",
]


@pytest.mark.parametrize("soubor", DAVKOVE_SOUBORY)
def test_davka_necte_puvod_jidla_2026_10_12(soubor):
    text = (BACKEND / soubor).read_text(encoding="utf-8")
    for zakazane in ("Meal.source", "meal.source", "SOURCE_AI",
                     "MEAL_SOURCE_AI", "MEAL_SOURCE_MANUAL"):
        assert zakazane not in text, (soubor, zakazane)
