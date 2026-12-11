"""Filesystem model-registry staging primitives for Model A.

This module does not activate or deploy a model.  It only writes immutable,
verified bundles to a caller-provided staging directory with complete
provenance.  Production activation deliberately remains an external M4 gate.
"""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Mapping

from services.artifact_io import canonical_json, verified_atomic_write
from services.cgm_data_contract import CONTRACT_VERSION
from services.model_a_features import FEATURE_NAMES, FEATURE_VERSION


REGISTRY_SCHEMA_VERSION = "model-a-registry-v1"
_MODEL_ID = re.compile(r"^[a-z0-9][a-z0-9._-]{2,79}$")
REQUIRED_PROVENANCE = (
    "model_id",
    "contract_version",
    "feature_version",
    "feature_names",
    "dataset_hash",
    "split_manifest_hash",
    "trained_at",
    "training_metrics",
    "calibration",
)


def _artifact_sha256(payload: bytes) -> str:
    return f"sha256:{sha256(payload).hexdigest()}"


def validate_manifest(manifest: Mapping) -> None:
    missing = [field for field in REQUIRED_PROVENANCE if field not in manifest]
    if missing:
        raise ValueError(f"missing model provenance: {', '.join(missing)}")
    if not _MODEL_ID.fullmatch(str(manifest["model_id"])):
        raise ValueError("invalid model_id")
    if manifest["contract_version"] != CONTRACT_VERSION:
        raise ValueError("model contract_version does not match runtime contract")
    if manifest["feature_version"] != FEATURE_VERSION:
        raise ValueError("model feature_version does not match runtime features")
    if tuple(manifest.get("feature_names", ())) != FEATURE_NAMES:
        raise ValueError("model feature_names do not match runtime features")
    if manifest.get("serving_approved") is not False:
        raise ValueError("staged skeleton bundles must set serving_approved=false")
    for field in ("dataset_hash", "split_manifest_hash"):
        if not str(manifest[field]).startswith("sha256:"):
            raise ValueError(f"{field} must be a sha256 provenance value")


def stage_bundle(
    registry_root: Path,
    *,
    manifest: Mapping,
    artifacts: Mapping[str, bytes],
) -> Path:
    """Write an immutable unapproved bundle and verify every artifact hash."""

    if not artifacts:
        raise ValueError("model bundle has no artifacts")
    normalized_artifacts = {}
    for name, payload in artifacts.items():
        path = Path(name)
        if path.name != name or path.is_absolute() or name.startswith("."):
            raise ValueError(f"unsafe model artifact name: {name!r}")
        normalized_artifacts[name] = bytes(payload)

    complete = dict(manifest)
    complete["registry_schema_version"] = REGISTRY_SCHEMA_VERSION
    complete["serving_approved"] = False
    complete["artifact_sha256"] = {
        name: _artifact_sha256(payload)
        for name, payload in sorted(normalized_artifacts.items())
    }
    validate_manifest(complete)
    model_dir = registry_root / str(complete["model_id"])
    manifest_path = model_dir / "manifest.json"
    manifest_payload = canonical_json(complete)
    if manifest_path.exists():
        if manifest_path.read_bytes() == manifest_payload and all(
            (model_dir / name).exists() and (model_dir / name).read_bytes() == payload
            for name, payload in normalized_artifacts.items()
        ):
            return model_dir
        raise FileExistsError(f"immutable model_id already exists: {complete['model_id']}")
    for name, payload in sorted(normalized_artifacts.items()):
        verified_atomic_write(model_dir / name, payload)
    verified_atomic_write(manifest_path, manifest_payload)
    loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
    validate_manifest(loaded)
    for name, expected in loaded["artifact_sha256"].items():
        if _artifact_sha256((model_dir / name).read_bytes()) != expected:
            raise OSError(f"model artifact verification failed: {name}")
    return model_dir
