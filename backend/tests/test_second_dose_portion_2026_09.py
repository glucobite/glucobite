"""DRUHÁ (pizza) DÁVKA ŠKÁLUJE S PORCÍ — 2026-09-02.

⭐⭐ POZOR PŘI REVIZI: tenhle soubor hlídá ZMĚNU VÝPOČTU DRUHÉ DÁVKY.
   Změna proběhla na **výslovný pokyn majitele** (2. 9. 2026), který pro tenhle
   jeden výpočet zrušil trvalé pravidlo „⛔ nesahat na matematiku bolusu".
   ⛔ **Pravidlo platí dál** pro první dávku, IOB, prahy i alarmy — a tenhle
   soubor to taky testuje (sekce D).

CO BYLO ŠPATNĚ
--------------
``avg_second_dose`` byl prostý aritmetický průměr naměřených druhých bolusů
v U — ⛔ bez normalizace na porci a ⛔ bez násobení zadanou porcí. PRVNÍ dávka
obojí dělá (``_normalize_first_doses`` + ``portion_multiplier``). ⇒ dvojnásobná
porce = dvojnásobná první dávka, ale STEJNÁ druhá. Majitel to nahlásil
z reálného provozu: „když se upraví porce, pizza efekt dávka zůstává stejná,
to ale není reálně pravda."

CO TENHLE SOUBOR HLÍDÁ
----------------------
  A. dvojnásobná porce → dvojnásobná druhá dávka (a shoda s postupem 1. dávky)
  B. porce mimo naměřený rozsah → ⛔ číslo se NEUKÁŽE (+ stropy, fail-safe)
  C. chybí referenční veličina → ⛔ NENORMALIZUJE se a ŘEKNE se to
     (⛔ nikdy se potichu nedosadí 1.0 — na rozdíl od první dávky, kde je ten
     předpoklad vědomý, dokumentovaný a zpětně kompatibilní)
  D. ⛔ REGRESE: PRVNÍ dávka se nezměnila ani o setinu a pizza do ní nevstupuje

JAK SPOUŠTĚT
------------
    cd backend && python -m pytest tests/test_second_dose_portion_2026_09.py -q

Sekce A–C jsou čistě funkční (bez DB). Sekce D používá FakeDb z golden sady.
"""
import statistics as pystats

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from services import delayed_absorption as da
from tests.test_bolus_golden import (
    FakeDb,
    bez_vypocteneho_isf,  # noqa: F401 — V2c-B/K5-2: autouse, vypočtený ISF mimo FakeDb
    FakeResult,
    _fresh_cgm_ts,
    _profile_row,
    _proto,
    _server_iob,
)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul reálnou DB nepotřebuje."""
    yield


#: Katalogová porce použitá napříč testy (300 g = „jedna porce" v katalogu).
CAT = 300.0


def _norm(doses, portions, *, catalog=CAT, multiplier=None):
    return mps._normalize_second_dose(
        second_doses=doses,
        second_dose_portions=portions,
        catalog_portion_value=catalog,
        portion_multiplier=multiplier,
    )


# ═══════════════════════════════════════════════════════════════════════════
# A. DVOJNÁSOBNÁ PORCE → DVOJNÁSOBNÁ DRUHÁ DÁVKA
# ═══════════════════════════════════════════════════════════════════════════

def test_double_portion_doubles_second_dose():
    """⭐ JÁDRO ZMĚNY. Tři protokoly po 2 U při jedné katalogové porci."""
    doses, portions = [2.0, 2.0, 2.0], [CAT, CAT, CAT]

    assert _norm(doses, portions, multiplier=0.5)["avg_second_dose"] == 1.0
    assert _norm(doses, portions, multiplier=1.0)["avg_second_dose"] == 2.0
    assert _norm(doses, portions, multiplier=2.0)["avg_second_dose"] == 4.0

    r = _norm(doses, portions, multiplier=2.0)
    # 🟡 R4 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení): osobní max
    # = největší SKUTEČNĚ podaná druhá dávka (2.0 U) ⇒ vydané 4.0 U je nad ním
    # ⇒ basis `scaled_above_usual_max` (číslo beze změny, jen upozornění).
    assert r["second_dose_basis"] == "scaled_above_usual_max"
    assert r["second_dose_portion_multiplier"] == 2.0
    assert r["second_dose_sample_count"] == 3


def test_history_is_normalized_to_catalog_portion():
    """Historie z RŮZNĚ velkých porcí se nejdřív srovná na katalogovou porci.

    2 U při 150 g a 4 U při 300 g je TÁŽ dávka na porci (4 U). Dosavadní
    aritmetický průměr by dal 3.0 U — a to je právě ta chyba.
    """
    r = _norm([2.0, 4.0], [150.0, CAT], multiplier=1.0)
    assert r["avg_second_dose_per_portion"] == 4.0
    assert r["avg_second_dose"] == 4.0
    assert r["second_dose_measured_portion_range"] == [0.5, 1.0]
    assert pystats.mean([2.0, 4.0]) == 3.0, "kontrola: dřív by vyšlo 3.0"


@pytest.mark.parametrize("multiplier", [0.5, 1.0, 1.5, 2.0])
def test_second_dose_scales_exactly_like_first_dose(multiplier):
    """⭐ „Kopíruj přesně tu logiku" — ověřeno VÝSLEDKEM, ne čtením kódu.

    Na týchž vstupech musí druhá dávka vyjít stejně jako první dávka spočítaná
    kanonickou cestou kalkulačky (``_normalize_first_doses`` × násobitel).
    """
    doses, portions = [2.0, 4.0, 3.0], [150.0, CAT, CAT]

    first = round(
        pystats.mean(bcs._normalize_first_doses(doses, portions, CAT)) * multiplier, 1
    )
    second = _norm(doses, portions, multiplier=multiplier)["avg_second_dose"]
    assert second == pytest.approx(first, abs=0.051)


# ═══════════════════════════════════════════════════════════════════════════
# B. PORCE MIMO NAMĚŘENÝ ROZSAH → ⛔ ČÍSLO SE NEUKÁŽE
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("multiplier,shown", [
    (0.49, False),   # pod min/2
    (0.5, True),     # přesně na hraně
    (2.0, True),     # přesně na hraně — ⭐ scénář majitele MUSÍ projít
    (2.01, False),
    (3.0, False),    # trojnásobek naměřené porce už ne
])
def test_extrapolation_gate(multiplier, shown):
    """Historie jen na 1× porci → povolený pás je [0.5, 2.0]."""
    r = _norm([2.0, 2.0], [CAT, CAT], multiplier=multiplier)
    if shown:
        assert r["avg_second_dose"] is not None
        # 🟡 R4 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
        # nad skutečně podaným maximem (2,0 U) ⇒ `scaled_above_usual_max`.
        assert r["second_dose_basis"] == (
            "scaled_above_usual_max" if r["avg_second_dose"] > 2.0
            else "scaled_to_portion")
    else:
        assert r["avg_second_dose"] is None, "⛔ radši žádné číslo než vymyšlené"
        assert r["second_dose_basis"] == "hidden_out_of_measured_range"


def test_wider_measured_range_widens_the_gate():
    """Kdo měřil 0,5–2 porce, dostane číslo až do 4 porcí. Nad tím ne."""
    doses, portions = [1.0, 4.0], [150.0, 600.0]
    assert _norm(doses, portions, multiplier=4.0)["avg_second_dose"] is not None
    assert _norm(doses, portions, multiplier=4.1)["avg_second_dose"] is None


def test_absolute_backstop_hides_the_number():
    """Poslední fail-closed vrstva. ⛔ Nic se neořezává — jen se nic neukáže.

    B2 (2. 10. 2026): strop druhé dávky 30 U (dřív 10 U) ⇒ 2 × 16 = 32 U
    (dřív 2 × 6 = 12 U > 10 U)."""
    r = _norm([16.0, 16.0], [CAT, CAT], multiplier=2.0)   # 32 U > 30 U
    assert r["avg_second_dose"] is None
    assert r["second_dose_basis"] == "hidden_above_absolute_max"


def test_tiny_dose_is_not_shown_as_zero():
    """„Doporučeno 0,0 U" je horší než ticho."""
    r = _norm([0.02], [CAT], multiplier=1.0)
    assert r["avg_second_dose"] is None
    assert r["second_dose_basis"] == "hidden_below_minimum"


