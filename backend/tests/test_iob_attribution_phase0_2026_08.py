"""ATRIBUCE IOB — FÁZE 0 (2026-08-26): POUZE ZOBRAZENÍ, dávka BEZE ZMĚNY.

CO SE TU DĚJE
-------------
`docs/DESIGN-IOB-COB-atribuce-davkovac-2026-07-25.md` §7 rozděluje práci na
fáze. **Fáze 0 = komunikace: ukázat uživateli, že část aktivního IOB už kryje
předchozí jídlo — a NESAHNOUT na matematiku.** Doporučená dávka se dál počítá
odečtem CELÉHO `current_iob` (`iob_adj = -round(current_iob, 1)`).

⛔⛔ PROČ TO MUSÍ HLÍDAT TEST
Bolusová kalkulačka je klinické jádro projektu. „Jen jsem
přidal informativní pole" je přesně ta věta, po které se tiše pohne dávka.
Testy níž proto neověřují jen tvar odpovědi, ale **že se doporučená dávka
NEZMĚNÍ ani o setinu, ať atribuce vrátí cokoli — včetně výjimky.**

Golden sada `tests/test_bolus_golden.py` musí projít BEZE ZMĚNY; kdyby ji
kvůli téhle změně někdo musel upravovat, je to důkaz porušení pravidla.

Bez PostgreSQL:
    cd backend && python -m pytest tests/test_iob_attribution_phase0_2026_08.py -q --noconftest
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
# V2c-B (25. 9. 2026, K5-2): vypočtený ISF (isf_service.odhad_isf) mimo FakeDb — autouse.
from tests.test_bolus_golden import bez_vypocteneho_isf  # noqa: E402,F401


# ── override: golden-style harness bez PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    yield


class FakeResult:
    def __init__(self, *, scalars_all=None, scalar=None, fetchone=None):
        self._scalars_all = scalars_all if scalars_all is not None else []
        self._scalar = scalar
        self._fetchone = fetchone

    def scalars(self):
        return SimpleNamespace(all=lambda: list(self._scalars_all))

    def scalar(self):
        return self._scalar

    def fetchone(self):
        return self._fetchone


class FakeDb:
    def __init__(self, results):
        self._results = list(results)
        self.added = []
        self.committed = False

    async def execute(self, *args, **kwargs):
        if not self._results:
            raise AssertionError("suggest_dose provedl vic db.execute() nez test cekal")
        return self._results.pop(0)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def flush(self):
        pass

    async def refresh(self, obj):
        if getattr(obj, "id", None) is None:
            obj.id = 999

    @property
    def remaining(self) -> int:
        return len(self._results)


def _proto(amount: float):
    return SimpleNamespace(actions=[{"type": "bolus", "amount": amount,
                                     "linked_to": "this_meal"}])


def _profile_row():
    return SimpleNamespace(target_low=4.0, target_high=8.0,
                           target_postmeal=6.0, isf_manual=2.0)


async def _no_pizza(db, user_id, meal_id, **kwargs):
    # `**kwargs` od 2026-09-02 — viz `_no_pizza` v tests/test_bolus_golden.py.
    return {"detected": False}


def _server_iob(value: float):
    async def _inner(db, user_id):
        return value
    return _inner


def _fresh_cgm_ts():
    return datetime.now(timezone.utc) - timedelta(minutes=2)


def _db(*, with_probe: bool):
    """Stejná sekvence jako GOLDEN #1 v test_bolus_golden.py.

    `with_probe=False` = `_compute_matched_iob_with_detail` je monkeypatchnutá,
    takže probe dotaz na matched IOB neproběhne.
    """
    results = [
        FakeResult(scalar=0),                       # mixed insulin guard
        FakeResult(scalars_all=[_proto(6.0)] * 5),  # 5 uspesnych protokolu
        FakeResult(fetchone=_profile_row()),        # ISF 2.0, cil 6.0
    ]
    if with_probe:
        results.append(FakeResult(scalar=0))        # matched IOB probe
    results += [
        FakeResult(scalars_all=[]),                 # TDD → None
        FakeResult(scalar=0),                       # G10 stacking
        FakeResult(scalars_all=[]),                 # historie protokolu
    ]
    return FakeDb(results)


async def _suggest(db):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


#: Klíče, které se MEZI variantami LEGITIMNĚ liší (to je celý smysl změny).
#: Cokoli jiného se musí shodovat bit po bitu.
_ATTRIBUTION_KEYS = {"iob_breakdown"}
_ATTRIBUTION_BREAKDOWN_KEYS = {"iob_matched", "iob_free"}


def _dose_fingerprint(r: dict) -> dict:
    """Vše, co má vliv na to, KOLIK si pacient píchne — bez atribučních polí."""
    out = {k: v for k, v in r.items() if k not in _ATTRIBUTION_KEYS}
    out["breakdown"] = {k: v for k, v in r["breakdown"].items()
                        if k not in _ATTRIBUTION_BREAKDOWN_KEYS}
    return out


# ═════════════════════════════════════════════════════════════════════════════
# ⛔ ŽELEZNÉ PRAVIDLO: dávka je BIT-IDENTICKÁ bez ohledu na atribuci
# ═════════════════════════════════════════════════════════════════════════════

async def test_dose_is_bit_identical_whatever_attribution_returns(monkeypatch):
    """Tři světy, jedna dávka.

      A) atribuce jako v provozu (nic není připsané jídlu)
      B) atribuce tvrdí, že jídlu patří 99 U (nesmysl schválně)
      C) atribuce spadne na výjimku

    Ve všech třech případech musí `suggested_dose` a celý zbytek odpovědi
    (mimo informativní atribuční pole) vyjít IDENTICKY. Kdyby se meal-IOB
    kdykoli dostalo do výpočtu, varianta B se rozejde.
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    r_a = await _suggest(_db(with_probe=True))

    async def _huge(db, user_id):
        return 99.0, [{"dose_amount_u": 99.0, "remaining_u": 99.0,
                       "timestamp": _fresh_cgm_ts().isoformat(),
                       "minutes_ago": 2}]
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _huge)
    r_b = await _suggest(_db(with_probe=False))

    async def _boom(db, user_id):
        raise RuntimeError("atribuce se rozbila")
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _boom)
    r_c = await _suggest(_db(with_probe=False))

    # Referenční číslo celé kalkulačky (shodné s GOLDEN #1):
    # jídlo 6.0 + korekce (8.0−6.0)/2.0 = +1.0 − IOB 1.5 = 5.5 U
    assert r_a["suggested_dose"] == 5.5
    assert r_a["breakdown"]["iob_adjustment"] == -1.5

    assert _dose_fingerprint(r_a) == _dose_fingerprint(r_b), (
        "meal-IOB pohnulo dávkou → PORUŠENÍ Fáze 0 (změna klinického "
        "jádra). Zastavit a řešit s lékařkou, ne opravovat test.")
    assert _dose_fingerprint(r_a) == _dose_fingerprint(r_c), (
        "selhání atribuce změnilo dávku → chybí fail-safe")


