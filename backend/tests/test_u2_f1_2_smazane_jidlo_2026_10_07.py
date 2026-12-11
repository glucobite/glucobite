"""⭐ U2-F1-2 (7. 10. 2026) „Zmrzlina 404": záznam jídla s odkazem na
SOFT-SMAZANOU VLASTNÍ položku katalogu se musí na serveru PŘIJMOUT.

Fakt: telefon 4. 10. 12:43 zapsal jídlo s ``meal_id`` položky „Zmrzlina",
kterou majitel později smazal (``meals.is_active = false``). Na HEAD
``MealEventService.create`` hledá položku přes ``MealRepository.get_by_id``
(jen aktivní) ⇒ 404 ``MEAL_NOT_FOUND`` ⇒ záznam v telefonu navždy blokovaný
(U2-2 hlásí „server záznam odmítl (chyba 404)"). Záznam jídla je HISTORIE
(co člověk snědl), ne úprava katalogu.

Dnes (HEAD) padají testy ``..._prijme_...`` (create: 404; sync: ``meal_id``
zahozen a název „Unknown"); po opravě projdou. Pojistky: cizí / neexistující
``meal_id`` dál 404 (create) / None (sync, B6); aktivní položka beze změny;
smazanou položku katalog, /recent, /favorites, /search ani /stats dál
nenabízí (filtr ``is_active``) ⇒ zápis záznamu ji „neoživí".

Testy běží bez DB (``--noconftest``): repozitáře jsou nahrazené falešnými se
STEJNOU sémantikou filtrů jako skutečné dotazy (ta je ověřená zvlášť
kompilací SQL skutečného ``MealRepository``).
"""
from __future__ import annotations

import asyncio
import inspect
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

import routers.meals as meals_router
import services.meal_event_service as mes
import services.sync_service as ss
from repositories.meal_repo import MealRepository
from schemas.meal_event import MealEventCreate, MealEventUpdate
from schemas.sync import SyncPushMealEvent
from utils.errors import AppError

MAJITEL = 1
CIZI = 2


# ── falešné repozitáře / DB ──────────────────────────────────────────────────

def _jidlo(id_, *, user_id=MAJITEL, aktivni=True, nazev="Zmrzlina",
           category_id=None):
    return SimpleNamespace(
        id=id_, user_id=user_id, is_active=aktivni, name=nazev,
        category_id=category_id, category_snapshot=None,
        carbs_grams=None, kcal=None, protein_g=None, fat_g=None,
        fiber_g=None, portion_grams=None,
        default_portion_value=1.0, default_portion_unit="porce",
    )


class FakeMealRepo:
    """Stejné filtry jako ``MealRepository``: ``get_by_id`` = vlastní A
    aktivní, ``get_by_id_any_state`` = vlastní v jakémkoli stavu."""

    def __init__(self, jidla):
        self.jidla = {j.id: j for j in jidla}

    async def get_by_id(self, meal_id, user_id):
        j = self.jidla.get(meal_id)
        return j if j and j.user_id == user_id and j.is_active else None

    async def get_by_id_any_state(self, meal_id, user_id):
        j = self.jidla.get(meal_id)
        return j if j and j.user_id == user_id else None


class FakeEventRepo:
    def __init__(self):
        self.zalozene: list[dict] = []

    async def create(self, **kw):
        self.zalozene.append(kw)
        return SimpleNamespace(id=len(self.zalozene), **kw)

    async def get_by_id(self, event_id, user_id):
        return None


class FakeCatRepo:
    async def get_by_id(self, cat_id, user_id):
        return SimpleNamespace(name="Dezerty") if cat_id else None


class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class FakeDb:
    def begin_nested(self):
        return _Nested()

    async def commit(self):
        pass

    async def refresh(self, obj):
        pass


class FakeAudit:
    async def log(self, **kw):
        pass


async def _nic(*a, **kw):
    return None


@pytest.fixture
def bez_pozadi(monkeypatch):
    """Vedlejší kroky create (re-link dávky, přestavba protokolu, přepočet)
    jsou tu mimo téma — nahrazené no-op."""
    monkeypatch.setattr(mes, "auto_link_meal_to_dose", _nic)
    monkeypatch.setattr(mes, "po_zalozeni_jidel", _nic)
    monkeypatch.setattr(mes, "invalidate_after_meal_change", lambda *a, **k: None)
    monkeypatch.setattr(mes, "fire_and_forget", _nic)
    monkeypatch.setattr(ss, "auto_link_meal_to_dose", _nic)


def _sluzba(jidla):
    s = object.__new__(mes.MealEventService)
    s.db = FakeDb()
    s.repo = FakeEventRepo()
    s.meal_repo = FakeMealRepo(jidla)
    s.cat_repo = FakeCatRepo()
    s.audit = FakeAudit()
    return s


