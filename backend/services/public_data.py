"""Adapters from public T1D datasets to the frozen CGM contract.

The adapters deliberately keep raw public data outside the Python package.  They
return in-memory ``RawCgmReading`` objects consumed by ``cgm-contract-v2`` and a
small, explicit insulin-event stream for the M2 IOB ablation.

No public adapter interpolates CGM.  In particular, the HUPA-UCM preprocessed
glucose column is intentionally ignored because the dataset authors filled its
5-minute grid by linear interpolation.  Raw Libre history/scan records are used
instead.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
import zipfile
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from services.cgm_data_contract import RawCgmReading


PUBLIC_ADAPTER_VERSION = "public-data-adapter-v1"
UTC = timezone.utc
# ⭐ B7 (2. 10. 2026): GLOBÁLNÍ VERZE parametrů IOB (= hodnoty před B7, `iob_service.INSULIN_SUBTYPE_PARAMS`) — vědomě, výzkumný model / featury natrénovaného bundlu; ⛔ ne per-uživatelské `user_iob_settings` (runbook B7.5).
MAX_IOB_DIA = timedelta(minutes=300)


@dataclass(frozen=True)
class InsulinEvent:
    """One delivered rapid-insulin amount known at a point in time."""

    event_id: str
    timestamp: datetime
    available_at: datetime
    amount_units: float
    delivery_kind: str
    insulin_subtype: str = "novorapid"


@dataclass(frozen=True)
class CoverageInterval:
    """Closed interval in which a complete delivered-insulin stream exists."""

    start: datetime
    end: datetime

    def covers_iob_at(self, at: datetime, *, dia: timedelta = MAX_IOB_DIA) -> bool:
        return self.start <= at - dia and at <= self.end


@dataclass(frozen=True)
class PublicSubject:
    dataset_id: str
    subject_id: str
    timezone_name: str
    cgm: tuple[RawCgmReading, ...]
    insulin: tuple[InsulinEvent, ...] = ()
    insulin_coverage: tuple[CoverageInterval, ...] = ()
    metadata: Mapping[str, object] = field(default_factory=dict)

    @property
    def subject_key(self) -> str:
        return f"{self.dataset_id}:{self.subject_id}"


@dataclass(frozen=True)
class PublicDataset:
    dataset_id: str
    version: str
    license_spdx: str
    source_url: str
    source_sha256: str
    subjects: tuple[PublicSubject, ...]
    metadata: Mapping[str, object] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        payload = {
            "adapter_version": PUBLIC_ADAPTER_VERSION,
            "dataset_id": self.dataset_id,
            "dataset_version": self.version,
            "license_spdx": self.license_spdx,
            "source_sha256": self.source_sha256,
            "subjects": [
                {
                    "subject_key": subject.subject_key,
                    "cgm_count": len(subject.cgm),
                    "insulin_count": len(subject.insulin),
                    "insulin_coverage": [
                        [
                            _iso(interval.start),
                            _iso(interval.end),
                        ]
                        for interval in subject.insulin_coverage
                    ],
                }
                for subject in sorted(self.subjects, key=lambda item: item.subject_key)
            ],
        }
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return f"sha256:{sha256(encoded).hexdigest()}"

    # ⚖️ INT12 (V6-C, 2026-09-26): ``fingerprint`` výše ZŮSTÁVÁ beze změny.
    # Není to jen „značka dat" — přes ``combined_dataset_fingerprint`` je
    # semínkem pořadí osob v ``public_backtest._subject_rank`` ⇒ určuje, KDO
    # je v zapečetěném holdoutu. Jeho změna by holdout přeházela (dřív
    # zapečetění lidé by se ocitli ve vývoji = otevřený holdout). Otisk
    # skutečných HODNOT je proto samostatný (``content_fingerprint``) a jde do
    # reportů vedle něj. Převod rolí na nový otisk = rozhodnutí majitele.

    @property
    def content_fingerprint(self) -> str:
        """Otisk parsovaného OBSAHU (každá CGM hodnota, čas, zdroj, inzulin).

        Změní se při změně jediné hodnoty (např. 100 → 200 mg/dl v CSV), na
        rozdíl od ``fingerprint`` (hash archivu + počty)."""

        subjects = []
        for subject in sorted(self.subjects, key=lambda item: item.subject_key):
            digest = sha256()
            for reading in subject.cgm:
                row = [
                    "cgm", str(reading.reading_id), float(reading.value),
                    _iso(reading.timestamp), reading.source, reading.sensor_serial,
                    bool(reading.is_calibration), bool(reading.is_deleted),
                    _iso(reading.available_at) if reading.available_at is not None else None,
                ]
                digest.update(_canonical_row(row))
            for event in subject.insulin:
                row = [
                    "insulin", str(event.event_id), _iso(event.timestamp),
                    _iso(event.available_at), float(event.amount_units),
                    event.delivery_kind, event.insulin_subtype,
                ]
                digest.update(_canonical_row(row))
            for interval in subject.insulin_coverage:
                digest.update(_canonical_row(
                    ["coverage", _iso(interval.start), _iso(interval.end)]
                ))
            subjects.append({
                "subject_key": subject.subject_key,
                "timezone_name": subject.timezone_name,
                "parsed_content_sha256": digest.hexdigest(),
            })
        payload = {
            "content_fingerprint_version": CONTENT_FINGERPRINT_VERSION,
            "adapter_version": PUBLIC_ADAPTER_VERSION,
            "dataset_id": self.dataset_id,
            "dataset_version": self.version,
            "subjects": subjects,
        }
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        return f"sha256:{sha256(encoded).hexdigest()}"


CONTENT_FINGERPRINT_VERSION = "parsed-cgm-insulin-coverage-v1"


def _canonical_row(row: list) -> bytes:
    # NaN/inf se zapíší deterministicky („NaN") — otisk nesmí shodit běh.
    return json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _local_to_utc(value: str, formats: Sequence[str], timezone_name: str) -> datetime:
    stripped = value.strip()
    for candidate in formats:
        try:
            parsed = datetime.strptime(stripped, candidate)  # noqa: DTZ007  # parsuje razítka veřejného datasetu, která zónu neobsahují; hodnoty se dál používají jen relativně (offsety v rámci studie)
        except ValueError:
            continue
        return parsed.replace(tzinfo=ZoneInfo(timezone_name)).astimezone(UTC)
    raise ValueError(f"unsupported local timestamp: {value!r}")


def _normal_header(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_value = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", ascii_value.strip().lower())


def _float_or_none(value: str | None) -> float | None:
    stripped = (value or "").strip().replace(",", ".")
    if not stripped:
        return None
    try:
        return float(stripped)
    except ValueError:
        return None


def _decode_csv(path: Path) -> str:
    payload = path.read_bytes()
    try:
        return payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        return payload.decode("cp1252")


def _coverage_intervals(
    timestamps: Iterable[datetime],
    *,
    max_gap: timedelta = timedelta(minutes=10),
) -> tuple[CoverageInterval, ...]:
    ordered = sorted(set(timestamps))
    if not ordered:
        return ()
    result: list[CoverageInterval] = []
    start = previous = ordered[0]
    for timestamp in ordered[1:]:
        if timestamp - previous > max_gap:
            result.append(CoverageInterval(start, previous))
            start = timestamp
        previous = timestamp
    result.append(CoverageInterval(start, previous))
    return tuple(result)


def _read_hupa_libre(path: Path, subject_id: str) -> list[RawCgmReading]:
    text = _decode_csv(path)
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return []
    header_index = next(
        (
            index
            for index, line in enumerate(lines)
            if "tipo de registro" in line.lower()
        ),
        None,
    )
    if header_index is None:
        raise ValueError(f"HUPA Libre header not found: {path}")
    header = lines[header_index]
    delimiter = max((";", "\t", ","), key=header.count)
    reader = csv.DictReader(lines[header_index:], delimiter=delimiter)
    readings: list[RawCgmReading] = []
    for row_index, original in enumerate(reader, start=header_index + 2):
        row = {_normal_header(key): value for key, value in original.items() if key}
        record_type = (row.get("tipo de registro") or "").strip()
        if record_type not in {"0", "1"}:
            continue
        historic = _float_or_none(
            row.get("historico glucosa (mg/dl)")
            or row.get("historial de glucosa mg/dl")
        )
        scanned = _float_or_none(
            row.get("glucosa leida (mg/dl)")
            or row.get("escaneo de glucosa mg/dl")
        )
        value_mgdl = historic if record_type == "0" else scanned
        if value_mgdl is None:
            continue
        timestamp = _local_to_utc(
            row.get("hora") or row.get("sello de tiempo del dispositivo") or "",
            (
                "%Y/%m/%d %H:%M",
                "%d/%m/%Y %H:%M",
                "%d/%m/%y %H:%M",
                "%d-%m-%Y %H:%M",
                "%d-%m-%y %H:%M",
                "%Y-%m-%d %H:%M:%S",
            ),
            "Europe/Madrid",
        )
        raw_id = (row.get("id") or str(row_index)).strip()
        readings.append(
            RawCgmReading(
                reading_id=(
                    f"hupa-ucm|{subject_id}|{path.stem}|{raw_id}|{record_type}"
                ),
                value=value_mgdl / 18.0,
                timestamp=timestamp,
                available_at=timestamp,
                source="libre_public_hupa_ucm",
                # Libre exports do not expose a usable serial in these files.
                # Namespace by subject and let the shared contract split gaps;
                # this also deduplicates overlapping repeated exports.
                sensor_serial=subject_id,
            )
        )
    return readings


def _read_hupa_insulin(
    path: Path,
    subject_id: str,
    *,
    pump_subject: bool,
) -> tuple[list[InsulinEvent], list[datetime]]:
    """Read author-preprocessed insulin, never the interpolated CGM column.

    The HUPA-UCM paper defines ``basal_rate`` as insulin delivered in each
    5-minute interval.  Basal is included only for subjects with a raw pump
    export; otherwise it may represent long-acting injections and is not rapid
    IOB.  Complete IOB coverage is also restricted to pump subjects.
    """

    events: list[InsulinEvent] = []
    coverage: list[datetime] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        for row_index, row in enumerate(reader, start=2):
            timestamp = _local_to_utc(
                row.get("time") or "",
                ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"),
                "Europe/Madrid",
            )
            if pump_subject:
                coverage.append(timestamp)
                basal = _float_or_none(row.get("basal_rate"))
                if basal is not None and basal > 0:
                    events.append(
                        InsulinEvent(
                            event_id=f"hupa-ucm|{subject_id}|basal|{row_index}",
                            timestamp=timestamp,
                            available_at=timestamp,
                            amount_units=basal,
                            delivery_kind="basal_interval",
                        )
                    )
            bolus = _float_or_none(row.get("bolus_volume_delivered"))
            if bolus is not None and bolus > 0:
                events.append(
                    InsulinEvent(
                        event_id=f"hupa-ucm|{subject_id}|bolus|{row_index}",
                        timestamp=timestamp,
                        available_at=timestamp,
                        amount_units=bolus,
                        delivery_kind="bolus",
                    )
                )
    return events, coverage


def load_hupa_ucm(
    *,
    raw_root: Path,
    preprocessed_root: Path,
    source_archive: Path,
) -> PublicDataset:
    """Load HUPA-UCM V1 from raw Libre plus preprocessed insulin files."""

    libre_paths = sorted(raw_root.glob("*/free_style_sensor/*.csv"))
    if not libre_paths:
        raise FileNotFoundError(f"no HUPA Libre files found below {raw_root}")
    pump_subjects = {
        path.parts[-3]
        for path in raw_root.glob("*/*insulin_pump/*.csv")
    }
    by_subject: dict[str, list[Path]] = {}
    for path in libre_paths:
        by_subject.setdefault(path.parts[-3], []).append(path)

    subjects: list[PublicSubject] = []
    for subject_id, paths in sorted(by_subject.items()):
        cgm = [
            reading
            for path in paths
            for reading in _read_hupa_libre(path, subject_id)
        ]
        preprocessed = preprocessed_root / f"{subject_id}.csv"
        insulin: list[InsulinEvent] = []
        coverage_timestamps: list[datetime] = []
        if preprocessed.exists():
            insulin, coverage_timestamps = _read_hupa_insulin(
                preprocessed,
                subject_id,
                pump_subject=subject_id in pump_subjects,
            )
        subjects.append(
            PublicSubject(
                dataset_id="hupa-ucm",
                subject_id=subject_id,
                timezone_name="Europe/Madrid",
                cgm=tuple(sorted(cgm, key=lambda item: (item.timestamp, str(item.reading_id)))),
                insulin=tuple(
                    sorted(insulin, key=lambda item: (item.timestamp, item.event_id))
                ),
                insulin_coverage=_coverage_intervals(coverage_timestamps),
                metadata={
                    "cgm_input": "raw Libre history/scan; no interpolation",
                    "pump_subject": subject_id in pump_subjects,
                    "insulin_input": (
                        "author-preprocessed 5-minute delivered pump insulin"
                        if subject_id in pump_subjects
                        else "bolus events only; IOB coverage not approved"
                    ),
                    "insulin_subtype_assumption": (
                        "source does not identify rapid subtype; frozen "
                        "NovoRapid/Aspart 300-minute DIA and 75-minute peak"
                    ),
                    "timezone_assumption": "Europe/Madrid from collection location",
                    "sensor_serial_limitation": (
                        "raw export omits a usable serial; sessionization uses "
                        "subject plus observed gaps"
                    ),
                },
            )
        )
    return PublicDataset(
        dataset_id="hupa-ucm",
        version="1",
        license_spdx="CC-BY-4.0",
        source_url="https://data.mendeley.com/datasets/3hbcscwz44/1",
        source_sha256=sha256_file(source_archive),
        subjects=tuple(subjects),
        metadata={
            "doi": "10.17632/3hbcscwz44.1",
            "preprocessed_cgm_excluded": True,
            "preprocessed_cgm_exclusion_reason": (
                "dataset authors linearly interpolated the 15-minute Libre series "
                "onto a 5-minute grid"
            ),
        },
    )


def _read_azt1d_subject(path: Path, subject_id: str) -> PublicSubject:
    timezone_name = "America/Phoenix"
    cgm: list[RawCgmReading] = []
    insulin: list[InsulinEvent] = []
    basal_coverage_timestamps: list[datetime] = []
    previous_basal_timestamp: datetime | None = None

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row_index, row in enumerate(reader, start=2):
            timestamp = _local_to_utc(
                row.get("EventDateTime") or "",
                ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"),
                timezone_name,
            )
            value_mgdl = _float_or_none(
                row.get("CGM") or row.get("Readings (CGM / BGM)")
            )
            if value_mgdl is not None:
                cgm.append(
                    RawCgmReading(
                        reading_id=f"azt1d|{subject_id}|cgm|{row_index}",
                        value=value_mgdl / 18.0,
                        timestamp=timestamp,
                        available_at=timestamp,
                        source="dexcom_public_azt1d",
                        # The published core CSV does not expose serial numbers.
                        sensor_serial=subject_id,
                    )
                )

            basal_rate = _float_or_none(row.get("Basal"))
            if basal_rate is not None:
                basal_coverage_timestamps.append(timestamp)
                if (
                    previous_basal_timestamp is not None
                    and timedelta(0)
                    < timestamp - previous_basal_timestamp
                    <= timedelta(minutes=10)
                    and basal_rate > 0
                ):
                    # The repeated values (e.g. 2.2 every five minutes) are pump
                    # rates.  Attribute the delivered amount to the preceding
                    # observed interval so no future delivery enters IOB(t).
                    elapsed_hours = (
                        timestamp - previous_basal_timestamp
                    ).total_seconds() / 3600.0
                    insulin.append(
                        InsulinEvent(
                            event_id=f"azt1d|{subject_id}|basal|{row_index}",
                            timestamp=timestamp,
                            available_at=timestamp,
                            amount_units=basal_rate * elapsed_hours,
                            delivery_kind="basal_interval",
                        )
                    )
                previous_basal_timestamp = timestamp
            else:
                previous_basal_timestamp = None

            bolus = _float_or_none(row.get("TotalBolusInsulinDelivered"))
            if bolus is not None and bolus > 0:
                insulin.append(
                    InsulinEvent(
                        event_id=f"azt1d|{subject_id}|bolus|{row_index}",
                        timestamp=timestamp,
                        available_at=timestamp,
                        amount_units=bolus,
                        delivery_kind="bolus",
                    )
                )

    return PublicSubject(
        dataset_id="azt1d",
        subject_id=subject_id,
        timezone_name=timezone_name,
        cgm=tuple(sorted(cgm, key=lambda item: (item.timestamp, str(item.reading_id)))),
        insulin=tuple(sorted(insulin, key=lambda item: (item.timestamp, item.event_id))),
        insulin_coverage=_coverage_intervals(basal_coverage_timestamps),
        metadata={
            "cgm_input": "published core CSV; no interpolation by adapter",
            "insulin_input": "published bolus plus causally discretized pump basal",
            "basal_semantics": (
                "repeated Basal values treated as U/hour pump rates; amount is rate "
                "times the preceding observed interval (<=10 minutes)"
            ),
            "insulin_subtype_assumption": (
                "source does not identify rapid subtype; frozen NovoRapid/Aspart "
                "300-minute DIA and 75-minute peak"
            ),
            "sensor_serial_limitation": (
                "published core CSV omits sensor serial; sessionization uses subject "
                "plus observed gaps"
            ),
            "timezone_source": "dataset README: all times are local Arizona time",
        },
    )


def load_azt1d(
    *,
    tabular_root: Path,
    source_archive: Path,
) -> PublicDataset:
    paths = sorted(
        (tabular_root / "CGM Records").glob("Subject */Subject *.csv"),
        key=lambda path: int(re.search(r"Subject (\d+)", path.stem).group(1)),
    )
    if not paths:
        raise FileNotFoundError(f"no AZT1D subject files found below {tabular_root}")
    subjects = []
    for path in paths:
        match = re.search(r"Subject (\d+)", path.stem)
        if match is None:
            continue
        subjects.append(_read_azt1d_subject(path, f"subject-{int(match.group(1)):02d}"))
    # INT12: CSV se čtou z rozbalené složky, ale `source_sha256` je hash
    # archivu ⇒ ověřit, že rozbalená CSV = obsah archivu.
    archive_status, tabular_hashes = _verify_tabular_against_archive(
        paths, tabular_root=tabular_root, source_archive=source_archive
    )
    return PublicDataset(
        dataset_id="azt1d",
        version="1",
        license_spdx="CC-BY-4.0",
        source_url="https://data.mendeley.com/datasets/gk9m674wcx/1",
        source_sha256=sha256_file(source_archive),
        subjects=tuple(subjects),
        metadata={
            "doi": "10.17632/gk9m674wcx.1",
            "local_timezone": "America/Phoenix",
            "sensor_serial_available": False,
            "tabular_vs_archive": archive_status,
            "tabular_files_sha256": tabular_hashes,
        },
    )


def _verify_tabular_against_archive(
    paths: Sequence[Path],
    *,
    tabular_root: Path,
    source_archive: Path,
) -> tuple[str, dict[str, str]]:
    """INT12: porovná každé rozbalené CSV se stejnojmenným členem archivu.

    * člen existuje a LIŠÍ se ⇒ ``ValueError`` (data někdo změnil — ⛔ nepočítat),
    * všechna CSV nalezena a shodná ⇒ ``"overeno"``,
    * archiv není zip / člen chybí nebo je nejednoznačný ⇒ ``"nelze_overit"``
      (resp. ``"castecne_overeno"``) — ⚖️ neznámo ≠ chyba; status jde do
      metadat reportu a obsah hlídá ``content_fingerprint``.
    """

    hashes = {
        path.relative_to(tabular_root).as_posix(): sha256_file(path)
        for path in paths
    }
    if not hashes or not zipfile.is_zipfile(source_archive):
        return "nelze_overit", hashes
    verified = 0
    with zipfile.ZipFile(source_archive) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
        for relative, expected in sorted(hashes.items()):
            candidates = [
                name for name in names
                if name == relative or name.endswith("/" + relative)
            ]
            if len(candidates) != 1:
                continue
            digest = sha256()
            with archive.open(candidates[0]) as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise ValueError(
                    f"AZT1D CSV se liší od archivu {source_archive.name}: {relative}"
                )
            verified += 1
    if verified == len(hashes):
        return "overeno", hashes
    return ("castecne_overeno" if verified else "nelze_overit"), hashes


def _read_simglucose_subject(path: Path, subject_id: str) -> PublicSubject:
    cgm: list[RawCgmReading] = []
    insulin: list[InsulinEvent] = []
    coverage: list[datetime] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row_index, row in enumerate(reader, start=2):
            timestamp = datetime.fromisoformat(
                (row.get("timestamp") or "").replace("Z", "+00:00")
            ).astimezone(UTC)
            value_mgdl = _float_or_none(row.get("cgm_mgdl"))
            if value_mgdl is not None:
                cgm.append(
                    RawCgmReading(
                        reading_id=f"simglucose|{subject_id}|cgm|{row_index}",
                        value=value_mgdl / 18.0,
                        timestamp=timestamp,
                        available_at=timestamp,
                        source="dexcom_public_simglucose",
                        sensor_serial=subject_id,
                    )
                )
            insulin_units = _float_or_none(row.get("insulin_units"))
            if insulin_units is not None:
                coverage.append(timestamp)
                if insulin_units > 0:
                    insulin.append(
                        InsulinEvent(
                            event_id=(
                                f"simglucose|{subject_id}|insulin|{row_index}"
                            ),
                            timestamp=timestamp,
                            available_at=timestamp,
                            amount_units=insulin_units,
                            delivery_kind="simulated_delivered_interval",
                        )
                    )
    return PublicSubject(
        dataset_id="simglucose",
        subject_id=subject_id,
        timezone_name="UTC",
        cgm=tuple(cgm),
        insulin=tuple(insulin),
        insulin_coverage=_coverage_intervals(coverage),
        metadata={
            "kind": "simulation_not_clinical_data",
            "available_at_rule": "measurement timestamp",
            "insulin_rule": "delivered during preceding simulator interval",
        },
    )


def load_simglucose(
    *,
    generated_root: Path,
) -> PublicDataset:
    manifest_path = generated_root / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"simglucose manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    paths = sorted(generated_root.glob("*.csv"))
    subjects = tuple(
        _read_simglucose_subject(path, path.stem)
        for path in paths
    )
    expected_hashes = manifest.get("subject_file_sha256", {})
    for path in paths:
        expected = expected_hashes.get(path.name)
        actual = sha256_file(path)
        if expected is None or actual != expected:
            raise ValueError(f"simglucose file hash mismatch: {path}")
    return PublicDataset(
        dataset_id="simglucose",
        version=str(manifest["generator_version"]),
        license_spdx="MIT",
        source_url="https://github.com/jxx123/simglucose",
        source_sha256=str(manifest["dataset_content_sha256"]),
        subjects=subjects,
        metadata={
            **manifest,
            "clinical_evidence": False,
            "usage": "pipeline stress test and preclinical method check only",
        },
    )
