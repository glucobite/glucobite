"""PO ZMĚNĚ PORCE SE APPKA ZNOVU ZEPTÁ — kontext porce na GET endpointu.

Rozhodnutí majitele 16. 9. 2026: když uživatel po zadání jídla změní porci,
appka se má serveru ZNOVU ZEPTAT na doporučenou druhou (pizza) dávku a číslo
nahradit — místo aby ho jen zahodila.

⛔ MATEMATIKA SE NEMĚNÍ. Tenhle soubor hlídá přesně to: že
``GET /meals/{id}/delayed-absorption?portions=…`` vede na TÝŽ výpočet, jaký
dělá ``/bolus-calculator/suggest`` — tutéž ``_resolve_portion_multiplier``
a tutéž katalogovou referenci. ⛔ Žádný nový vzorec, žádná druhá cesta k číslu.

CO SE HLÍDÁ
-----------
  A. bez ``portions`` = chování PŘESNĚ jako dřív (``unscaled_no_portion_context``)
  B. s ``portions`` = ``scaled_to_portion`` — a jen tenhle stav smí mobil přijmout
  C. FAIL-CLOSED: když násobitel nejde bezpečně určit, vrací se ``(None, None)``
     a ⛔ NIKDY samotná reference (to by vypadalo jako „přepočteno")
  D. ⛔ shoda s kalkulačkou: násobitel je BITOVĚ tentýž, jaký dostane 1. dávka

JAK SPOUŠTĚT
------------
    cd backend && python -m pytest tests/test_pizza_requery_portion_2026_09_22.py -q

Celý soubor je čistě funkční — ⛔ bez DB a bez HTTP klienta.
"""
import inspect

import pytest