def _ts():
    return datetime.now(timezone.utc) - timedelta(minutes=10)


def _create(meal_id, **kw):
    return MealEventCreate(
        meal_id=meal_id, portion_value=1.0, portion_unit="porce",
        timestamp=_ts(), idempotency_key=str(uuid.uuid4()), **kw,
    )


def _katalog():
    return [
        _jidlo(110, aktivni=False, category_id=7),          # smazaná vlastní
        _jidlo(132, aktivni=False),                          # smazaná vlastní
        _jidlo(200, nazev="Rohlík"),                         # aktivní vlastní
        _jidlo(300, user_id=CIZI, nazev="Cizí dort"),        # cizí aktivní
        _jidlo(301, user_id=CIZI, aktivni=False, nazev="Cizí smazané"),
    ]


# ── create (POST /meal-events/) ──────────────────────────────────────────────

def test_create_prijme_vlastni_smazanou_polozku_2026_10_07(bez_pozadi):
    """HEAD: 404 MEAL_NOT_FOUND. Teď: uloží se se snímkem názvu i kategorie
    a ``meal_id`` zůstane (vazba jako u záznamů zapsaných před smazáním)."""
    s = _sluzba(_katalog())
    event = asyncio.run(s.create(_create(110), MAJITEL))
    assert event.meal_name_snapshot == "Zmrzlina"
    assert event.category_snapshot == "Dezerty"
    assert event.meal_id == 110
    assert len(s.repo.zalozene) == 1


def test_create_prijme_i_druhou_smazanou_zmrzlinu_2026_10_07(bez_pozadi):
    s = _sluzba(_katalog())
    event = asyncio.run(s.create(_create(132), MAJITEL))
    assert (event.meal_id, event.meal_name_snapshot) == (132, "Zmrzlina")


@pytest.mark.parametrize("meal_id", [300, 301, 999999])
def test_create_cizi_nebo_neexistujici_dal_404_2026_10_07(bez_pozadi, meal_id):
    """Pojistka: cizí (aktivní i smazaná) a neexistující položka dál 404 —
    oprava NEOTEVÍRÁ cross-tenant odkaz."""
    s = _sluzba(_katalog())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(s.create(_create(meal_id), MAJITEL))
    assert exc.value.status_code == 404
    assert exc.value.detail == AppError.MEAL_NOT_FOUND
    assert s.repo.zalozene == []


def test_create_aktivni_polozka_beze_zmeny_2026_10_07(bez_pozadi):
    s = _sluzba(_katalog())
    event = asyncio.run(s.create(_create(200), MAJITEL))
    assert (event.meal_id, event.meal_name_snapshot) == (200, "Rohlík")


def test_create_bez_meal_id_s_override_beze_zmeny_2026_10_07(bez_pozadi):
    s = _sluzba(_katalog())
    event = asyncio.run(s.create(
        MealEventCreate(meal_name_override="Improvizace", portion_value=1.0,
                        portion_unit="porce", timestamp=_ts(),
                        idempotency_key=str(uuid.uuid4())),
        MAJITEL))
    assert event.meal_id is None
    assert event.meal_name_snapshot == "Improvizace"


# ── sync push (POST /sync/push/) ─────────────────────────────────────────────

def _sync(jidla):
    s = object.__new__(ss.SyncService)
    s.db = FakeDb()
    s.meal_repo = FakeMealRepo(jidla)
    s.meal_event_repo = FakeEventRepo()
    return s


def _push(meal_id):
    return SyncPushMealEvent(
        meal_id=meal_id, idempotency_key=str(uuid.uuid4()), timestamp=_ts(),
        portion_value=1.0, portion_unit="porce",
    )


def test_sync_prijme_vlastni_smazanou_polozku_2026_10_07(bez_pozadi):
    """HEAD: ``meal_id`` zahozen (None) a bez override název „Unknown"
    (název jídla potichu ztracen — DK11). Teď: vazba i název zůstanou."""
    s = _sync(_katalog())
    r = asyncio.run(s.push_meal_events([_push(110)], MAJITEL))
    assert r.accepted == 1 and r.conflicts == []
    z = s.meal_event_repo.zalozene[0]
    assert z["meal_id"] == 110
    assert z["meal_name_snapshot"] == "Zmrzlina"


@pytest.mark.parametrize("meal_id", [300, 301, 999999])
def test_sync_cizi_nebo_neexistujici_dal_none_2026_10_07(bez_pozadi, meal_id):
    """Pojistka B6: cizí / neexistující ``meal_id`` se dál neukládá."""
    s = _sync(_katalog())
    asyncio.run(s.push_meal_events([_push(meal_id)], MAJITEL))
    z = s.meal_event_repo.zalozene[0]
    assert z["meal_id"] is None
    assert z["meal_name_snapshot"] == "Unknown"