async def test_attribution_failure_does_not_crash_the_calculator(monkeypatch):
    """FAIL-SAFE: chyba v atribuci NESMÍ shodit výpočet dávky.

    Kalkulačka musí odpovědět jako dnes a `iob_breakdown` musí být `None`
    (= „nevím", ne vymyšlená nula).
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    async def _boom(db, user_id):
        raise RuntimeError("DB timeout uprostred atribuce")
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _boom)

    r = await _suggest(_db(with_probe=False))
    assert r["suggested_dose"] == 5.5
    assert r["iob_breakdown"] is None
    # konzervativní zobrazení: nic není připsáno jídlu = dnešní chování
    assert r["breakdown"]["iob_matched"] == 0.0
    assert r["breakdown"]["iob_free"] == 1.5


# ═════════════════════════════════════════════════════════════════════════════
# Tvar a smysl informativního rozpadu
# ═════════════════════════════════════════════════════════════════════════════

async def test_iob_breakdown_shape_and_arithmetic(monkeypatch):
    """`total = meal_attributed + correction` a rozpad nese i per-dávku detail
    (z něj mobil poskládá text „X U kryje jídlo z HH:MM")."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    _ts = (datetime.now(timezone.utc) - timedelta(minutes=95)).isoformat()

    async def _attr(db, user_id):
        return 0.9, [{"dose_amount_u": 6.0, "remaining_u": 0.9,
                      "timestamp": _ts, "minutes_ago": 95}]
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _attr)

    r = await _suggest(_db(with_probe=False))
    b = r["iob_breakdown"]
    assert b is not None
    assert b["total"] == 1.5
    assert b["meal_attributed"] == 0.9
    assert b["correction"] == 0.6
    assert round(b["meal_attributed"] + b["correction"], 2) == b["total"]
    assert b["informational_only"] is True
    assert b["phase"] == 0
    assert b["meal_doses"] == [{"dose_amount_u": 6.0, "remaining_u": 0.9,
                                "timestamp": _ts, "minutes_ago": 95}]
    # ⛔ a dávka je pořád ta stejná
    assert r["suggested_dose"] == 5.5
    assert r["breakdown"]["iob_adjustment"] == -1.5