# ═══════════════════════════════════════════════════════════════════════════
# C. CHYBÍ REFERENČNÍ VELIČINA → ⛔ NENORMALIZUJE SE A ŘEKNE SE TO
# ═══════════════════════════════════════════════════════════════════════════

def test_missing_protocol_portion_blocks_normalization():
    """⛔ Chybí-li porce BYŤ U JEDNOHO protokolu, nenormalizuje se vůbec.

    ⚠️ Vědomá ODCHYLKA od první dávky: ta protokol bez porce bere jako 1×
    katalogovou porci (dokumentovaný zpětně kompatibilní předpoklad). Druhá
    dávka to nedělá — „nemám z čeho" ≠ „vynásob 1.0".
    """
    r = _norm([2.0, 3.0, 4.0], [CAT, None, CAT], multiplier=2.0)
    assert r["avg_second_dose"] == 3.0, "fail-safe: DOSAVADNÍ aritmetický průměr"
    assert r["second_dose_basis"] == "unscaled_missing_protocol_portions"
    assert r["avg_second_dose_per_portion"] is None


def test_missing_catalog_portion_blocks_normalization():
    r = _norm([2.0, 4.0], [CAT, CAT], catalog=None, multiplier=2.0)
    assert r["avg_second_dose"] == 3.0
    assert r["second_dose_basis"] == "unscaled_no_catalog_portion"


