"""U7-9 (15. 10. 2026) — shadow Model A ukládá i 90% interval (migrace 0103).

Majitel 15. 10. 2026: „jednoznačně začneme okamžitě ukládat ten 90% interval".
Bez 90 % je verdikt M4 vždy ``NOT_EVALUATED`` (docs/MODEL-A-M4-KONTROLA-2026-10-15.md).

CO SE HLÍDÁ
-----------
* bundle s rekalibračním profilem vrací 90% meze (``_nested_bounds``), bod a 80 %
  jsou TYTÉŽ čísla jako dřív (``predict`` beze změny);
* conformal bundle 90 % nezná ⇒ ``None`` (⛔ nic se nevymýšlí);
* serving: 90 % jen když obsahuje (uložený) 80% interval, jinak ``None``;
  brána ``prediction_interval_too_wide`` se řídí dál jen 80 %;
* shadow: ``_coerce_infer_result`` 90 % převezme / zahodí, INSERT řádek ho nese;
* migrace 0103: ``down_revision`` 0102, jen dva nullable sloupce;
* harness M4 z CSV se sloupci 90 % spočítá 90% pokrytí.

⚠️ Bez databáze (``--noconftest``). Proti kódu PŘED U7-9 padá všech 12
(``predict_with_interval_90`` / ``interval_90_*`` / migrace 0103 / sloupce v exportu
neexistují); po U7-9 projde všech 12 (ověřeno 15. 10. 2026).
"""
from __future__ import annotations

import asyncio
import importlib.util
import math
import pathlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import model_shadow_service as svc
from services.cgm_data_contract import CgmDataContract, RawCgmReading
from services.m3_calibration import fixed_bounds_from_recalibration_profile
from services.model_a_features import FEATURE_NAMES, FEATURE_VERSION
from services.model_service import LightGbmPredictorBundle, ModelAServingService
from services.model_shadow_service import ModelInferResult, _coerce_infer_result

UTC = timezone.utc
BACKEND = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def setup_schema():
    yield


# ── pomocníci ───────────────────────────────────────────────────────────────
class _ConstModel:
    def __init__(self, value: float):
        self.value = value

    def predict(self, row):
        return [self.value]


_QUANTILES = {0.05: 3.9, 0.10: 4.3, 0.25: 5.0, 0.75: 6.2, 0.90: 6.9, 0.95: 7.4}
_PROFILE = {
    "method": "split_conformal_global",
    "minimum_band_scores": 1,
    "bands": {},
    "fallback": {
        "50pct": {"symmetric_qhat": 0.10},
        "80pct": {"symmetric_qhat": 0.20},
        "90pct": {"symmetric_qhat": 0.30},
    },
}


def _features(anchor: float = 5.6, slope: float = 0.01) -> list[float]:
    values = [0.0] * len(FEATURE_NAMES)
    values[0] = anchor
    values[7] = slope
    return values


def _bundle(*, profile=_PROFILE, conformal=None) -> LightGbmPredictorBundle:
    return LightGbmPredictorBundle(
        model_id="test-bundle",
        contract_version="cgm-contract-v2",
        feature_version=FEATURE_VERSION,
        feature_names=FEATURE_NAMES,
        point_model=_ConstModel(5.7),
        quantile_models={q: _ConstModel(v) for q, v in _QUANTILES.items()},
        recalibration_profile=profile,
        conformal_offset_mmol=conformal,
    )


def _readings():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        RawCgmReading(
            reading_id=f"d-{minute}", value=5.0 + minute / 60,
            timestamp=start + timedelta(minutes=minute),
            available_at=start + timedelta(minutes=minute), source="dexcom",
            sensor_serial="dexcom-a",
        )
        for minute in range(0, 66, 5)
    ], start + timedelta(minutes=60)


class _Fake90Predictor:
    model_id = "fake-90"
    contract_version = "cgm-contract-v2"
    feature_version = FEATURE_VERSION
    feature_names = FEATURE_NAMES

    def __init__(self, output):
        self.output = output

    def predict(self, features):
        return self.output[:3]

    def predict_with_interval_90(self, features):
        return self.output


def _serve(output, width=5.0):
    readings, at = _readings()
    service = ModelAServingService(
        _Fake90Predictor(output), maximum_interval_width_mmol=width
    )
    return service.predict(CgmDataContract(readings), at)


