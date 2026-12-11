"""⭐ U2-1 C (7. 10. 2026): appka musí říct, PROČ se dávka „Z historie" nenabízí.

Dnes (HEAD před U2-1) odpověď ``/suggest`` neříká, kolik protokolů jídla
čeká na vyhodnocení / nelze posoudit / je neúspěšných / se sdíleným bolusem /
bez vlastní dávky — appka tak umí jen „jen N podání" bez důvodu (DK11).
Modul ``services.historie_nabidky`` ani pole ``historie_nabidka`` na HEAD
neexistují ⇒ tahle sada dnes padá (ImportError / KeyError) a po opravě projde.

Pojistky: pole je ADITIVNÍ (ostatní pole odpovědi i návrh dávky bit po bitu
stejné jako bez něj — stejný scénář jako golden „300 g čokolády"), počítá se
AŽ PO návrhu, jen čtením, a výpočet dávky ani zmrazené měření ho nečtou.
"""
from __future__ import annotations

import asyncio
import copy
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import routers.bolus_calculator as bc_router
import services.meal_protocol_service as mps
from routers.bolus_calculator import SuggestRequest
from services import bolus_calculator_service as bcs
from services import historie_nabidky as hn

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    bez_vypocteneho_isf,  # noqa: F401 — autouse
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _server_iob,
)

BACKEND = Path(__file__).resolve().parents[1]


def _p(*, evaluated=True, success=True, shared=False, vlastni=True):
    akce = [{"type": "bolus", "amount": 4.0,
             "linked_to": "this_meal" if vlastni else "other_meal"}]
    return SimpleNamespace(outcome_evaluated=evaluated, success=success,
                           shared_bolus=shared, actions=akce)


# ── čisté funkce: škatulky ──────────────────────────────────────────────────

def test_pocty_podle_stavu_2026_10_07():
    protokoly = [
        _p(evaluated=False, success=None),      # čeká na vyhodnocení
        _p(evaluated=False, success=True),      # čeká (success bez vyhodnocení)
        _p(success=None),                       # nelze posoudit (mezera CGM)
        _p(success=False),                      # neúspěch
        _p(shared=True),                        # sdílený bolus
        _p(vlastni=False),                      # bez vlastní dávky
        _p(), _p(),                             # 2 použitelná podání
    ]
    assert hn.roztrid_protokoly(protokoly) == {
        "celkem": 8,
        "ceka_na_vyhodnoceni": 2,
        "nelze_posoudit": 1,
        "neuspech": 1,
        "uspech": 4,
        "sdileny_bolus": 1,
        "bez_vlastni_davky": 1,
        "pouzitelna": 2,
    }


def test_bez_vlastni_davky_stejne_pravidlo_jako_navrh_2026_10_07():
    """„Vlastní dávka" = přesně `davky_k_jidlu` (jen `this_meal`) — staré
    akce bez značky se nepočítají ani tady, ani v návrhu."""
    bez_znacky = SimpleNamespace(outcome_evaluated=True, success=True,
                                 shared_bolus=False,
                                 actions=[{"type": "bolus", "amount": 3.0}])
    assert mps.davky_k_jidlu(bez_znacky) == []
    assert hn.roztrid_protokoly([bez_znacky])["bez_vlastni_davky"] == 1


def test_sestav_pole_jen_2_z_3_a_jina_skupina_2026_10_07():
    pocty = hn.roztrid_protokoly([_p(), _p(), _p(), _p(success=None)])
    pole = hn.sestav_pole(pocty, meal_id=7, zapocteno=2, min_podani=3)
    assert pole["pouzitelna"] == 3
    assert pole["zapocteno"] == 2
    assert pole["jina_skupina_iob"] == 1      # 3 použitelná, návrh vzal 2
    assert pole["nabizi_se"] is False
    assert pole["min_podani"] == 3
    assert pole["meal_id_chybi"] is False
    assert pole["nelze_posoudit"] == 1


def test_sestav_pole_bez_meal_id_2026_10_07():
    pole = hn.sestav_pole(None, meal_id=0, zapocteno=0, min_podani=3)
    assert pole["meal_id_chybi"] is True
    assert pole["celkem"] == 0
    assert pole["nabizi_se"] is False