@pytest.mark.parametrize("doses", [[], [2.0], [2.0, 3.0], [1.5, 2.5, 4.0], [0.0, 2.0]])
def test_without_portion_context_behaviour_is_unchanged(doses):
    """⛔ REGRESE: volající bez kontextu porce (GET detailu jídla, deklarace)
    musí dostat PŘESNĚ to, co dostával do 2. 9. 2026."""
    before = round(pystats.mean(doses), 1) if doses else None
    r = _norm(doses, [None] * len(doses), catalog=None, multiplier=None)
    assert r["avg_second_dose"] == before
    if doses:
        assert r["second_dose_basis"] == "unscaled_no_portion_context"


@pytest.mark.parametrize("multiplier", [None, 0.0, -1.0, float("inf"), float("nan")])
def test_unusable_multiplier_never_scales(multiplier):
    """Fail-closed brána porce v kalkulačce vrací `None` — nesmí se škálovat."""
    r = _norm([2.0], [CAT], multiplier=multiplier)
    assert r["avg_second_dose"] == 2.0
    assert r["second_dose_basis"] == "unscaled_no_portion_context"


def test_garbage_input_does_not_raise():
    """⛔ FAIL-SAFE: nic tady nesmí shodit `/bolus` ani detail jídla."""
    r = _norm(["x", None], [CAT, CAT], multiplier=2.0)
    assert r["avg_second_dose"] is None
    assert r["second_dose_basis"] == "unscaled_error"


def test_empty_result_shape_is_stable():
    """Klíče jsou stejné ve VŠECH větvích — UI se nemá ptát, co existuje."""
    r = _norm([], [], multiplier=2.0)
    assert set(r) == set(mps._SECOND_DOSE_EMPTY)
    assert r["avg_second_dose"] is None


def test_insufficient_data_branch_carries_the_same_keys():
    """I větev „málo dat" musí mít tvar druhé dávky (jinak by UI padalo)."""
    # B8.4 (2. 10. 2026): + osobní maximum (`second_dose_usual_max`,
    # `second_dose_above_usual_max`) — jen nové informační klíče, čísla beze
    # změny. B8 — k potvrzení majitelem.
    assert set(mps._SECOND_DOSE_EMPTY) <= {
        "avg_second_dose", "avg_second_dose_per_portion", "second_dose_basis",
        "second_dose_portion_multiplier", "second_dose_measured_portion_range",
        "second_dose_sample_count",
        "second_dose_usual_max", "second_dose_above_usual_max",
    }


# ═══════════════════════════════════════════════════════════════════════════
# D. ⛔ REGRESE: PRVNÍ DÁVKA SE NEZMĚNILA ANI O SETINU
# ═══════════════════════════════════════════════════════════════════════════

def test_first_dose_normalization_is_byte_identical():
    """⛔ ŽELEZNÉ: `_normalize_first_doses` se tímhle úkolem NESMĚLO dotknout.

    Hodnoty opsané z tests/test_bolus_golden.py sekce H2b — kdyby je někdo
    „při té příležitosti" sjednotil s druhou dávkou, spadne to tady.
    """
    assert bcs._normalize_first_doses([8.0, 4.0], [600.0, 300.0], 300.0) == [4.0, 4.0]
    assert bcs._normalize_first_doses([6.0], [None], 300.0) == [6.0]
    assert bcs._normalize_first_doses([8.0], [2.0], None) == [4.0]
    assert bcs._normalize_first_doses([None, "x"], [None, None], None) == [0.0, 0.0]