# ── 1) bundle ───────────────────────────────────────────────────────────────
def test_profil_vraci_90_a_80_je_beze_zmeny_2026_10_15():
    bundle = _bundle()
    features = _features()
    point, low, high, low90, high90 = bundle.predict_with_interval_90(features)
    # Nezávislý výpočet „jako dřív": stejná funkce, stejné vstupy.
    expected = fixed_bounds_from_recalibration_profile(
        quantile_values=_QUANTILES,
        anchor_value=features[0],
        slope_mmol_per_min=features[7],
        profile=_PROFILE,
    )
    assert (point, low, high) == (5.7, *expected[0.80])
    assert (low90, high90) == expected[0.90]
    assert low90 < low and high < high90  # 90 % je širší
    # Veřejné ``predict`` (trojice) vrací bit po bitu totéž co dřív.
    assert bundle.predict(features) == (5.7, *expected[0.80])


def test_conformal_bundle_90_je_none_2026_10_15():
    bundle = _bundle(profile=None, conformal=0.4)
    point, low, high, low90, high90 = bundle.predict_with_interval_90(_features())
    assert (point, low, high) == (5.7, 4.3 - 0.4, 6.9 + 0.4)
    assert low90 is None and high90 is None
    assert bundle.predict(_features()) == (5.7, 4.3 - 0.4, 6.9 + 0.4)


# ── 2) serving ──────────────────────────────────────────────────────────────
def test_serving_nese_90_a_80_beze_zmeny_2026_10_15():
    response = _serve((6.0, 5.0, 7.0, 4.5, 7.6))
    assert response.status == "available"
    assert (response.prediction_mmol, response.interval_low_mmol,
            response.interval_high_mmol) == (6.0, 5.0, 7.0)
    assert (response.interval_90_low_mmol, response.interval_90_high_mmol) == (4.5, 7.6)


def test_serving_90_neobsahuje_80_je_none_2026_10_15():
    # 90 % užší nahoře než 80 % ⇒ nested porušeno ⇒ None, 80 % zůstává.
    response = _serve((6.0, 5.0, 7.0, 4.5, 6.8))
    assert response.status == "available"
    assert (response.interval_low_mmol, response.interval_high_mmol) == (5.0, 7.0)
    assert response.interval_90_low_mmol is None
    assert response.interval_90_high_mmol is None


def test_serving_90_nan_nebo_chybi_je_none_2026_10_15():
    for low90, high90 in ((math.nan, 8.0), (None, None), (4.0, math.inf)):
        response = _serve((6.0, 5.0, 7.0, low90, high90))
        assert response.status == "available"
        assert response.interval_90_low_mmol is None
        assert response.interval_90_high_mmol is None


def test_serving_bez_metody_90_je_none_2026_10_15():
    class TripleOnly:
        model_id = "triple"
        contract_version = "cgm-contract-v2"
        feature_version = FEATURE_VERSION
        feature_names = FEATURE_NAMES

        def predict(self, features):
            return 6.0, 5.0, 7.0

    readings, at = _readings()
    response = ModelAServingService(
        TripleOnly(), maximum_interval_width_mmol=5.0
    ).predict(CgmDataContract(readings), at)
    assert response.status == "available"
    assert response.interval_90_low_mmol is None


def test_brana_too_wide_ridi_jen_80_2026_10_15():
    # 80 % = 4,0 široké (pod 5,0), 90 % = 9,0 široké ⇒ predikce PROJDE.
    ok = _serve((6.0, 4.0, 8.0, 1.5, 10.5))
    assert ok.status == "available"
    assert ok.interval_90_high_mmol - ok.interval_90_low_mmol > 5.0
    # 80 % široké 6,0 ⇒ abstence jako dřív.
    wide = _serve((6.0, 3.0, 9.0, 2.0, 10.0))
    assert wide.reason == "prediction_interval_too_wide"


# ── 3) shadow ───────────────────────────────────────────────────────────────
def test_shadow_coerce_prevezme_90_z_prediction_response_2026_10_15():
    raw = SimpleNamespace(
        status="available", reason="model_prediction", model_id="m",
        contract_version="cgm-contract-v2", prediction_mmol=6.0,
        interval_low_mmol=5.0, interval_high_mmol=7.0,
        interval_90_low_mmol=4.5, interval_90_high_mmol=7.6,
    )
    result = _coerce_infer_result(raw, latency_ms=1.0)
    assert result.status == "ok"
    assert (result.predicted_value, result.interval_low, result.interval_high) == (6.0, 5.0, 7.0)
    assert (result.interval_90_low, result.interval_90_high) == (4.5, 7.6)


