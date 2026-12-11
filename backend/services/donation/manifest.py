"""F9: ``manifest.json``, ``meta.json``, otisky (spec §5.4, §5.5). ČISTÉ funkce.

⛔ Žádný skutečný čas vytvoření (jen posunuté období). ``schema_sha256`` viz
``backend/contracts/donation/v1/README.md``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from services.donation import EXPORTER_VERSION, FORMAT_VERSION
from services.donation.kategorie import KATEGORIE, NAZVY_JIDEL_OBSAZENY
from services.donation.nightscout import pocet_zaznamu
from services.glucose_stats import MGDL_PER_MMOL

KONTRAKTY_V1 = Path(__file__).resolve().parents[2] / "contracts" / "donation" / "v1"

JEDNOTKY = {
    "sgv": "mg/dL",
    "gb_mmol": "mmol/L",
    "insulin": "U",
    "carbs": "g",
    "fat": "g",
    "protein": "g",
    "gb_fiber": "g",
    "gb_kcal": "kcal",
    "carbratio": "g/U",
    "sens": "mmol/L/U",
    "target": "mmol/L",
    "dia": "h",
    "dia_min": "min",
    "utcOffset": "min",
    "date": "epoch_ms_shifted",
}


def json_bajty(obj: Any) -> bytes:
    """Deterministická serializace (seřazené klíče, UTF-8, ⛔ NaN)."""
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def schema_sha256(adresar: Path = KONTRAKTY_V1) -> str:
    radky = sorted(f"{p.name} {sha256_hex(p.read_bytes())}\n"
                   for p in adresar.glob("*.schema.json"))
    return sha256_hex("".join(radky).encode("utf-8"))


def postav_meta(*, pm, model, backend_version: Optional[str], coverage: dict,
                contact_email: Optional[str] = None) -> dict:
    """⭐ F9-S: ``contact`` JEN když dárce dobrovolně dal e-mail (opt-in) —
    jinak klíč v ``meta.json`` vůbec není (⛔ ``null``)."""
    meta = _meta(pm=pm, model=model, backend_version=backend_version, coverage=coverage)
    if contact_email:
        meta["contact"] = {"email": contact_email}
    return meta


def _meta(*, pm, model, backend_version: Optional[str], coverage: dict) -> dict:
    chybi = dict(sorted(model.meta_chybi.items()))
    if model.mobile_version is None:
        chybi.setdefault("mobile_version", "zadny_tep_zarizeni")
    if model.consent_text_sha256 is None:
        chybi.setdefault("consent_text_sha256", "text_neseedovan")
    return {
        "format_version": FORMAT_VERSION,
        "units": dict(JEDNOTKY),
        "conversion_factor": MGDL_PER_MMOL,
        "missing_is_not_zero": True,
        "dst_reveals_shift": True,
        "tz_history_known_since": pm.tz_history_known_since,
        "coverage": coverage,
        "dropped_rows_by_reason": dict(sorted(model.dropped.items())),
        "deleted_coverage": "soft_delete_only",
        "consent_receipt": {
            "purpose": "data_donation",
            "version": model.consent_version,
            "text_sha256": model.consent_text_sha256,
        },
        "categories": dict(sorted(pm.kategorie.items())),
        "exporter_version": EXPORTER_VERSION,
        "backend_version": backend_version,
        "mobile_version": model.mobile_version,
        "gb_meal_names": NAZVY_JIDEL_OBSAZENY,
        "gb_missing": chybi,
    }


def popis_souboru(soubory: dict[str, bytes], objekty: dict[str, Any]) -> list[dict]:
    return [
        {"path": n, "sha256": sha256_hex(b), "bytes": len(b),
         "records": pocet_zaznamu(objekty.get(n)) if n in objekty else None}
        for n, b in sorted(soubory.items())
    ]


def postav_manifest(*, kind: str, donation_id: str, donor_id: str, package_seq: int,
                    period: dict, kategorie: dict[str, bool], counts: dict[str, int],
                    files: list[dict], preview_sha256: Optional[str],
                    withdrawal_proof: str, recipients: list[dict],
                    backend_version: Optional[str],
                    household_id: Optional[str] = None) -> dict:
    """⭐ F9-S: ``household_id`` JEN když dárce sdílí označení rodiny —
    jinak klíč v manifestu vůbec není."""
    man = _manifest(kind=kind, donation_id=donation_id, donor_id=donor_id,
                    package_seq=package_seq, period=period, kategorie=kategorie, counts=counts,
                    files=files, preview_sha256=preview_sha256,
                    withdrawal_proof=withdrawal_proof, recipients=recipients,
                    backend_version=backend_version)
    if household_id:
        man["household_id"] = household_id
    return man


def _manifest(*, kind: str, donation_id: str, donor_id: str, package_seq: int,
              period: dict, kategorie: dict[str, bool], counts: dict[str, int],
              files: list[dict], preview_sha256: Optional[str],
              withdrawal_proof: str, recipients: list[dict],
              backend_version: Optional[str]) -> dict:
    return {
        "format": "glucobite-donation",
        "format_version": FORMAT_VERSION,
        "kind": kind,
        "schema_sha256": schema_sha256(),
        "donation_id": donation_id,
        "donor_id": donor_id,
        "package_seq": int(package_seq),
        "period": period,
        "time": {"basis": "utc_shifted_days_v1", "time_of_day": "exact_local",
                 "utc_offset": "real_at_event", "weekday_preserved": True},
        "categories_on": sorted(k for k, v in kategorie.items() if v and k in KATEGORIE),
        "categories_off": sorted(k for k in KATEGORIE if not kategorie.get(k)),
        "counts": dict(sorted(counts.items())),
        "files": files,
        "preview_sha256": preview_sha256,
        "withdrawal_proof": withdrawal_proof,
        "recipients": recipients,
        "versions": {"format": FORMAT_VERSION, "exporter": EXPORTER_VERSION,
                     "backend": backend_version},
        "missing_is_not_zero": True,
        "gb_meal_names": bool(NAZVY_JIDEL_OBSAZENY and kind == "data"),
    }