def test_portion_multiplier_resolution_is_unchanged():
    assert bcs._resolve_portion_multiplier(
        portions=300.0, portion_unit="g",
        catalog_portion_unit="g", catalog_portion_value=300.0,
    ) == (1.0, "catalog")
    assert bcs._resolve_portion_multiplier(
        portions=2.0, portion_unit=None,
        catalog_portion_unit=None, catalog_portion_value=None,
    ) == (2.0, "legacy_no_catalog")


def _golden_db():
    """Přesně stejná sada dotazů jako GOLDEN #1 v tests/test_bolus_golden.py."""
    return FakeDb([
        FakeResult(scalar=0),                          # mixed insulin: žádný
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 úspěšných protokolů
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10: žádné bolusy
        FakeResult(scalars_all=[]),                    # historie protokolů
    ])


async def _suggest(monkeypatch, pizza, *, portions=1.0, **kwargs):
    """Spustí `suggest_dose` s daným výsledkem pizza detekce.

    Vrací i `captured` = kwargs, se kterými kalkulačka zavolala pizza detekci.
    """
    captured = {}

    async def _fake_detect(db, user_id, meal_id, **kw):
        captured.update(kw)
        return dict(pizza)

    monkeypatch.setattr(mps, "detect_delayed_absorption", _fake_detect)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    db = _golden_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=portions,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        **kwargs,
    )
    return r, db, captured


async def test_pizza_still_does_not_enter_suggested_dose(monkeypatch):
    """⛔ POJISTKA: ať je druhá dávka jakákoli, do `suggested_dose` NEVSTUPUJE.

    Porovnává se VÝSLEDEK dvou běhů, které se liší JEN v pizza čísle.
    5.5 U je hodnota GOLDEN #1 — kdyby se pizza kdykoli do dávky protekla,
    tenhle test to chytí bez ohledu na to, jak se přepočet změní.
    """
    quiet = {"detected": False, "avg_second_dose": None}
    loud = {
        "detected": True,
        "avg_second_dose": 9.9,
        "avg_second_dose_per_portion": 9.9,
        "second_dose_basis": "scaled_to_portion",
        "suggested_notification_delay_min": 60,
        "source": da.SOURCE_DETECTED,
    }

    a, db_a, _ = await _suggest(monkeypatch, quiet)
    b, db_b, _ = await _suggest(monkeypatch, loud)

    assert db_a.remaining == db_b.remaining == 0, (
        "přepočet 2. dávky nesmí přidat dotaz do klinické cesty"
    )
    assert a["suggested_dose"] == b["suggested_dose"] == 5.5
    assert a["breakdown"] == b["breakdown"]
    assert a["midi_suggestion"] == b["midi_suggestion"]
    assert a["icr_suggestion"] == b["icr_suggestion"]
    assert a["dose_limited"] == b["dose_limited"]
    assert a["warnings"] == b["warnings"]
    assert a["midi_avg"] == b["midi_avg"]
    assert db_a.added[0].suggested_dose == db_b.added[0].suggested_dose == 5.5
    # Změnit se smí JEN připomínka a auditní zápis o ní.
    assert db_b.added[0].suggested_second_dose == 9.9


async def test_calculator_passes_the_same_reference_as_first_dose(monkeypatch):
    """⚠️ Obě strany MUSÍ vycházet ze STEJNÉ reference, jinak se škáluje 2×.

    Kalkulačka proto předává detekci TENTÝŽ `portion_multiplier`, kterým
    násobí první dávku, a TUTÉŽ `catalog_portion_value`.
    """
    r, _, captured = await _suggest(
        monkeypatch, {"detected": False}, portions=600.0,
        portion_unit="g", catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    # 600 g při katalogové porci 300 g = 2× porce.
    assert captured["catalog_portion_value"] == 300.0
    assert captured["portion_multiplier"] == pytest.approx(2.0)
    # …a je to TÝŽ násobitel, kterým se počítala první dávka.
    assert r["portion_multiplier"] == pytest.approx(2.0)
    assert r["portion_basis"] == "catalog"


async def test_no_catalog_still_passes_context(monkeypatch):
    """Bez katalogu se posílá `None` — detekce se pak fail-safe nenormalizuje."""
    _, _, captured = await _suggest(monkeypatch, {"detected": False})
    assert captured["catalog_portion_value"] is None
    assert captured["portion_multiplier"] == 1.0   # legacy_no_catalog, portions=1.0
