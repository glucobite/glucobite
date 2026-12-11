"""Tvrdé meze vstupů — DoS, SSRF, NaN/Infinity, razítko z budoucnosti (2026-08-28).

Backend jede na JEDNOM uvicorn workeru (``docker/Dockerfile --workers 1``).
Cokoliv, co dokáže jeden požadavek roztáhnout na minuty, položí API VŠEM —
včetně cesty, po které tečou CGM data pro hypo alarmy. Tenhle soubor hlídá
čtyři třídy vstupů, které tu mez neměly:

  1. ``POST /sync/push/`` — tři ``list[...]`` bez ``max_length`` (prošlo ~60–80
     tisíc položek, zpracovávaných po jedné). ``/glucose/batch`` strop MĚL.
  2. ``POST /libre/connect`` — ``region`` bez patternu se používal jako HOST
     v URL a UKLÁDAL se → SSRF + serverový poller tloukl na cizí host natrvalo.
     Dexcom to má správně (``pattern="^(us|ous|jp)$"``).
  3. ``POST /iob/recalculate`` — ``from_timestamp`` bez dolní meze
     (``"1900-01-01"`` ≈ 13 milionů iterací).
  4. NaN / Infinity ve float polích — ``{"value": Infinity}`` se uložilo a
     KAŽDÉ další ``GET /sync/pull/v2`` skončilo 500 (JSON to neumí serializovat).
     Uživatel si tím trvale rozbil synchronizaci a neměl jak to opravit.

Plus klinická pojistka: glykémie z budoucnosti (rozbité hodinky) by se stala
navždy „nejnovější" hodnotou. Inzulín tenhle guard má od GB-002, glukóza ne.
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

# ── 1) DoS strop na /sync/push ───────────────────────────────────────────────


def _glucose_item(**kw) -> dict:
    base = {
        "value": 5.5,
        "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        "source": "manual",
        "idempotency_key": str(uuid.uuid4()),
    }
    base.update(kw)
    return base


def test_sync_push_rejects_oversized_glucose_list():
    from schemas.sync import MAX_PUSH_GLUCOSE_READINGS, SyncPushRequest

    ok = [_glucose_item() for _ in range(3)]
    SyncPushRequest(glucose_readings=ok)  # malý push projde

    too_many = [_glucose_item() for _ in range(MAX_PUSH_GLUCOSE_READINGS + 1)]
    with pytest.raises(ValidationError) as exc:
        SyncPushRequest(glucose_readings=too_many)
    assert "too_long" in str(exc.value)


def test_sync_push_rejects_oversized_meal_and_insulin_lists():
    from schemas.sync import (
        MAX_PUSH_INSULIN_DOSES,
        MAX_PUSH_MEAL_EVENTS,
        SyncPushRequest,
    )

    meal = {
        "meal_id": 1,
        "idempotency_key": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "portion_value": 1.0,
        "portion_unit": "porce",
    }
    dose = {
        "amount": 1.0,
        "insulin_type": "rapid",
        "insulin_name": "NovoRapid",
        "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
        "source": "mobile",
        "idempotency_key": str(uuid.uuid4()),
    }
    with pytest.raises(ValidationError):
        SyncPushRequest(meal_events=[meal] * (MAX_PUSH_MEAL_EVENTS + 1))
    with pytest.raises(ValidationError):
        SyncPushRequest(insulin_doses=[dose] * (MAX_PUSH_INSULIN_DOSES + 1))


# ── 2) SSRF: LibreLinkUp region ──────────────────────────────────────────────

@pytest.mark.parametrize(
    "region",
    [
        "api-eu.libreview.io",
        "api-eu2.libreview.io",
        "api-us.libreview.io",
        "api.libreview.io",
    ],
)
def test_libre_region_allows_abbott_hosts(region):
    from schemas.libre import LibreConnectRequest

    req = LibreConnectRequest(email="a@example.com", password="x", region=region)
    assert req.region == region


@pytest.mark.parametrize(
    "region",
    [
        "127.0.0.1",
        "localhost",
        "169.254.169.254",                    # cloud metadata
        "evil.example.com",
        "api-eu.libreview.io.evil.com",       # suffix útok
        "http://api-eu.libreview.io",         # schéma není host
        "api-eu.libreview.io:8080",
        "",
    ],
)
def test_libre_region_rejects_everything_else(region):
    from schemas.libre import LibreConnectRequest

    with pytest.raises(ValidationError):
        LibreConnectRequest(email="a@example.com", password="x", region=region)


def test_libre_poller_falls_back_to_default_host_for_bad_stored_region():
    """Druhá vrstva: hodnota uložená v DB PŘED zavedením patternu nesmí poslat
    poller na cizí host."""
    from services.libre_link_up_poller import _DEFAULT_HOST, _safe_host

    assert _safe_host("api-de.libreview.io") == "api-de.libreview.io"
    assert _safe_host("API-DE.LIBREVIEW.IO") == "api-de.libreview.io"
    assert _safe_host("169.254.169.254") == _DEFAULT_HOST
    assert _safe_host(None) == _DEFAULT_HOST
    assert _safe_host("") == _DEFAULT_HOST


# ── 3) IOB recalculate — dolní mez ───────────────────────────────────────────

def test_iob_recalculate_clamps_ancient_from_timestamp():
    from routers.iob import MAX_RECALC_WINDOW_DAYS, RecalculateRequest

    req = RecalculateRequest(from_timestamp="1900-01-01T00:00:00+00:00")
    floor = datetime.now(timezone.utc) - timedelta(days=MAX_RECALC_WINDOW_DAYS)
    assert req.from_timestamp is not None
    assert req.from_timestamp >= floor - timedelta(minutes=1)


def test_iob_full_recalculate_clamps_and_keeps_recent_value():
    from routers.iob import MAX_FULL_RECALC_WINDOW_DAYS, FullRecalculateRequest

    req = FullRecalculateRequest(from_timestamp="1900-01-01T00:00:00+00:00")
    floor = datetime.now(timezone.utc) - timedelta(days=MAX_FULL_RECALC_WINDOW_DAYS)
    assert req.from_timestamp >= floor - timedelta(minutes=1)

    recent = datetime.now(timezone.utc) - timedelta(days=3)
    assert FullRecalculateRequest(from_timestamp=recent).from_timestamp == recent


def test_iob_recalculate_limits_new_dose_timestamps():
    from routers.iob import MAX_NEW_DOSE_TIMESTAMPS, RecalculateRequest

    ts = datetime.now(timezone.utc).isoformat()
    with pytest.raises(ValidationError):
        RecalculateRequest(new_dose_timestamps=[ts] * (MAX_NEW_DOSE_TIMESTAMPS + 1))


# ── 4) NaN / Infinity ────────────────────────────────────────────────────────

POISON = [float("inf"), float("-inf"), float("nan")]


@pytest.mark.parametrize("bad", POISON)
def test_weight_reading_rejects_non_finite_value(bad):
    """Přímo ten nález: ``POST /weight/ {"value": Infinity}`` se uložil a
    rozbil KAŽDÉ další ``GET /sync/pull/v2``."""
    from routers.health_readings import ReadingCreate

    with pytest.raises(ValidationError):
        ReadingCreate(
            measured_at=datetime.now(timezone.utc),
            value=bad,
            idempotency_key=str(uuid.uuid4()),
        )


@pytest.mark.parametrize("bad", POISON)
def test_glucose_item_rejects_non_finite_value(bad):
    from schemas.glucose import GlucoseReadingItem

    with pytest.raises(ValidationError):
        GlucoseReadingItem(**_glucose_item(value=bad))


def test_every_request_body_model_rejects_non_finite_floats():
    """PLOŠNÁ kontrola: projde VŠECHNA těla požadavků, která aplikace vystavuje,
    a ověří, že žádné číselné pole nedovolí NaN/Infinity.

    Čte se ``__pydantic_core_schema__``, takže test stejně dobře pokrývá
    nastavení na TŘÍDĚ (``FiniteFloatModel``) i na JEDNOTLIVÉM POLI
    (``Field(allow_inf_nan=False)`` — tak je to u bolusové kalkulačky, která má
    u ``portions`` vlastní hlášku se strojovým kódem a nesmí se přebít).
    """
    import pydantic

    from main import app

    offenders: list[str] = []

    def walk_schema(schema, path: str, seen: set[int], inherited) -> None:
        """`inherited` = allow_inf_nan z nejbližšího obklopujícího `model`
        schématu (tam ho ukládá konfigurace TŘÍDY); pole si ho může přebít."""
        if id(schema) in seen:
            return
        seen.add(id(schema))
        if isinstance(schema, dict):
            if schema.get("type") == "model":
                inherited = (schema.get("config") or {}).get("allow_inf_nan", inherited)
            if schema.get("type") == "float":
                effective = schema.get("allow_inf_nan", inherited)
                if effective is not False:
                    offenders.append(path)
            for key, val in schema.items():
                walk_schema(
                    val, f"{path}.{key}" if key != "schema" else path, seen, inherited
                )
        elif isinstance(schema, (list, tuple)):
            for item in schema:
                walk_schema(item, path, seen, inherited)

    checked = 0
    for route in app.routes:
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        for body_param in dependant.body_params:
            model = body_param.type_
            if not (isinstance(model, type) and issubclass(model, pydantic.BaseModel)):
                continue
            checked += 1
            walk_schema(
                model.__pydantic_core_schema__,
                f"{model.__module__}.{model.__name__}",
                set(),
                None,
            )

    # VÝJIMKY: pole, která mají VLASTNÍ finite-guard v `field_validator`
    # (a proto ho ve schématu není vidět). U bolusové kalkulačky je to záměr —
    # hláška je česká a nese STROJOVÝ kód, na který reaguje mobil; plošné
    # `allow_inf_nan=False` by ten kód přebilo na obecné `finite_number`.
    # Chování obou hlídají testy níže, takže výjimka není díra.
    guarded_by_own_validator = {
        "routers.bolus_calculator.SuggestRequest.fields.portions",
        "routers.bolus_calculator.SuggestRequest.fields.carbs_grams",
    }
    offenders = [o for o in offenders if o not in guarded_by_own_validator]

    assert checked > 20, "sanity: nenašla se těla požadavků — test by byl falešně zelený"
    assert not offenders, (
        "Tato pole těl požadavků přijmou NaN/Infinity. Nech schéma dědit z "
        "schemas.base.FiniteFloatModel, nebo dej poli Field(allow_inf_nan=False): "
        + ", ".join(sorted(set(offenders)))
    )


def test_bolus_portions_keeps_its_own_machine_readable_error_code():
    """Regrese: plošný NaN guard NESMÍ přebít existující kód `portions_not_finite`
    (mobil na něj reaguje programově a ukazuje českou hlášku)."""
    from routers.bolus_calculator import SuggestRequest

    with pytest.raises(ValidationError) as exc:
        SuggestRequest(meal_id=1, portions=math.nan, current_cgm=6.0)
    assert exc.value.errors()[0]["type"] == "portions_not_finite"


@pytest.mark.parametrize("bad", POISON)
def test_bolus_request_rejects_non_finite_in_every_numeric_field(bad):
    """Doplněk k výjimce výše: `portions`/`carbs_grams` si guard řeší samy,
    ostatní čísla ho dostala per-pole (`Field(allow_inf_nan=False)`)."""
    from routers.bolus_calculator import ConfirmRequest, SuggestRequest

    for field in ("portions", "current_cgm", "current_iob", "current_trend_rate",
                  "carbs_grams", "client_unsynced_iob"):
        payload = {"meal_id": 1, "portions": 1.0, "current_cgm": 6.0, field: bad}
        with pytest.raises(ValidationError):
            SuggestRequest(**payload)

    for field in ("actual_dose", "current_cgm", "current_iob"):
        payload = {"suggestion_id": 1, "actual_dose": 2.0, field: bad}
        with pytest.raises(ValidationError):
            ConfirmRequest(**payload)


# ── 5) glykémie z budoucnosti ────────────────────────────────────────────────

def test_glucose_reading_from_the_future_is_rejected():
    """Rozbité hodinky → hodnota z roku 2099 by byla NAVŽDY „nejnovější"."""
    from schemas.glucose import GlucoseReadingItem

    with pytest.raises(ValidationError):
        GlucoseReadingItem(**_glucose_item(timestamp="2099-01-01T00:00:00+00:00"))