import services.meal_protocol_service as mps
from routers.meals import _second_dose_portion_context, get_meal_delayed_absorption
from services.bolus_calculator_service import (
    PORTION_MULTIPLIER_MAX,
    _resolve_portion_multiplier,
)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul reálnou DB nepotřebuje."""
    yield


#: Katalogová porce (300 g = „jedna porce" v katalogu).
CAT = 300.0


class _Meal:
    """Minimální náhrada řádku ``meals`` — jen pole, která helper čte."""

    def __init__(self, value=CAT, unit="g"):
        self.default_portion_value = value
        self.default_portion_unit = unit


# ─── A. bez `portions` = beze změny ─────────────────────────────────────────


def test_bez_portions_je_kontext_prazdny():
    """Detail jídla / katalog se neptají na porci → chování jako dřív."""
    assert _second_dose_portion_context(_Meal(), None) == (None, None)


def test_bez_kontextu_zustava_puvodni_prumer():
    out = mps._normalize_second_dose(
        second_doses=[2.0, 4.0],
        second_dose_portions=[CAT, CAT],
        catalog_portion_value=None,
        portion_multiplier=None,
    )
    assert out["avg_second_dose"] == 3.0
    assert out["second_dose_basis"] == "unscaled_no_portion_context"


# ─── B. s `portions` = přepočteno na porci ──────────────────────────────────


def test_dvojnasobna_porce_da_dvojnasobny_nasobitel():
    multiplier, catalog = _second_dose_portion_context(_Meal(), 2 * CAT)
    assert multiplier == pytest.approx(2.0)
    assert catalog == CAT


def test_kontext_z_endpointu_vede_na_scaled_to_portion():
    """⭐ Jediný stav, který mobil smí přijmout jako číslo PRO TUHLE porci."""
    multiplier, catalog = _second_dose_portion_context(_Meal(), 2 * CAT)
    out = mps._normalize_second_dose(
        second_doses=[2.0, 4.0],
        second_dose_portions=[CAT, CAT],
        catalog_portion_value=catalog,
        portion_multiplier=multiplier,
    )
    # 🟡 R4 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení): osobní max
    # = největší SKUTEČNĚ podaná druhá dávka (4.0 U) ⇒ vydané 6.0 U je nad ním
    # ⇒ basis `scaled_above_usual_max` (číslo beze změny, jen upozornění).
    assert out["second_dose_basis"] == "scaled_above_usual_max"
    assert out["second_dose_usual_max"] == 4.0
    assert out["avg_second_dose"] == pytest.approx(6.0)  # průměr 3.0 × 2


def test_porce_mimo_namereny_rozsah_cislo_neukaze():
    """⛔ Extrapolace se nenásobí naslepo — mobil pak zůstane bez čísla."""
    multiplier, catalog = _second_dose_portion_context(_Meal(), 5 * CAT)
    out = mps._normalize_second_dose(
        second_doses=[2.0, 4.0],
        second_dose_portions=[CAT, CAT],
        catalog_portion_value=catalog,
        portion_multiplier=multiplier,
    )
    assert out["avg_second_dose"] is None
    assert out["second_dose_basis"] == "hidden_out_of_measured_range"


# ─── C. FAIL-CLOSED ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("catalog_value", [None, 0, -1.0])
def test_bez_katalogove_porce_nevraci_nic(catalog_value):
    """⛔ Nikdy se nevrací reference bez násobitele ani 1.0 jako náhrada."""
    assert _second_dose_portion_context(_Meal(value=catalog_value), 600.0) == (
        None,
        None,
    )


def test_pomer_nad_stropem_nevraci_nic():
    over = CAT * (PORTION_MULTIPLIER_MAX + 1)
    assert _second_dose_portion_context(_Meal(), over) == (None, None)


def test_obe_slozky_jdou_vzdy_spolu():
    """Buď obojí, nebo nic — půlka kontextu by škálovala podle cizí reference."""
    for portions in (None, 600.0, CAT * 99):
        multiplier, catalog = _second_dose_portion_context(_Meal(), portions)
        assert (multiplier is None) == (catalog is None)


# ─── C2. endpoint kontext SKUTEČNĚ propouští ────────────────────────────────


class _User:
    id = 7


class _Service:
    """Fake ``MealService`` — vrací jídlo, nic neukládá."""

    def __init__(self, meal):
        self._meal = meal

    async def get_or_404(self, meal_id, user_id):
        return self._meal


def _spy_detect(monkeypatch):
    """Zachytí, s čím endpoint zavolal serverový výpočet."""
    seen = {}

    async def _fake(db, user_id, meal_id, *, portion_multiplier=None,
                    catalog_portion_value=None):
        seen["portion_multiplier"] = portion_multiplier
        seen["catalog_portion_value"] = catalog_portion_value
        return {"detected": False}

    monkeypatch.setattr(mps, "detect_delayed_absorption", _fake)
    return seen


def test_endpoint_ma_volitelny_parametr_portions():
    """⛔ Žádný nový endpoint — jen volitelný parametr na tom stávajícím."""
    param = inspect.signature(get_meal_delayed_absorption).parameters["portions"]
    assert param.default.default is None, "bez `portions` se chová jako dřív"


@pytest.mark.asyncio
async def test_endpoint_predava_kontext_porce(monkeypatch):
    seen = _spy_detect(monkeypatch)
    await get_meal_delayed_absorption(
        meal_id=1, portions=2 * CAT, db=None, current_user=_User(),
        service=_Service(_Meal()),
    )
    assert seen["portion_multiplier"] == pytest.approx(2.0)
    assert seen["catalog_portion_value"] == CAT


@pytest.mark.asyncio
async def test_endpoint_bez_portions_nic_nepredava(monkeypatch):
    """⛔ REGRESE: detail jídla (food_detail_page) se ptá BEZ porce."""
    seen = _spy_detect(monkeypatch)
    await get_meal_delayed_absorption(
        meal_id=1, portions=None, db=None, current_user=_User(),
        service=_Service(_Meal()),
    )
    assert seen["portion_multiplier"] is None
    assert seen["catalog_portion_value"] is None


# ─── D. ⛔ shoda s kalkulačkou (žádná druhá matematika) ──────────────────────


@pytest.mark.parametrize("portions", [CAT / 2, CAT, 1.5 * CAT, 2 * CAT])
def test_nasobitel_je_tentyz_jako_u_prvni_davky(portions):
    """⛔ Kdyby se to tu počítalo vlastním vzorcem, dvě místa by o téže porci
    tvrdila každé něco jiného. Hlídá se identita, ne podobnost."""
    multiplier, catalog = _second_dose_portion_context(_Meal(), portions)
    expected, _basis = _resolve_portion_multiplier(
        portions=portions,
        portion_unit=None,
        catalog_portion_unit="g",
        catalog_portion_value=CAT,
    )
    assert multiplier == expected
    assert catalog == CAT