def test_zapocteno_jen_kdyz_se_historie_vyhodnocovala_2026_10_07():
    # plná odpověď (i s midi_suggestion None)
    assert hn.zapocteno_v_navrhu({"midi_count": 2, "midi_suggestion": None}) == 2
    # krátká G7 odpověď (bez sacharidů, málo historie)
    assert hn.zapocteno_v_navrhu({
        "midi_count": 1,
        "breakdown": {"guardrails_applied": ["G7_insufficient_data"]}}) == 1
    # krátká odpověď z jiného důvodu (porce / smíšený inzulin) ⇒ nevíme
    assert hn.zapocteno_v_navrhu({
        "midi_count": 0,
        "breakdown": {"guardrails_applied": ["G_portion_unresolved"]}}) is None
    pole = hn.sestav_pole(hn.roztrid_protokoly([_p()] * 4), meal_id=7,
                          zapocteno=None, min_podani=3)
    assert pole["zapocteno"] is None and pole["jina_skupina_iob"] is None
    assert pole["nabizi_se"] is None


# ── router: aditivní pole, návrh beze změny ─────────────────────────────────

class _VysledekRadky(FakeResult):
    def __init__(self, radky):
        super().__init__()
        self._radky = radky

    def all(self):
        return list(self._radky)


def _golden_db(extra=None):
    """Scénář golden `test_router_returns_a_dose_for_300_g_of_chocolate…`."""
    vysledky = [
        FakeResult(scalar_one_or_none=None),           # router: profil
        FakeResult(fetchone=SimpleNamespace(           # router: katalog jídla
            default_portion_unit="g", default_portion_value=300.0,
            carbs_grams=159.0)),
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # MIDI historie
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                          # matched IOB
        FakeResult(scalars_all=[]),                    # TDD
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolů
        FakeResult(scalar=10.0),                       # ICR 10
    ]
    # router po návrhu: UPDATE pen_dose_u (B6, „Na pero" 16 U)
    vysledky.append(FakeResult())
    if extra is not None:
        vysledky.append(extra)
    return FakeDb(vysledky)


async def _zavolej(db):
    return await bc_router.suggest(
        body=SuggestRequest(
            meal_id=7, portions=300.0, portion_unit="g", carbs_grams=159.0,
            current_cgm=6.0, current_iob=0.0,
            current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        ),
        request=SimpleNamespace(headers={}),
        db=db,
        current_user=SimpleNamespace(id=1),
    )


def _bez_casu(out):
    out = copy.deepcopy(out)
    for k in ("generated_at", "expires_at", "historie_nabidka"):
        out.pop(k, None)
    return json.dumps(out, sort_keys=True, default=str)


async def test_router_pridava_pole_a_navrh_beze_zmeny_2026_10_07(monkeypatch):
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))

    async def _bez_upozorneni(*a, **k):
        return []

    monkeypatch.setattr(bc_router.upozorneni_korekce, "upozorneni_pro_navrh",
                        _bez_upozorneni)

    radky = [_p(), _p(), _p(evaluated=False, success=None), _p(success=None),
             _p(shared=True), _p(vlastni=False), _p(success=False)]
    db = _golden_db(_VysledekRadky(radky))
    out = await _zavolej(db)
    # 🔒 návrh dávky přesně jako golden (159 g ÷ ICR 10)
    assert out["suggested_dose"] == 15.9
    assert out["primary_source"] == "icr"
    assert out["midi_count"] == 0
    assert db.remaining == 0
    pole = out["historie_nabidka"]
    assert pole == {
        "min_podani": 3, "meal_id_chybi": False, "celkem": 7,
        "ceka_na_vyhodnoceni": 1, "nelze_posoudit": 1, "neuspech": 1,
        "uspech": 4, "sdileny_bolus": 1, "bez_vlastni_davky": 1,
        "pouzitelna": 2, "zapocteno": 0, "jina_skupina_iob": 2,
        "nabizi_se": False,
    }
    # jen SELECT nad meal_protocols tohoto uživatele a jídla, nejnovější kopie
    sql = db.statements[-1].compile()
    text = str(sql)
    assert text.lstrip().upper().startswith("SELECT")
    assert "meal_protocols" in text and "EXISTS" in text.upper()
    assert 1 in sql.params.values() and 7 in sql.params.values()

    # 🔒 pojistka proti HEAD: bez nového kroku (selže / chybí) je zbytek
    # odpovědi bajt po bajtu stejný
    async def _boom(*a, **k):
        raise RuntimeError("bez pole")

    monkeypatch.setattr(hn, "historie_nabidka", _boom)
    db2 = _golden_db()
    out2 = await _zavolej(db2)
    assert out2["historie_nabidka"] is None
    assert db2.remaining == 0
    assert _bez_casu(out) == _bez_casu(out2)