def test_glucose_reading_tolerates_small_clock_skew():
    """Malý posun hodin telefonu vs. serveru NESMÍ zahodit CGM data —
    to by vyrobilo přesně ty díry, kvůli kterým pollery existují."""
    from schemas.glucose import GlucoseReadingItem

    soon = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    assert GlucoseReadingItem(**_glucose_item(timestamp=soon)).timestamp is not None


def test_glucose_future_guard_mirrors_the_insulin_one():
    from schemas.glucose import MAX_FUTURE_GLUCOSE_SKEW
    from schemas.insulin import MAX_FUTURE_DOSE_SKEW

    # Glukóza smí být benevolentnější (senzor + telefon), ale pořád v minutách.
    assert MAX_FUTURE_DOSE_SKEW <= MAX_FUTURE_GLUCOSE_SKEW <= timedelta(hours=1)


# ── 6) DB check-constraint musí platit UŽ NA VSTUPU (K2 brána, 2026-09-03) ───
#
# NÁLEZ: ``POST /api/v1/hba1c/ {"value": 51}`` (HbA1c v mmol/mol místo v %)
# prošlo Pydanticem, INSERT porušil ``ck_hba1c_value_range`` a klient dostal
# **HTTP 500**. ⛔ 500 z uživatelského vstupu je vždycky chyba: mobil na 5xx
# řádek nechá ve frontě a posílá ho pořád dokola, kdežto 422 umí označit za
# trvale odmítnutý a ukázat uživateli, co je špatně. ``blood_pressure`` to má
# správně (meze v ``Field(ge=…, le=…)``) — tenhle blok drží, aby se ty dvě
# vrstvy (DB a vstup) už nikdy nerozešly.