def test_sync_aktivni_polozka_beze_zmeny_2026_10_07(bez_pozadi):
    s = _sync(_katalog())
    asyncio.run(s.push_meal_events([_push(200)], MAJITEL))
    z = s.meal_event_repo.zalozene[0]
    assert (z["meal_id"], z["meal_name_snapshot"]) == (200, "Rohlík")


# ── update (PATCH) ───────────────────────────────────────────────────────────

def test_update_se_smazanou_polozkou_nepada_2026_10_07(bez_pozadi, monkeypatch):
    """Úprava záznamu s odkazem na smazanou položku nikdy 404 nedávala
    (``get_or_404`` hledá ZÁZNAM, katalog se čte jen pro snímek výživy) —
    pojistka, že to tak zůstane. Úprava se tímto bodem neměnila."""
    s = _sluzba(_katalog())
    stary = SimpleNamespace(
        id=5, meal_id=110, timestamp=_ts(), portion_value=1.0,
        portion_unit="porce", nutrition_source=None,
    )

    async def _get(event_id, user_id):
        return stary

    async def _upd(ev, **f):
        for k, v in f.items():
            setattr(ev, k, v)
        return ev

    s.repo.get_by_id = _get
    s.repo.update = _upd
    monkeypatch.setattr(mes, "prestav_po_zmene_jidla", _nic)
    ev = asyncio.run(s.update(5, MealEventUpdate(portion_value=2.0), MAJITEL))
    assert ev.portion_value == 2.0 and ev.meal_id == 110


# ── skutečné dotazy MealRepository (sémantika falešných repozitářů) ─────────

class _ZachytDb:
    def __init__(self):
        self.sql: list[str] = []

    async def execute(self, stmt):
        self.sql.append(str(stmt.compile(compile_kwargs={"literal_binds": True})))

        class _R:
            def scalar_one_or_none(self):
                return None

            def scalars(self):
                return SimpleNamespace(all=lambda: [], __iter__=lambda s: iter([]))

            def scalar_one(self):
                return 0

        return _R()


def _sql(metoda, *args):
    db = _ZachytDb()
    try:
        asyncio.run(getattr(MealRepository(db), metoda)(*args))
    except Exception:  # noqa: BLE001 — zajímá nás jen první dotaz
        pass
    assert db.sql, metoda
    # jen podmínka WHERE — `is_active` je i v seznamu sloupců SELECT
    assert "WHERE" in db.sql[0], db.sql[0]
    return db.sql[0].split("WHERE", 1)[1]


def test_any_state_hlida_vlastnika_bez_is_active_2026_10_07():
    sql = _sql("get_by_id_any_state", 110, MAJITEL)
    assert "meals.user_id = 1" in sql
    assert "meals.id = 110" in sql
    assert "is_active" not in sql


def test_get_by_id_dal_jen_aktivni_2026_10_07():
    assert "is_active" in _sql("get_by_id", 110, MAJITEL)


@pytest.mark.parametrize("metoda,args", [
    ("list_active", (MAJITEL,)),
    ("search", ("zmrz", MAJITEL)),
    ("get_favorites", (MAJITEL,)),
    ("list_all_active", (MAJITEL,)),
])
def test_katalog_smazanou_polozku_nenabizi_2026_10_07(metoda, args):
    """Pojistka: katalog / hledání / oblíbené / export dál jen aktivní ⇒
    přijatý záznam smazanou položku v appce „neoživí"."""
    assert "is_active" in _sql(metoda, *args)


def test_nedavna_a_statistiky_jen_aktivni_2026_10_07():
    """/recent (z posledních záznamů jídel!) a /stats filtrují ``is_active``
    ⇒ nový záznam se smazanou Zmrzlinou ji do „Nedávných" nevrátí."""
    zdroj = inspect.getsource(MealRepository.get_recent)
    assert "Meal.is_active.is_(True)" in zdroj
    assert "Meal.is_active == True" in inspect.getsource(meals_router.meal_stats)


def test_any_state_jen_v_zapisu_zaznamu_2026_10_07():
    """Pojistka: v ``MealEventService`` se ``get_by_id_any_state`` používá
    JEN v ``create`` (zápis historie), úprava čte katalog dál přes
    ``get_by_id``."""
    assert "get_by_id_any_state" in inspect.getsource(mes.MealEventService.create)
    assert "get_by_id_any_state" not in inspect.getsource(
        mes.MealEventService._nutrition_after_update)