def test_shadow_coerce_neplatne_90_zahodi_a_80_necha_2026_10_15():
    native = ModelInferResult(
        "ok", "model_prediction", 6.0, 5.0, 7.0, "m", "cgm-contract-v2", 1.0,
        5.2, 7.6,  # dolní mez 90 % nad dolní mezí 80 % ⇒ není nested
    )
    result = _coerce_infer_result(native, latency_ms=1.0)
    assert result.status == "ok"
    assert (result.interval_low, result.interval_high) == (5.0, 7.0)
    assert result.interval_90_low is None and result.interval_90_high is None
    # Starý tvar (8 polí, bez 90 %) dál funguje.
    old = ModelInferResult("ok", "x", 6.0, 5.0, 7.0, "m", "cgm-contract-v2", 1.0)
    assert old.interval_90_low is None


def test_shadow_insert_radek_nese_90_2026_10_15(monkeypatch):
    now = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)
    decision = now - timedelta(minutes=3)
    captured: dict = {}
    monkeypatch.setattr(svc, "_utcnow", lambda: now)

    async def fake_sources(db, user_id, floor):
        return ["dexcom_share"]

    async def fake_watermarks(db, user_id):
        return {}

    async def fake_triggers(db, user_id, source, since, limit):
        return [svc.ShadowTrigger(timestamp=decision, source=source)]

    async def fake_raw(db, user_id, start, end):
        return []

    async def fake_insert(db, rows):
        captured["rows"] = list(rows)

    async def fake_log(*args, **kwargs):
        return None

    async def fake_model(contract, at):
        return ModelInferResult(
            "ok", "model_prediction", 6.0, 5.0, 7.0, "m", "cgm-contract-v2",
            1.0, 4.5, 7.6,
        )

    monkeypatch.setattr(svc, "_load_active_sources", fake_sources)
    monkeypatch.setattr(svc, "_load_source_watermarks", fake_watermarks)
    monkeypatch.setattr(svc, "_load_source_triggers", fake_triggers)
    monkeypatch.setattr(svc, "_load_raw_readings", fake_raw)
    monkeypatch.setattr(svc, "_insert_predictions", fake_insert)
    monkeypatch.setattr(svc, "_log_cycle_state", fake_log)
    monkeypatch.setattr(svc, "_call_model", fake_model)

    assert asyncio.run(svc.run_shadow_cycle(object(), user_id=1)) == 1
    row = captured["rows"][0]
    assert (row["predicted_value"], row["interval_low"], row["interval_high"]) == (6.0, 5.0, 7.0)
    assert (row["interval_90_low"], row["interval_90_high"]) == (4.5, 7.6)
    # Sloupce existují v modelu DB (INSERT by jinak spadl).
    from models.model_shadow_prediction import ModelAShadowPrediction

    table = ModelAShadowPrediction.__table__
    assert table.c.interval_90_low.nullable is True
    assert table.c.interval_90_high.nullable is True


# ── 4) migrace ──────────────────────────────────────────────────────────────
def test_migrace_0103_jen_dva_nullable_sloupce_2026_10_15():
    path = BACKEND / "migrations" / "versions" / "0103_model_shadow_interval_90.py"
    spec = importlib.util.spec_from_file_location("m0103", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (module.revision, module.down_revision) == ("0103", "0102")
    assert module.TABLE == "model_a_shadow_predictions"
    assert [c[0] for c in module.COLUMNS] == ["interval_90_low", "interval_90_high"]
    source = path.read_text(encoding="utf-8")
    code = source.split('"""', 2)[2]  # bez docstringu
    for forbidden in ("execute(", "server_default", "create_table", "alter_column",
                      "create_index", "nullable=False", "UPDATE", "INSERT"):
        assert forbidden not in code, forbidden
    assert "nullable=True" in code
    assert callable(module.upgrade) and callable(module.downgrade)
    # Jediná hlava: nikdo jiný na 0102 nenavazuje.
    heirs = [
        p.name for p in (BACKEND / "migrations" / "versions").glob("*.py")
        if 'down_revision = "0102"' in p.read_text(encoding="utf-8")
    ]
    assert heirs == ["0103_model_shadow_interval_90.py"]


# G-2 (19. 11. 2026): harness M4 (_export_columns + test_export_a_harness_m4_*) -> test_u7_9_interval_90_soukrome_2026_11_19.py
# (čte soukromé scripts/diagnostika a docs, veřejný export ho nenese).


# EOF buffer for OneDrive integrity.
# ..............................................
