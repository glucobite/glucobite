"""Leakage-safe adapters for MetaboNet and direct ShanghaiT1DM data.

The public MetaboNet parquet is large, so inventory aggregation is vectorised
and confirmatory evaluation loads only a deterministically selected set of
subjects from each study's already-published test partition.  No external
outcome participates in subject selection, model fitting, or calibration.

MetaboNet dates are de-identified device-local wall-clock values without a
per-row UTC offset.  They are represented as UTC for interval arithmetic only;
the assumption is recorded in every adapter result.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as pads
import pyarrow.parquet as pq

from services.cgm_data_contract import RawCgmReading
from services.public_data import PublicDataset, PublicSubject, sha256_file


METABONET_ADAPTER_VERSION = "metabonet-external-adapter-v1"
METABONET_PUBLIC_URL = "https://metabo-net.org/"
JAEB_PUBLIC_URL = "https://public.jaeb.org/datasets/diabetes"
SHANGHAI_URL = "https://doi.org/10.6084/m9.figshare.21600933"
UTC = timezone.utc


@dataclass(frozen=True)
class StudyPolicy:
    study: str
    role: str
    license_name: str
    license_url: str
    reason: str

    @property
    def eligible_external(self) -> bool:
        return self.role == "independent_external"


_JAEB_TERMS = "JAEB public dataset terms (attribution required)"
_JAEB_STUDIES = (
    "CTR3",
    "DCLP3",
    "DCLP5",
    "Flair",
    "IOBP2",
    "Loop",
    "PEDAP",
    "ReplaceBG",
)
STUDY_POLICIES: dict[str, StudyPolicy] = {
    study: StudyPolicy(
        study=study,
        role="independent_external",
        license_name=_JAEB_TERMS,
        license_url=JAEB_PUBLIC_URL,
        reason=(
            "MetaboNet reports formal JAEB redistribution approval; the "
            "underlying public-dataset terms require attribution."
        ),
    )
    for study in _JAEB_STUDIES
}
STUDY_POLICIES.update(
    {
        "BrisT1D": StudyPolicy(
            "BrisT1D",
            "independent_external",
            "CC BY 4.0",
            "https://creativecommons.org/licenses/by/4.0/",
            "Independent public study.",
        ),
        "ShanghaiT1DM": StudyPolicy(
            "ShanghaiT1DM",
            "duplicate_direct_source",
            "CC BY 4.0",
            SHANGHAI_URL,
            (
                "The direct Excel release is evaluated instead; the MetaboNet "
                "copy is excluded to prevent duplicate-source counting."
            ),
        ),
        "T1D-UOM": StudyPolicy(
            "T1D-UOM",
            "independent_external",
            "CC BY 4.0",
            "https://creativecommons.org/licenses/by/4.0/",
            "Independent public study.",
        ),
        "AZT1D": StudyPolicy(
            "AZT1D",
            "excluded_training_leakage",
            "CC BY 4.0",
            "https://data.mendeley.com/datasets/gk9m674wcx/1",
            "Excluded because the frozen point and interval models were fit on AZT1D development data.",
        ),
        "HUPA-UCM": StudyPolicy(
            "HUPA-UCM",
            "excluded_proxy_leakage",
            "CC BY 4.0",
            "https://data.mendeley.com/datasets/3hbcscwz44/1",
            "Excluded because HUPA-UCM was already used as an M3 proxy.",
        ),
        "OhioT1DM": StudyPolicy(
            "OhioT1DM",
            "excluded_dua_not_authorized",
            "DUA-restricted",
            "https://webpages.charlotte.edu/rbunescu/data/ohiot1dm/",
            (
                "The MetaboNet paper classifies OhioT1DM as DUA-restricted; "
                "no project-specific DUA authorization was supplied."
            ),
        ),
    }
)


def policy_for(study: str) -> StudyPolicy:
    try:
        return STUDY_POLICIES[study]
    except KeyError as exc:
        raise ValueError(f"unreviewed MetaboNet study: {study}") from exc


def _safe_pct(numerator: int, denominator: int) -> float:
    return round(100.0 * numerator / denominator, 4) if denominator else 0.0


def inventory_metabonet(path: Path) -> dict:
    """Stream a deterministic, outcome-agnostic inventory of the parquet."""

    parquet = pq.ParquetFile(path)
    counts: Counter[str] = Counter()
    test_counts: Counter[str] = Counter()
    subjects: dict[str, set[str]] = defaultdict(set)
    test_subjects: dict[str, set[str]] = defaultdict(set)
    devices: dict[str, Counter[str]] = defaultdict(Counter)
    starts: dict[str, datetime] = {}
    ends: dict[str, datetime] = {}
    split_flags: dict[str, Counter[str]] = defaultdict(Counter)
    test_flags: dict[str, Counter[str]] = defaultdict(Counter)
    fractional_values: Counter[str] = Counter()

    columns = (
        "CGM",
        "source_file",
        "id",
        "date",
        "cgm_device",
        "is_test",
        "subject_split_across_traintest",
    )
    for batch in parquet.iter_batches(batch_size=1_048_576, columns=columns):
        valid = batch.filter(pc.is_valid(batch.column(0)))
        if valid.num_rows == 0:
            continue
        table = pa.Table.from_batches([valid])
        for row in table.group_by("source_file").aggregate(
            [("CGM", "count"), ("date", "min"), ("date", "max")]
        ).to_pylist():
            study = row["source_file"]
            counts[study] += row["CGM_count"]
            start, end = row["date_min"], row["date_max"]
            if start is not None and (
                study not in starts or start < starts[study]
            ):
                starts[study] = start
            if end is not None and (study not in ends or end > ends[study]):
                ends[study] = end

        for row in table.select(("source_file", "id")).group_by(
            ("source_file", "id")
        ).aggregate([("id", "count")]).to_pylist():
            subjects[row["source_file"]].add(row["id"])

        test_table = table.filter(pc.equal(table["is_test"], True))
        if test_table.num_rows:
            for row in test_table.group_by("source_file").aggregate(
                [("CGM", "count")]
            ).to_pylist():
                test_counts[row["source_file"]] += row["CGM_count"]
            for row in test_table.select(("source_file", "id")).group_by(
                ("source_file", "id")
            ).aggregate([("id", "count")]).to_pylist():
                test_subjects[row["source_file"]].add(row["id"])

        for row in table.select(("source_file", "cgm_device")).group_by(
            ("source_file", "cgm_device")
        ).aggregate([("source_file", "count")]).to_pylist():
            devices[row["source_file"]][str(row["cgm_device"])] += row[
                "source_file_count"
            ]
        for field_name, target in (
            ("is_test", test_flags),
            ("subject_split_across_traintest", split_flags),
        ):
            for row in table.select(("source_file", field_name)).group_by(
                ("source_file", field_name)
            ).aggregate([("source_file", "count")]).to_pylist():
                target[row["source_file"]][str(row[field_name])] += row[
                    "source_file_count"
                ]

        fractional = table.filter(
            pc.not_equal(
                pc.subtract(table["CGM"], pc.floor(table["CGM"])),
                0.0,
            )
        )
        if fractional.num_rows:
            for row in fractional.group_by("source_file").aggregate(
                [("CGM", "count")]
            ).to_pylist():
                fractional_values[row["source_file"]] += row["CGM_count"]

    studies = {}
    for study in sorted(counts):
        policy = policy_for(study)
        studies[study] = {
            "valid_cgm_row_count": counts[study],
            "test_cgm_row_count": test_counts[study],
            "subject_count": len(subjects[study]),
            "test_subject_count": len(test_subjects[study]),
            "test_subject_ids": sorted(test_subjects[study]),
            "start": starts[study].isoformat(sep=" "),
            "end": ends[study].isoformat(sep=" "),
            "devices": dict(sorted(devices[study].items())),
            "fractional_cgm_value_count": fractional_values[study],
            "fractional_cgm_value_pct": _safe_pct(
                fractional_values[study], counts[study]
            ),
            "is_test_counts": dict(sorted(test_flags[study].items())),
            "subject_split_across_traintest_counts": dict(
                sorted(split_flags[study].items())
            ),
            "policy": {
                "role": policy.role,
                "license_name": policy.license_name,
                "license_url": policy.license_url,
                "reason": policy.reason,
            },
        }

    return {
        "adapter_version": METABONET_ADAPTER_VERSION,
        "path_name": path.name,
        "file_size_bytes": path.stat().st_size,
        "file_sha256": sha256_file(path),
        "parquet_row_count": parquet.metadata.num_rows,
        "parquet_row_group_count": parquet.metadata.num_row_groups,
        "valid_cgm_row_count": sum(counts.values()),
        "study_count": len(studies),
        "studies": studies,
        "hard_exclusions": {
            study: policy.role
            for study, policy in sorted(STUDY_POLICIES.items())
            if not policy.eligible_external
        },
        "public_test_partition_only": True,
        "outcome_used_for_selection": False,
    }


def select_subject_ids(
    inventory: Mapping,
    study: str,
    *,
    maximum: int,
) -> tuple[str, ...]:
    """Select external test subjects by frozen hash, never by outcomes."""

    policy = policy_for(study)
    if not policy.eligible_external:
        raise ValueError(f"{study} is not eligible external data: {policy.role}")
    ids = inventory["studies"][study]["test_subject_ids"]
    source_hash = inventory["file_sha256"]
    ranked = sorted(
        ids,
        key=lambda subject_id: (
            sha256(
                (
                    f"{METABONET_ADAPTER_VERSION}|{source_hash}|"
                    f"{study}|test|{subject_id}"
                ).encode("utf-8")
            ).hexdigest(),
            subject_id,
        ),
    )
    return tuple(sorted(ranked[:maximum]))


def _source_for_device(device: object) -> str:
    normalized = str(device or "").strip().lower()
    if "libre" in normalized or "abbott" in normalized:
        return "libre_public_metabonet"
    if "dexcom" in normalized or normalized in {"g4", "g5", "g6", "g7"}:
        return "dexcom_public_metabonet"
    if "guardian" in normalized or "medtronic" in normalized:
        return "guardian_public_metabonet"
    return "cgm_public_metabonet"


def _aware_proxy(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def load_metabonet_study(
    path: Path,
    *,
    study: str,
    subject_ids: Sequence[str],
    source_sha256: str,
) -> PublicDataset:
    """Load selected rows from one independent study's public test partition."""

    policy = policy_for(study)
    if not policy.eligible_external:
        raise ValueError(f"refusing excluded study {study}: {policy.role}")
    if not subject_ids:
        raise ValueError(f"no selected subjects for {study}")

    dataset = pads.dataset(path, format="parquet")
    predicate = (
        (pads.field("source_file") == study)
        & pads.field("id").isin(list(subject_ids))
        & (pads.field("is_test") == True)  # noqa: E712  # pyarrow výrazový filtr (pads.field) — `== True` se překládá do predikátu, `if` ne
        & pads.field("CGM").is_valid()
    )
    table = dataset.to_table(
        columns=[
            "CGM",
            "date",
            "id",
            "cgm_device",
            "subject_split_across_traintest",
        ],
        filter=predicate,
    )
    if table.num_rows == 0:
        raise ValueError(f"no test CGM rows loaded for {study}")
    table = table.sort_by((("id", "ascending"), ("date", "ascending")))
    rows = table.to_pylist()

    by_subject: dict[str, list[RawCgmReading]] = defaultdict(list)
    devices: dict[str, Counter[str]] = defaultdict(Counter)
    split_flags: dict[str, set[bool]] = defaultdict(set)
    for row_index, row in enumerate(rows):
        subject_id = str(row["id"])
        timestamp = _aware_proxy(row["date"])
        value = float(row["CGM"])
        if not math.isfinite(value):
            continue
        device = row["cgm_device"]
        source = _source_for_device(device)
        device_key = str(device or "<unknown>")
        reading_digest = sha256(
            (
                f"{study}|{subject_id}|{timestamp.isoformat()}|"
                f"{value:.9f}|{device_key}|{row_index}"
            ).encode("utf-8")
        ).hexdigest()[:20]
        by_subject[subject_id].append(
            RawCgmReading(
                reading_id=f"metabonet|{study}|{subject_id}|{reading_digest}",
                value=value / 18.0,
                timestamp=timestamp,
                available_at=timestamp,
                source=source,
                sensor_serial=f"{study}:{subject_id}:{device_key}",
            )
        )
        devices[subject_id][device_key] += 1
        split_flags[subject_id].add(
            bool(row["subject_split_across_traintest"])
        )

    missing = sorted(set(subject_ids) - set(by_subject))
    if missing:
        raise AssertionError(f"selected subjects without test rows in {study}: {missing}")
    subjects = tuple(
        PublicSubject(
            dataset_id=f"metabonet-{study.lower()}",
            subject_id=subject_id,
            timezone_name="UTC",
            cgm=tuple(
                sorted(
                    readings,
                    key=lambda item: (item.timestamp, str(item.reading_id)),
                )
            ),
            metadata={
                "source_study": study,
                "partition": "published is_test=true only",
                "cgm_input": (
                    "MetaboNet harmonized CGM with missing values preserved; "
                    "adapter performs no interpolation or imputation"
                ),
                "available_at_assumption": "measurement timestamp",
                "timezone_assumption": (
                    "de-identified device-local time represented as UTC proxy"
                ),
                "devices": dict(sorted(devices[subject_id].items())),
                "subject_split_across_traintest": sorted(
                    split_flags[subject_id]
                ),
            },
        )
        for subject_id, readings in sorted(by_subject.items())
    )
    selection_payload = json.dumps(
        {
            "adapter_version": METABONET_ADAPTER_VERSION,
            "source_sha256": source_sha256,
            "study": study,
            "partition": "is_test=true",
            "subject_ids": sorted(subject_ids),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return PublicDataset(
        dataset_id=f"metabonet-{study.lower()}",
        version="MetaboNet-2026-public",
        license_spdx=policy.license_name,
        source_url=METABONET_PUBLIC_URL,
        source_sha256=source_sha256,
        subjects=subjects,
        metadata={
            "source_study": study,
            "selection_sha256": sha256(selection_payload).hexdigest(),
            "selected_subject_count": len(subjects),
            "selected_test_cgm_row_count": sum(
                len(subject.cgm) for subject in subjects
            ),
            "license_url": policy.license_url,
            "license_reason": policy.reason,
            "external_tuning_performed": False,
        },
    )


def _combined_files_sha256(paths: Iterable[Path]) -> str:
    digest = sha256()
    for path in sorted(paths, key=lambda item: item.name):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
        digest.update(b"\n")
    return digest.hexdigest()


def load_shanghai_t1dm(root: Path) -> PublicDataset:
    """Load the direct CC BY 4.0 ShanghaiT1DM Excel release."""

    import pandas as pd

    paths = sorted(
        path
        for path in root.iterdir()
        if path.is_file()
        and path.suffix.lower() in {".xls", ".xlsx"}
        and not path.name.startswith("~$")
    )
    if not paths:
        raise FileNotFoundError(f"no ShanghaiT1DM Excel files below {root}")
    by_subject: dict[str, list[RawCgmReading]] = defaultdict(list)
    by_subject_files: dict[str, list[str]] = defaultdict(list)
    timezone_name = "Asia/Shanghai"
    for path in paths:
        subject_id = path.name.split("_", 1)[0]
        frame = pd.read_excel(path)
        date_column = next(
            column for column in frame.columns if str(column).strip() == "Date"
        )
        cgm_column = next(
            column
            for column in frame.columns
            if str(column).strip().lower().startswith("cgm")
        )
        by_subject_files[subject_id].append(path.name)
        for row_index, (date_value, cgm_value) in enumerate(
            zip(frame[date_column], frame[cgm_column]), start=2
        ):
            if pd.isna(date_value) or pd.isna(cgm_value):
                continue
            timestamp = pd.Timestamp(date_value).to_pydatetime()
            timestamp = timestamp.replace(
                tzinfo=ZoneInfo(timezone_name)
            ).astimezone(UTC)
            value = float(cgm_value)
            if not math.isfinite(value):
                continue
            by_subject[subject_id].append(
                RawCgmReading(
                    reading_id=(
                        f"shanghai-t1dm|{subject_id}|{path.stem}|{row_index}"
                    ),
                    value=value / 18.0,
                    timestamp=timestamp,
                    available_at=timestamp,
                    source="libre_public_shanghai_t1dm",
                    sensor_serial=f"{subject_id}:{path.stem}",
                )
            )

    subjects = tuple(
        PublicSubject(
            dataset_id="shanghai-t1dm-direct",
            subject_id=subject_id,
            timezone_name=timezone_name,
            cgm=tuple(
                sorted(
                    readings,
                    key=lambda item: (item.timestamp, str(item.reading_id)),
                )
            ),
            metadata={
                "source_files": sorted(by_subject_files[subject_id]),
                "cgm_input": "direct 15-minute CGM; no interpolation",
                "available_at_assumption": "measurement timestamp",
                "timezone_assumption": "Asia/Shanghai from collection location",
            },
        )
        for subject_id, readings in sorted(by_subject.items())
    )
    return PublicDataset(
        dataset_id="shanghai-t1dm-direct",
        version="Figshare-version-5",
        license_spdx="CC-BY-4.0",
        source_url=SHANGHAI_URL,
        source_sha256=_combined_files_sha256(paths),
        subjects=subjects,
        metadata={
            "doi": "10.6084/m9.figshare.21600933",
            "source_file_count": len(paths),
            "direct_source_preferred_over_metabonet_copy": True,
        },
    )


def exact_cross_study_day_duplicates(
    datasets: Sequence[PublicDataset],
    *,
    minimum_points: int = 100,
) -> dict:
    """Detect exact CGM-day reuse without relying on study-scoped IDs.

    The digest excludes the calendar date and encodes elapsed seconds plus CGM
    values, so an exactly copied day remains detectable after a whole-day date
    shift.  This cannot prove that anonymized IDs with non-overlapping days are
    different people; that residual limitation is reported explicitly.
    """

    by_digest: dict[str, list[str]] = defaultdict(list)
    checked_days = 0
    for dataset in sorted(datasets, key=lambda item: item.dataset_id):
        for subject in sorted(dataset.subjects, key=lambda item: item.subject_key):
            days: dict[str, list[RawCgmReading]] = defaultdict(list)
            for reading in subject.cgm:
                days[reading.timestamp.date().isoformat()].append(reading)
            for _, readings in sorted(days.items()):
                if len(readings) < minimum_points:
                    continue
                ordered = sorted(
                    readings,
                    key=lambda item: (item.timestamp, str(item.reading_id)),
                )
                origin = ordered[0].timestamp
                payload = "\n".join(
                    f"{int((item.timestamp-origin).total_seconds())}|{item.value:.6f}"
                    for item in ordered
                ).encode("utf-8")
                digest = sha256(payload).hexdigest()
                by_digest[digest].append(subject.subject_key)
                checked_days += 1

    collisions = []
    for digest, subject_keys in sorted(by_digest.items()):
        unique = sorted(set(subject_keys))
        studies = {key.split(":", 1)[0] for key in unique}
        if len(studies) > 1:
            collisions.append(
                {
                    "day_fingerprint_sha256": digest,
                    "subject_keys": unique,
                }
            )
    return {
        "minimum_points_per_day": minimum_points,
        "checked_day_count": checked_days,
        "cross_study_exact_duplicate_day_count": len(collisions),
        "collisions": collisions,
        "residual_identity_limit": (
            "Exact duplicate days are detectable; anonymized subjects with "
            "non-overlapping days cannot be proven disjoint from CGM alone."
        ),
    }


def subject_day_fingerprints(
    dataset: PublicDataset,
    *,
    minimum_points: int = 100,
) -> tuple[dict, ...]:
    """Return compact, date-shift-resistant day fingerprints for one dataset."""

    output = []
    for subject in sorted(dataset.subjects, key=lambda item: item.subject_key):
        days: dict[str, list[RawCgmReading]] = defaultdict(list)
        for reading in subject.cgm:
            days[reading.timestamp.date().isoformat()].append(reading)
        for local_date, readings in sorted(days.items()):
            if len(readings) < minimum_points:
                continue
            ordered = sorted(
                readings,
                key=lambda item: (item.timestamp, str(item.reading_id)),
            )
            origin = ordered[0].timestamp
            payload = "\n".join(
                f"{int((item.timestamp-origin).total_seconds())}|{item.value:.6f}"
                for item in ordered
            ).encode("utf-8")
            output.append(
                {
                    "fingerprint_sha256": sha256(payload).hexdigest(),
                    "subject_key": subject.subject_key,
                    "local_date": local_date,
                    "point_count": len(ordered),
                }
            )
    return tuple(output)