def _reading(model, value):
    return model(
        measured_at=datetime.now(timezone.utc),
        value=value,
        idempotency_key=str(uuid.uuid4()),
    )


@pytest.mark.parametrize("bad", [2.9, 20.1, 51.0])
def test_hba1c_value_outside_db_constraint_is_a_validation_error(bad):
    """51 = HbA1c v mmol/mol (IFCC). Kontrakt je v PROCENTECH (3–20)."""
    from routers.health_readings import Hba1cCreate

    with pytest.raises(ValidationError):
        _reading(Hba1cCreate, bad)


@pytest.mark.parametrize("ok", [3.0, 5.1, 20.0])
def test_hba1c_accepts_the_whole_legitimate_range(ok):
    """Pojistka proti přeutažení: co DB dovolí, vstup NESMÍ zakázat."""
    from routers.health_readings import Hba1cCreate

    assert _reading(Hba1cCreate, ok).value == ok


@pytest.mark.parametrize("bad", [19.9, 300.1])
def test_weight_value_outside_db_constraint_is_a_validation_error(bad):
    from routers.health_readings import WeightCreate

    with pytest.raises(ValidationError):
        _reading(WeightCreate, bad)


@pytest.mark.parametrize(
    "model_name, schema_name",
    [("Hba1cReading", "Hba1cCreate"), ("WeightReading", "WeightCreate")],
)
def test_input_bounds_match_the_db_check_constraint(model_name, schema_name):
    """⭐ POZITIVNÍ DETEKCE: meze se ČTOU z ``CheckConstraint`` v modelu.

    Neptáme se „selhalo něco?", ale „souhlasí vstupní mez s tou, kterou opravdu
    vynucuje databáze?". Kdo v budoucnu změní constraint (nebo přidá další
    tabulku měření) a zapomene na schéma, dostane červenou HNED — ne až
    v podobě 500 od pacienta v terénu.
    """
    import re

    from sqlalchemy import CheckConstraint

    from models import health_readings as m
    from routers import health_readings as r

    model = getattr(m, model_name)
    schema = getattr(r, schema_name)

    texts = [
        str(c.sqltext) for c in model.__table__.constraints
        if isinstance(c, CheckConstraint) and "value" in str(c.sqltext)
    ]
    assert len(texts) == 1, f"{model_name}: očekával jsem 1 check na `value`, mám {texts}"
    lo, hi = (float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", texts[0]))

    meta = schema.model_fields["value"].metadata
    bounds = {}
    for item in meta:
        for attr in ("ge", "le"):
            if getattr(item, attr, None) is not None:
                bounds[attr] = float(getattr(item, attr))
    assert bounds == {"ge": lo, "le": hi}, (
        f"{schema_name} má meze {bounds}, ale DB constraint vynucuje "
        f"{{'ge': {lo}, 'le': {hi}}} → hodnota mezi tím skončí jako HTTP 500"
    )