def test_router_chyba_pole_neshodi_navrh_2026_10_07(monkeypatch):
    async def _fake_suggest(**kw):
        return {"suggested_dose": 4.2, "midi_count": 1, "midi_suggestion": None,
                "breakdown": {"guardrails_applied": []}}

    async def _fake_upoz(*a, **k):
        return []

    monkeypatch.setattr(bc_router.bolus_calculator_service, "suggest_dose", _fake_suggest)
    monkeypatch.setattr(bc_router.upozorneni_korekce, "upozorneni_pro_navrh", _fake_upoz)

    class _DbProfil:
        def __init__(self):
            self.n = 0
            self.rollbacky = 0

        async def rollback(self):
            self.rollbacky += 1

        async def execute(self, q):
            self.n += 1
            if self.n == 1:   # router: profil
                return SimpleNamespace(scalar_one_or_none=lambda: None)
            if self.n == 2:   # router: katalog jídla
                # U12 / K-U12-1: jídlo NALEZENO — od 1.41.0 router u
                # nenalezeného jídla pošle meal_id 0 a `historie_nabidka`
                # by DB vůbec nečetla ⇒ test by chybu pole nezkoušel.
                return SimpleNamespace(fetchone=lambda: SimpleNamespace(
                    default_portion_unit=None, default_portion_value=None,
                    carbs_grams=None))
            raise RuntimeError("DB spadla")

    db = _DbProfil()
    out = asyncio.run(bc_router.suggest(
        body=SuggestRequest(meal_id=5, current_cgm=8.0),
        request=SimpleNamespace(headers={}), db=db,
        current_user=SimpleNamespace(id=3)))
    assert out["suggested_dose"] == 4.2
    assert out["historie_nabidka"] is None
    assert db.rollbacky == 1


def test_pole_az_po_navrhu_v_routeru_2026_10_07():
    src = inspect.getsource(bc_router.suggest)
    i_navrh = src.index("bolus_calculator_service.suggest_dose(")
    i_pole = src.index("historie_nabidky.historie_nabidka(")
    assert i_navrh < i_pole
    assert 'result["historie_nabidka"] = None' in src


# ── grep: výpočet dávky ani zmrazené měření pole nečtou ─────────────────────

@pytest.mark.parametrize("soubor", [
    "services/bolus_calculator_service.py",
    "services/meal_protocol_service.py",
    "services/meal_protocol_rebuild.py",
    "services/historie_rozpad.py",
    "tasks/meal_protocol_rebuild_monitor.py",
    "tasks/outcome_monitor.py",
])
def test_vypocet_ani_mereni_pole_necte_2026_10_07(soubor):
    cesta = BACKEND / soubor
    if not cesta.exists():
        pytest.skip(f"{soubor} v repu není")
    text = cesta.read_text(encoding="utf-8")
    assert "historie_nabidka" not in text
    assert "historie_nabidky" not in text


def test_modul_jen_cte_2026_10_07():
    src = (BACKEND / "services" / "historie_nabidky.py").read_text(encoding="utf-8")
    for zakazane in ("db.add(", "db.commit(", "db.flush(", "update(", "insert(",
                     "delete(", ".success =", "outcome_evaluated ="):
        assert zakazane not in src, zakazane