def test_build_iob_breakdown_is_pure_and_failsafe():
    """Čistá funkce — jde testovat bez DB, což je přesně důvod, proč existuje."""
    ok = bcs.build_iob_breakdown(
        current_iob=3.0, matched_iob=2.0, free_iob=1.0, meal_doses=[])
    assert ok["total"] == 3.0 and ok["meal_attributed"] == 2.0
    assert ok["correction"] == 1.0 and ok["meal_doses"] == []

    # None = „atribuci se nepodařilo spočítat" → klient nemá co zobrazit.
    assert bcs.build_iob_breakdown(
        current_iob=3.0, matched_iob=2.0, free_iob=1.0, meal_doses=None) is None
    assert bcs.build_iob_breakdown(
        current_iob=3.0, matched_iob=None, free_iob=None, meal_doses=[]) is None


def test_empty_list_is_not_the_same_as_none():
    """`[]` = „nic není připsané jídlu" (legitimní odpověď, typický stav).
    `None` = „nevíme". Mobil na to reaguje jinak, nesmí se to slít."""
    assert bcs.build_iob_breakdown(
        current_iob=1.0, matched_iob=0.0, free_iob=1.0, meal_doses=[]) is not None


# ═════════════════════════════════════════════════════════════════════════════
# Refaktor `_compute_matched_iob` nesmí změnit vracenou hodnotu
# ═════════════════════════════════════════════════════════════════════════════

async def test_matched_iob_wrapper_returns_only_the_float(monkeypatch):
    """`_compute_matched_iob` je nově tenký wrapper — kontrakt (float) drží."""
    async def _attr(db, user_id):
        return 1.23, [{"dose_amount_u": 5.0, "remaining_u": 1.23,
                       "timestamp": "x", "minutes_ago": 10}]
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _attr)
    assert await bcs._compute_matched_iob(None, 1) == 1.23


async def test_no_linked_doses_returns_zero_and_empty_detail():
    """Nejčastější reálný stav (žádná dávka nenavázaná na jídlo): jeden probe
    dotaz, konec. Chování i počet dotazů beze změny proti stavu před Fází 0."""
    db = FakeDb([FakeResult(scalar=0)])
    total, detail = await bcs._compute_matched_iob_with_detail(db, 1)
    assert (total, detail) == (0.0, [])
    assert db.remaining == 0
