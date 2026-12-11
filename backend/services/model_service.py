"""Lightweight, endpoint-free Model A serving skeleton.

The service is intentionally dependency-injected and side-effect free.  It can
be exercised in tests or a future shadow worker, but it is not connected to the
production API and never falls back to a rule-based glucose number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from typing import Protocol, Sequence

from services.cgm_data_contract import CONTRACT_VERSION, CgmDataContract
from services.m3_calibration import fixed_bounds_from_recalibration_profile
from services.model_a_features import FEATURE_NAMES, FEATURE_VERSION, features_at


SERVING_SCHEMA_VERSION = "model-a-serving-v1"
DEFAULT_SHADOW_MODEL_ID = "model-a-azt1d-v13-shadow"
_APPLICATION_ROOT = Path(__file__).resolve().parents[1]
_DATA_ROOT = (
    _APPLICATION_ROOT.parent / "data"
    if _APPLICATION_ROOT.name == "backend"
    else _APPLICATION_ROOT / "data"
)
DEFAULT_MODEL_REGISTRY_ROOT = _DATA_ROOT / "model-registry"
DEFAULT_MAXIMUM_INTERVAL_WIDTH_MMOL = 5.0


class PredictorBundle(Protocol):
    model_id: str
    contract_version: str
    feature_version: str
    feature_names: Sequence[str]

    def predict(self, features: Sequence[float]) -> tuple[float, float, float]:
        """Return point, lower and upper CGM(t+30) in mmol/L."""


@dataclass(frozen=True)
class LightGbmPredictorBundle:
    """Small CPU-only loader for a registry bundle; no training dependency."""

    model_id: str
    contract_version: str
    feature_version: str
    feature_names: tuple[str, ...]
    point_model: object
    quantile_models: dict[float, object]
    recalibration_profile: dict | None
    conformal_offset_mmol: float | None

    @classmethod
    def from_directory(
        cls,
        model_dir: Path,
        *,
        require_serving_approved: bool = True,
    ) -> "LightGbmPredictorBundle":
        from lightgbm import Booster

        manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf-8"))
        if require_serving_approved and manifest.get("serving_approved") is not True:
            raise PermissionError("model bundle is not approved for serving")
        for name, expected in manifest.get("artifact_sha256", {}).items():
            payload = (model_dir / name).read_bytes()
            actual = f"sha256:{sha256(payload).hexdigest()}"
            if actual != expected:
                raise OSError(f"model artifact hash mismatch: {name}")
        quantiles = manifest["quantile_artifacts"]
        required_quantiles = (0.05, 0.10, 0.25, 0.75, 0.90, 0.95)
        quantile_models = {
            quantile: Booster(
                model_file=str(
                    model_dir
                    / quantiles[str(quantile)]
                )
            )
            for quantile in required_quantiles
        }
        calibration = manifest["calibration"]
        return cls(
            model_id=manifest["model_id"],
            contract_version=manifest["contract_version"],
            feature_version=manifest["feature_version"],
            feature_names=tuple(manifest["feature_names"]),
            point_model=Booster(model_file=str(model_dir / manifest["point_artifact"])),
            quantile_models=quantile_models,
            recalibration_profile=calibration.get("recalibration_profile"),
            conformal_offset_mmol=(
                float(calibration["80pct"]["qhat_mmol"])
                if calibration.get("80pct", {}).get("qhat_mmol") is not None
                else None
            ),
        )

    def predict(self, features: Sequence[float]) -> tuple[float, float, float]:
        point, lower, upper, _low90, _high90 = self.predict_with_interval_90(
            features
        )
        return point, lower, upper

    def predict_with_interval_90(
        self, features: Sequence[float]
    ) -> tuple[float, float, float, float | None, float | None]:
        """U7-9 (15. 10. 2026): totéž co :meth:`predict` + 90% meze.

        Bod a 80% interval jsou TYTÉŽ výpočty jako dřív (``predict`` je jen
        tenký obal). 90% meze vrací jen rekalibrační profil (stejný
        ``_nested_bounds`` výsledek, který se dřív zahazoval); conformal větev
        90 % nezná ⇒ ``None`` (⛔ nic se nevymýšlí).
        """
        row = [list(features)]
        point = float(self.point_model.predict(row)[0])
        raw = {
            quantile: float(model.predict(row)[0])
            for quantile, model in self.quantile_models.items()
        }
        ordered_values = sorted(raw.values())
        raw = {
            quantile: value
            for quantile, value in zip(sorted(raw), ordered_values)
        }
        if self.recalibration_profile is not None:
            bounds = fixed_bounds_from_recalibration_profile(
                quantile_values=raw,
                anchor_value=float(features[0]),
                slope_mmol_per_min=float(features[7]),
                profile=self.recalibration_profile,
            )
            lower, upper = bounds[0.80]
            low90, high90 = bounds.get(0.90, (None, None))
            return point, lower, upper, low90, high90
        if self.conformal_offset_mmol is None:
            raise ValueError("model bundle has no supported calibration profile")
        lower_raw, upper_raw = raw[0.10], raw[0.90]
        return (
            point,
            lower_raw - self.conformal_offset_mmol,
            upper_raw + self.conformal_offset_mmol,
            None,
            None,
        )


@dataclass(frozen=True)
class PredictionResponse:
    status: str
    reason: str
    at: datetime
    target_at: datetime
    contract_version: str
    feature_version: str
    model_id: str | None
    prediction_mmol: float | None = None
    interval_low_mmol: float | None = None
    interval_high_mmol: float | None = None
    # U7-9 (15. 10. 2026): 90% interval jen pro shadow / harness M4. Volitelné,
    # ``None`` = model ho nedodal nebo nebyl platný (nested ⊇ 80 %). Brány
    # abstence (``prediction_interval_too_wide``) se jím NEŘÍDÍ.
    interval_90_low_mmol: float | None = None
    interval_90_high_mmol: float | None = None


def _valid_interval_90(
    low90: object, high90: object, low80: float, high80: float
) -> tuple[float | None, float | None]:
    """90% meze jen když jsou konečná čísla a obsahují uložený 80% interval.

    Cokoli jiného (chybí, NaN, nekříží se, neobsahuje 80 %) ⇒ ``(None, None)``;
    nikdy nevyhodí a nikdy nic nedopočítává.
    """
    try:
        if low90 is None or high90 is None:
            return None, None
        low_f, high_f = float(low90), float(high90)
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(low_f) and math.isfinite(high_f)):
        return None, None
    if not (low_f <= low80 and high80 <= high_f):
        return None, None
    return low_f, high_f


class ModelAServingService:
    def __init__(
        self,
        predictor: PredictorBundle,
        *,
        maximum_interval_width_mmol: float,
    ) -> None:
        if predictor.contract_version != CONTRACT_VERSION:
            raise ValueError("predictor contract_version mismatch")
        if predictor.feature_version != FEATURE_VERSION:
            raise ValueError("predictor feature_version mismatch")
        if tuple(predictor.feature_names) != FEATURE_NAMES:
            raise ValueError("predictor feature_names mismatch")
        if maximum_interval_width_mmol <= 0:
            raise ValueError("maximum interval width must be positive")
        self.predictor = predictor
        self.maximum_interval_width_mmol = maximum_interval_width_mmol

    def predict(self, contract: CgmDataContract, at: datetime) -> PredictionResponse:
        feature_result = features_at(contract, at)
        target_at = at + contract.config.label_horizon
        if not feature_result.available:
            return PredictionResponse(
                status="unavailable",
                reason=feature_result.reason,
                at=at,
                target_at=target_at,
                contract_version=CONTRACT_VERSION,
                feature_version=FEATURE_VERSION,
                model_id=self.predictor.model_id,
            )
        values = feature_result.values or ()
        # U7-9: bundle s 90 % ho vrátí v jednom průchodu (stejný bod a 80 %);
        # jiný prediktor (protokol vrací trojici) ⇒ 90 % = None.
        predict_90 = getattr(self.predictor, "predict_with_interval_90", None)
        if callable(predict_90):
            point, low, high, raw_low90, raw_high90 = predict_90(values)
        else:
            point, low, high = self.predictor.predict(values)
            raw_low90 = raw_high90 = None
        if not all(math.isfinite(float(value)) for value in (point, low, high)):
            return PredictionResponse(
                status="unavailable",
                reason="non_finite_model_output",
                at=at,
                target_at=target_at,
                contract_version=CONTRACT_VERSION,
                feature_version=FEATURE_VERSION,
                model_id=self.predictor.model_id,
            )
        if low > high:
            return PredictionResponse(
                status="unavailable",
                reason="crossing_prediction_interval",
                at=at,
                target_at=target_at,
                contract_version=CONTRACT_VERSION,
                feature_version=FEATURE_VERSION,
                model_id=self.predictor.model_id,
            )
        # The point model and quantile models are trained separately.  Frozen
        # non-crossing rearrangement orders the quantile models, but by itself
        # does not guarantee that their interval contains the separately fitted
        # point estimate.  Persist one internally coherent prediction tuple:
        # widen only as much as needed to include the unchanged point estimate.
        # This is a structural serving invariant, not outcome-driven
        # recalibration, and never narrows the frozen M3 interval.
        low = min(float(low), float(point))
        high = max(float(high), float(point))
        if high - low > self.maximum_interval_width_mmol:
            return PredictionResponse(
                status="unavailable",
                reason="prediction_interval_too_wide",
                at=at,
                target_at=target_at,
                contract_version=CONTRACT_VERSION,
                feature_version=FEATURE_VERSION,
                model_id=self.predictor.model_id,
            )
        low90, high90 = _valid_interval_90(raw_low90, raw_high90, low, high)
        return PredictionResponse(
            status="available",
            reason="model_prediction",
            at=at,
            target_at=target_at,
            contract_version=CONTRACT_VERSION,
            feature_version=FEATURE_VERSION,
            model_id=self.predictor.model_id,
            prediction_mmol=float(point),
            interval_low_mmol=float(low),
            interval_high_mmol=float(high),
            interval_90_low_mmol=low90,
            interval_90_high_mmol=high90,
        )


@lru_cache(maxsize=1)
def _shadow_serving_service() -> ModelAServingService:
    """Load the immutable shadow bundle once per API process.

    Shadow is an internal validation path, not user-facing serving, so it may
    load the deliberately unapproved registry bundle.  This exception does not
    mutate the manifest and is intentionally confined to this module-level
    shadow entry point.
    """

    registry_root = Path(
        os.environ.get("MODEL_A_REGISTRY_ROOT", str(DEFAULT_MODEL_REGISTRY_ROOT))
    )
    model_id = os.environ.get("MODEL_A_MODEL_ID", DEFAULT_SHADOW_MODEL_ID)
    maximum_width = float(
        os.environ.get(
            "MODEL_A_MAXIMUM_INTERVAL_WIDTH_MMOL",
            str(DEFAULT_MAXIMUM_INTERVAL_WIDTH_MMOL),
        )
    )
    predictor = LightGbmPredictorBundle.from_directory(
        registry_root / model_id,
        require_serving_approved=False,
    )
    return ModelAServingService(
        predictor,
        maximum_interval_width_mmol=maximum_width,
    )


def infer(contract: CgmDataContract, at: datetime) -> PredictionResponse:
    """Internal shadow entry point; never exposes an unapproved model to UI."""

    return _shadow_serving_service().predict(contract, at)
