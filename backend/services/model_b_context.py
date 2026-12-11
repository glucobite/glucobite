"""Availability-aware, causal wearable context for Model B.

Context is always optional.  A missing device, source, metric, or whole export
produces ``NaN`` plus an availability flag; it never rejects a meal action.
Only observations with both physical timestamp and availability timestamp at
or before the decision are eligible.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
import statistics
from typing import Mapping, Sequence
from zoneinfo import ZoneInfo


CONTEXT_CONTRACT_VERSION = "model-b-context-v3-dense-ciq-samples"
UTC = timezone.utc
NIGHTLY_MAX_AGE = timedelta(hours=36)
READINESS_MAX_LOCAL_DAY_LAG = 1

#: SpO2 se neměří průběžně — Venu Sq 2 ji snímá hlavně ve spánku. Šedesát
#: minut (okno ostatních realtime featur) by ji proto skoro vždy minulo.
#: Dvanáct hodin = „poslední noc" z pohledu ranního rozhodnutí.
SPO2_MAX_AGE = timedelta(hours=12)

REALTIME_CONTEXT_FILES = (
    "model_b_garmin_realtime_readings.csv",
    "model_b_oura_heartrate.csv",
    "model_b_health_connect_hr_readings.csv",
    # ⭐ 2026-08-27: HUSTÁ, SUROVÁ data z Connect IQ widgetu v2.
    # ⛔ ZÁMĚRNĚ SE NEAGREGUJE. Denní tabulka `garmin_daily_data` je pro
    # report a dashboard; model potřebuje jednotlivé vzorky s časem měření
    # i časem, kdy byly na serveru dostupné — z denního průměru se kauzální
    # snapshot postavit nedá.
    "model_b_garmin_ciq_samples.csv",
)

#: ⛔⭐ METRIKY, KTERÉ SE Z ``garmin_ciq_samples`` NAČÍTAT NESMÍ.
#: Server je zrcadlí do ``garmin_realtime_readings`` (viz
#: ``routers/garmin_ciq._MIRROR_COLUMNS``), takže existují v OBOU exportech.
#: Načíst je z obou = tentýž fyzický vzorek dvakrát → zdvojený váha v
#: `mean_30m` a zkreslený sklon. Je to táž třída chyby jako dvojí započtení
#: kroků z Garminu a telefonu, jen o patro níž.
CIQ_MIRRORED_METRICS = frozenset({"heart_rate", "body_battery", "stress", "steps"})

#: Metriky z ``garmin_ciq_samples``, které NIKDE JINDE nejsou. Přesně kvůli
#: nim tenhle soubor vznikl — do 2026-08-27 se sbíraly a nikdo je nečetl.
CIQ_EXCLUSIVE_METRICS = frozenset(
    {"respiration", "spo2", "calories", "floors", "active_minutes",
     "distance", "resting_heart_rate"}
)
DAILY_CONTEXT_FILES = (
    "model_b_oura_daily_sleep.csv",
    "model_b_oura_daily_readiness.csv",
)
OPTIONAL_CONTEXT_FILES = REALTIME_CONTEXT_FILES + DAILY_CONTEXT_FILES

CONTEXT_FEATURE_NAMES = (
    "heart_rate_last_bpm",
    "heart_rate_mean_30m_bpm",
    "heart_rate_trend_60m_bpm_per_min",
    "stress_last",
    "stress_mean_30m",
    "stress_trend_60m_per_min",
    "body_battery_last",
    "body_battery_trend_60m_per_min",
    "steps_rate_30m_per_min",
    "sleep_score_previous_night",
    "sleep_duration_previous_night_hours",
    "hrv_previous_night_ms",
    "readiness_score",
    "readiness_hrv_balance",
    # ── z hustých CIQ vzorků (2026-08-27) ────────────────────────────────
    # ⚠️ Chybějící soubor = NaN + availability flag, nikdy odmítnutí akce —
    # stejně jako u všech ostatních kontextových featur.
    "respiration_last_brpm",
    "respiration_mean_30m_brpm",
    "respiration_trend_60m_per_min",
    "spo2_last_pct",
    "spo2_min_12h_pct",
)


@dataclass(frozen=True)
class ContextObservation:
    subject_key: str
    timestamp: datetime
    available_at: datetime
    source: str
    metrics: Mapping[str, float]


@dataclass(frozen=True)
class NightlyContext:
    subject_key: str
    period_end: datetime
    available_at: datetime
    source: str
    metrics: Mapping[str, float]
    ingested_at: datetime | None = None
    availability_basis: str = "recorded_available_at"


@dataclass(frozen=True)
class ReadinessContext:
    subject_key: str
    local_date: date
    available_at: datetime
    source: str
    metrics: Mapping[str, float]
    ingested_at: datetime | None = None
    availability_basis: str = "recorded_available_at"


@dataclass(frozen=True)
class ContextBundle:
    realtime: tuple[ContextObservation, ...]
    nightly: tuple[NightlyContext, ...]
    readiness: tuple[ReadinessContext, ...]
    inventory: Mapping[str, object]


@dataclass(frozen=True)
class ContextSnapshot:
    subject_key: str
    decision_at: datetime
    values: Mapping[str, float]
    available: Mapping[str, bool]
    provenance: Mapping[str, Mapping[str, str | None]]

    def model_vector(self) -> tuple[float, ...]:
        """Stable model vector. Missing values stay NaN for LightGBM."""

        return tuple(float(self.values[name]) for name in CONTEXT_FEATURE_NAMES)


def _parse_datetime(value: str | None) -> datetime:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("required timestamp is empty")
    normalized = raw.replace("Z", "+00:00")
    normalized = re.sub(r"([+-]\d{2})$", r"\1:00", normalized)
    normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
    match = re.match(r"^(.*?)(\.(\d+))?([+-]\d{2}:\d{2})$", normalized)
    if match:
        prefix, _, fraction, offset = match.groups()
        if fraction is not None:
            normalized = f"{prefix}.{fraction[:6].ljust(6, '0')}{offset}"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp is timezone-naive: {raw!r}")
    return parsed.astimezone(UTC)


def _float(value: str | None) -> float | None:
    raw = (value or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        parsed = float(raw)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _require_columns(path: Path, required: set[str]) -> None:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        columns = set(csv.DictReader(handle).fieldnames or ())
    missing = sorted(required - columns)
    if missing:
        raise ValueError(
            f"{path.name} is missing required columns: {', '.join(missing)}"
        )


def _metrics(row: Mapping[str, str], mapping: Mapping[str, str]) -> dict[str, float]:
    result = {}
    for source_name, target_name in mapping.items():
        value = _float(row.get(source_name))
        if value is not None:
            result[target_name] = value
    return result


def load_optional_context_export(
    root: Path,
    *,
    subject_key: str,
) -> ContextBundle:
    """Load any supported optional context CSVs found in ``root``.

    Absence is a valid empty bundle.  A present but malformed file fails
    closed because silently mis-mapped wearable timestamps would be unsafe.
    """

    realtime: list[ContextObservation] = []
    nightly: list[NightlyContext] = []
    readiness: list[ReadinessContext] = []
    counts: dict[str, int] = {}
    diagnostics: dict[str, object] = {}

    garmin = root / "model_b_garmin_realtime_readings.csv"
    if garmin.exists():
        _require_columns(
            garmin,
            {
                "timestamp",
                "created_at",
                "heart_rate",
                "stress",
                "body_battery",
                "steps",
                "source",
            },
        )
        for row in _rows(garmin):
            values = _metrics(
                row,
                {
                    "heart_rate": "heart_rate",
                    "stress": "stress",
                    "body_battery": "body_battery",
                    "steps": "steps",
                },
            )
            realtime.append(
                ContextObservation(
                    subject_key=subject_key,
                    timestamp=_parse_datetime(row.get("timestamp")),
                    available_at=_parse_datetime(row.get("created_at")),
                    # Canonical provider, not a device/app-specific label.
                    source="garmin",
                    metrics=values,
                )
            )
        counts[garmin.name] = len(_rows(garmin))

    oura_hr = root / "model_b_oura_heartrate.csv"
    if oura_hr.exists():
        _require_columns(oura_hr, {"timestamp", "bpm", "source"})
        rows = _rows(oura_hr)
        for row in rows:
            timestamp = _parse_datetime(row.get("timestamp"))
            values = _metrics(row, {"bpm": "heart_rate"})
            realtime.append(
                ContextObservation(
                    subject_key=subject_key,
                    timestamp=timestamp,
                    # The table has no separate ingestion timestamp.  The
                    # physical observation timestamp is the only admissible
                    # availability claim and is recorded as such.
                    available_at=timestamp,
                    # The exported ``source`` is an Oura state such as
                    # ``awake``/``sleep``, not a provider identity.  Do not
                    # fragment one HR history by that state label.
                    source="oura",
                    metrics=values,
                )
            )
        counts[oura_hr.name] = len(rows)
        diagnostics["oura_heartrate"] = {
            "row_count": len(rows),
            "minimum_timestamp": (
                min(item.timestamp for item in realtime if item.source == "oura")
                .isoformat()
                .replace("+00:00", "Z")
                if rows
                else None
            ),
            "maximum_timestamp": (
                max(item.timestamp for item in realtime if item.source == "oura")
                .isoformat()
                .replace("+00:00", "Z")
                if rows
                else None
            ),
        }

    ciq = root / "model_b_garmin_ciq_samples.csv"
    if ciq.exists():
        # Dlouhý tvar (jeden řádek = jeden vzorek jedné metriky) — přesně jak
        # tabulka vypadá. ⛔ Nepřevádět na široký: nová metrika by pak
        # znamenala změnu kontraktu exportu.
        _require_columns(
            ciq,
            {"timestamp", "created_at", "metric", "value"},
        )
        rows = _rows(ciq)
        skipped_mirrored = 0
        unknown_metric = 0
        for row in rows:
            metric = (row.get("metric") or "").strip()
            if metric in CIQ_MIRRORED_METRICS:
                # ⛔ DVOJÍ ZAPOČTENÍ. Tenhle vzorek už přišel přes
                # `model_b_garmin_realtime_readings.csv` (server ho tam
                # zrcadlí). Přičíst ho podruhé by zdvojilo váhu jednoho
                # fyzického měření.
                skipped_mirrored += 1
                continue
            if metric not in CIQ_EXCLUSIVE_METRICS:
                # Neznámá metrika = export je novější než tenhle kód.
                # Přeskočit a SPOČÍTAT (viditelné v diagnostice), ne spadnout:
                # kontext nesmí nikdy zablokovat akci Modelu B.
                unknown_metric += 1
                continue
            value = _float(row.get("value"))
            if value is None:
                continue
            realtime.append(
                ContextObservation(
                    subject_key=subject_key,
                    timestamp=_parse_datetime(row.get("timestamp")),
                    available_at=_parse_datetime(row.get("created_at")),
                    # Kanonický poskytovatel, ne ID zařízení — `device_id`
                    # je náhodné ID instalace widgetu a fragmentovat podle
                    # něj jednu fyziologickou řadu nedává smysl.
                    source="garmin",
                    metrics={metric: value},
                )
            )
        counts[ciq.name] = len(rows)
        diagnostics["garmin_ciq_samples"] = {
            "row_count": len(rows),
            # ⭐ POZITIVNÍ DETEKCE: když je `skipped_mirrored` nula a řádků je
            # hodně, export nejspíš zrcadlené metriky vůbec neobsahuje —
            # a naopak vysoké `unknown_metric` znamená, že se kód rozešel
            # s exportem. Obojí musí být VIDĚT, ne tiše proběhnout.
            "skipped_mirrored_rows": skipped_mirrored,
            "unknown_metric_rows": unknown_metric,
        }

    hc_hr = root / "model_b_health_connect_hr_readings.csv"
    if hc_hr.exists():
        _require_columns(
            hc_hr,
            {"timestamp", "created_at", "heart_rate", "source"},
        )
        rows = _rows(hc_hr)
        for row in rows:
            realtime.append(
                ContextObservation(
                    subject_key=subject_key,
                    timestamp=_parse_datetime(row.get("timestamp")),
                    available_at=_parse_datetime(row.get("created_at")),
                    # App package names are provenance inside Health Connect,
                    # not separate physiological providers.
                    source="health_connect",
                    metrics=_metrics(row, {"heart_rate": "heart_rate"}),
                )
            )
        counts[hc_hr.name] = len(rows)

    oura_sleep = root / "model_b_oura_daily_sleep.csv"
    sleep_completion_by_local_date: dict[date, datetime] = {}
    if oura_sleep.exists():
        _require_columns(
            oura_sleep,
            {
                "date",
                "bedtime_end",
                "created_at",
                "score",
                "total_sleep_seconds",
                "average_hrv",
            },
        )
        rows = _rows(oura_sleep)
        sleep_created_delays = []
        sleep_null_hrv_count = 0
        sleep_local_dates = []
        for row in rows:
            bedtime_end = (row.get("bedtime_end") or "").strip()
            if not bedtime_end:
                continue
            local_date = date.fromisoformat((row.get("date") or "").strip())
            period_end = _parse_datetime(bedtime_end)
            ingested_at = _parse_datetime(row.get("created_at"))
            sleep_completion_by_local_date[local_date] = max(
                sleep_completion_by_local_date.get(local_date, period_end),
                period_end,
            )
            sleep_local_dates.append(local_date)
            sleep_created_delays.append((ingested_at - period_end).total_seconds())
            if _float(row.get("average_hrv")) is None:
                sleep_null_hrv_count += 1
            nightly.append(
                NightlyContext(
                    subject_key=subject_key,
                    period_end=period_end,
                    # Offline physical-time reconstruction: the completed
                    # previous-night observation exists after bedtime_end.
                    # DB created_at is retained separately as ingest provenance
                    # and must not turn a July backfill into an April feature.
                    available_at=period_end,
                    source="oura_sleep",
                    metrics=_metrics(
                        row,
                        {
                            "score": "sleep_score",
                            "total_sleep_seconds": "sleep_duration_seconds",
                            "average_hrv": "hrv",
                        },
                    ),
                    ingested_at=ingested_at,
                    availability_basis="physical_period_end",
                )
            )
        counts[oura_sleep.name] = len(rows)
        diagnostics["oura_daily_sleep"] = {
            "row_count": len(rows),
            "unique_local_date_count": len(set(sleep_local_dates)),
            "duplicate_local_date_row_count": len(sleep_local_dates)
            - len(set(sleep_local_dates)),
            "minimum_local_date": (
                min(sleep_local_dates).isoformat() if sleep_local_dates else None
            ),
            "maximum_local_date": (
                max(sleep_local_dates).isoformat() if sleep_local_dates else None
            ),
            "null_average_hrv_count": sleep_null_hrv_count,
            "created_more_than_36h_after_period_end_count": sum(
                value > NIGHTLY_MAX_AGE.total_seconds()
                for value in sleep_created_delays
            ),
            "availability_basis": "bedtime_end_physical_reconstruction",
        }

    oura_readiness = root / "model_b_oura_daily_readiness.csv"
    if oura_readiness.exists():
        _require_columns(
            oura_readiness,
            {"date", "created_at", "score", "hrv_balance"},
        )
        rows = _rows(oura_readiness)
        readiness_local_dates = []
        readiness_sleep_matched = 0
        readiness_created_delays = []
        readiness_null_hrv_balance_count = 0
        for row in rows:
            local_date = date.fromisoformat((row.get("date") or "").strip())
            ingested_at = _parse_datetime(row.get("created_at"))
            reconstructed_at = sleep_completion_by_local_date.get(local_date)
            if reconstructed_at is not None:
                readiness_sleep_matched += 1
                readiness_created_delays.append(
                    (ingested_at - reconstructed_at).total_seconds()
                )
                available_at = reconstructed_at
                availability_basis = "matched_sleep_period_end"
            else:
                available_at = ingested_at
                availability_basis = "recorded_created_at_fallback"
            readiness_local_dates.append(local_date)
            if _float(row.get("hrv_balance")) is None:
                readiness_null_hrv_balance_count += 1
            readiness.append(
                ReadinessContext(
                    subject_key=subject_key,
                    local_date=local_date,
                    available_at=available_at,
                    source="oura_readiness",
                    metrics=_metrics(
                        row,
                        {
                            "score": "readiness_score",
                            "hrv_balance": "readiness_hrv_balance",
                        },
                    ),
                    ingested_at=ingested_at,
                    availability_basis=availability_basis,
                )
            )
        counts[oura_readiness.name] = len(rows)
        diagnostics["oura_daily_readiness"] = {
            "row_count": len(rows),
            "unique_local_date_count": len(set(readiness_local_dates)),
            "duplicate_local_date_row_count": len(readiness_local_dates)
            - len(set(readiness_local_dates)),
            "minimum_local_date": (
                min(readiness_local_dates).isoformat()
                if readiness_local_dates
                else None
            ),
            "maximum_local_date": (
                max(readiness_local_dates).isoformat()
                if readiness_local_dates
                else None
            ),
            "matched_sleep_period_end_count": readiness_sleep_matched,
            "recorded_created_at_fallback_count": (
                len(readiness) - readiness_sleep_matched
            ),
            "null_hrv_balance_count": readiness_null_hrv_balance_count,
            "created_more_than_36h_after_matched_sleep_count": sum(
                value > NIGHTLY_MAX_AGE.total_seconds()
                for value in readiness_created_delays
            ),
            "availability_basis": (
                "same-local-date sleep bedtime_end; created_at fallback "
                "when no sleep row exists"
            ),
        }

    present = sorted(name for name in OPTIONAL_CONTEXT_FILES if (root / name).exists())
    return ContextBundle(
        realtime=tuple(
            sorted(realtime, key=lambda item: (item.timestamp, item.source))
        ),
        nightly=tuple(sorted(nightly, key=lambda item: (item.period_end, item.source))),
        readiness=tuple(
            sorted(readiness, key=lambda item: (item.local_date, item.source))
        ),
        inventory={
            "contract_version": CONTEXT_CONTRACT_VERSION,
            "optional_files_present": present,
            "optional_files_absent": sorted(set(OPTIONAL_CONTEXT_FILES) - set(present)),
            "row_count_by_file": dict(sorted(counts.items())),
            "realtime_observation_count": len(realtime),
            "nightly_observation_count": len(nightly),
            "readiness_observation_count": len(readiness),
            "join_diagnostics": diagnostics,
            "missing_context_rejects_action": False,
        },
    )


def _slope(points: Sequence[tuple[datetime, float]]) -> float | None:
    if len(points) < 2:
        return None
    origin = points[0][0]
    x = [(timestamp - origin).total_seconds() / 60.0 for timestamp, _ in points]
    y = [value for _, value in points]
    x_mean = statistics.fmean(x)
    y_mean = statistics.fmean(y)
    denominator = sum((value - x_mean) ** 2 for value in x)
    if denominator <= 0:
        return None
    return (
        sum((x_value - x_mean) * (y_value - y_mean) for x_value, y_value in zip(x, y))
        / denominator
    )


def _feature_payload(
    *,
    value: float | None,
    source: str | None,
    observed_at: datetime | None,
    available_at: datetime | None,
    ingested_at: datetime | None = None,
    availability_basis: str | None = None,
) -> tuple[float, bool, Mapping[str, str | None]]:
    return (
        float(value) if value is not None else math.nan,
        value is not None,
        {
            "source": source,
            "observed_at": (
                observed_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if observed_at is not None
                else None
            ),
            "available_at": (
                available_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if available_at is not None
                else None
            ),
            "ingested_at": (
                ingested_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
                if ingested_at is not None
                else None
            ),
            "availability_basis": availability_basis,
        },
    )


def context_at(
    bundle: ContextBundle,
    *,
    subject_key: str,
    at: datetime,
    timezone_name: str,
) -> ContextSnapshot:
    """Build a causal snapshot without ever gating the base Model B action."""

    at = at.astimezone(UTC)
    values: dict[str, float] = {}
    available: dict[str, bool] = {}
    provenance: dict[str, Mapping[str, str | None]] = {}

    def store(
        name: str,
        value: float | None,
        source: str | None = None,
        observed_at: datetime | None = None,
        available_at: datetime | None = None,
        ingested_at: datetime | None = None,
        availability_basis: str | None = None,
    ) -> None:
        payload = _feature_payload(
            value=value,
            source=source,
            observed_at=observed_at,
            available_at=available_at,
            ingested_at=ingested_at,
            availability_basis=availability_basis,
        )
        values[name], available[name], provenance[name] = payload

    causal_realtime = [
        item
        for item in bundle.realtime
        if item.subject_key == subject_key
        and at - timedelta(minutes=60) <= item.timestamp <= at
        and item.available_at <= at
    ]

    hr_candidates = [item for item in causal_realtime if "heart_rate" in item.metrics]
    if hr_candidates:
        # One source per action avoids double-weighting simultaneous devices.
        latest = max(hr_candidates, key=lambda item: (item.timestamp, item.source))
        hr_source = latest.source
        source_points = [
            (item.timestamp, item.metrics["heart_rate"])
            for item in hr_candidates
            if item.source == hr_source
        ]
        points_30 = [
            point for point in source_points if point[0] >= at - timedelta(minutes=30)
        ]
        store(
            "heart_rate_last_bpm",
            latest.metrics["heart_rate"],
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
        store(
            "heart_rate_mean_30m_bpm",
            statistics.fmean(value for _, value in points_30) if points_30 else None,
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
        store(
            "heart_rate_trend_60m_bpm_per_min",
            _slope(source_points),
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
    else:
        for name in (
            "heart_rate_last_bpm",
            "heart_rate_mean_30m_bpm",
            "heart_rate_trend_60m_bpm_per_min",
        ):
            store(name, None)

    def realtime_metric(metric: str, names: tuple[str, str, str]) -> None:
        candidates = [item for item in causal_realtime if metric in item.metrics]
        if not candidates:
            for name in names:
                store(name, None)
            return
        latest = max(candidates, key=lambda item: (item.timestamp, item.source))
        source_points = [
            (item.timestamp, item.metrics[metric])
            for item in candidates
            if item.source == latest.source
        ]
        points_30 = [
            point for point in source_points if point[0] >= at - timedelta(minutes=30)
        ]
        store(
            names[0],
            latest.metrics[metric],
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
        store(
            names[1],
            statistics.fmean(value for _, value in points_30) if points_30 else None,
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
        store(
            names[2],
            _slope(source_points),
            latest.source,
            latest.timestamp,
            latest.available_at,
        )

    realtime_metric(
        "stress",
        ("stress_last", "stress_mean_30m", "stress_trend_60m_per_min"),
    )
    # ⭐ Respirace — hustá metrika z widgetu v2 (2026-08-27). Stejné okno jako
    # stres: je to okamžikové měření, ne kumulativní čítač.
    realtime_metric(
        "respiration",
        (
            "respiration_last_brpm",
            "respiration_mean_30m_brpm",
            "respiration_trend_60m_per_min",
        ),
    )

    # ⭐ SpO2 — VLASTNÍ, ŠIRŠÍ OKNO (12 h). Nesmí se počítat přes
    # `causal_realtime`: to je 60minutové okno a saturace se měří hlavně
    # ve spánku, takže by feature byla prakticky vždy NaN a vypadalo by to
    # jako „zařízení ji nedodává". Rozdíl mezi „nedodává" a „naměřeno v noci"
    # musí být poznat.
    spo2_items = [
        item
        for item in bundle.realtime
        if item.subject_key == subject_key
        and "spo2" in item.metrics
        and at - SPO2_MAX_AGE <= item.timestamp <= at
        and item.available_at <= at
    ]
    if spo2_items:
        spo2_latest = max(spo2_items, key=lambda item: (item.timestamp, item.source))
        store(
            "spo2_last_pct",
            spo2_latest.metrics["spo2"],
            spo2_latest.source,
            spo2_latest.timestamp,
            spo2_latest.available_at,
        )
        # Minimum, ne průměr: klinicky i prediktivně nese informaci pokles
        # (desaturace ve spánku), ne střední hodnota u stropu 100 %.
        spo2_min_item = min(
            spo2_items, key=lambda item: (item.metrics["spo2"], item.timestamp)
        )
        store(
            "spo2_min_12h_pct",
            spo2_min_item.metrics["spo2"],
            spo2_min_item.source,
            spo2_min_item.timestamp,
            spo2_min_item.available_at,
        )
    else:
        store("spo2_last_pct", None)
        store("spo2_min_12h_pct", None)

    battery = [item for item in causal_realtime if "body_battery" in item.metrics]
    if battery:
        latest = max(battery, key=lambda item: (item.timestamp, item.source))
        points = [
            (item.timestamp, item.metrics["body_battery"])
            for item in battery
            if item.source == latest.source
        ]
        store(
            "body_battery_last",
            latest.metrics["body_battery"],
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
        store(
            "body_battery_trend_60m_per_min",
            _slope(points),
            latest.source,
            latest.timestamp,
            latest.available_at,
        )
    else:
        store("body_battery_last", None)
        store("body_battery_trend_60m_per_min", None)

    steps = [
        item
        for item in causal_realtime
        if "steps" in item.metrics and item.timestamp >= at - timedelta(minutes=30)
    ]
    step_rate = None
    step_latest = None
    if len(steps) >= 2:
        ordered_steps = sorted(steps, key=lambda item: (item.timestamp, item.source))
        first, last = ordered_steps[0], ordered_steps[-1]
        elapsed = (last.timestamp - first.timestamp).total_seconds() / 60.0
        delta = last.metrics["steps"] - first.metrics["steps"]
        if elapsed > 0 and delta >= 0:
            step_rate = delta / elapsed
            step_latest = last
    store(
        "steps_rate_30m_per_min",
        step_rate,
        step_latest.source if step_latest else None,
        step_latest.timestamp if step_latest else None,
        step_latest.available_at if step_latest else None,
    )

    nightly = [
        item
        for item in bundle.nightly
        if item.subject_key == subject_key
        and at - NIGHTLY_MAX_AGE <= item.period_end <= at
        and item.available_at <= at
    ]
    latest_night = (
        max(nightly, key=lambda item: (item.period_end, item.source))
        if nightly
        else None
    )
    nightly_map = {
        "sleep_score_previous_night": ("sleep_score", 1.0),
        "sleep_duration_previous_night_hours": (
            "sleep_duration_seconds",
            1.0 / 3600.0,
        ),
        "hrv_previous_night_ms": ("hrv", 1.0),
    }
    for feature, (metric, scale) in nightly_map.items():
        value = latest_night.metrics.get(metric) if latest_night is not None else None
        store(
            feature,
            value * scale if value is not None else None,
            latest_night.source if latest_night else None,
            latest_night.period_end if latest_night else None,
            latest_night.available_at if latest_night else None,
            latest_night.ingested_at if latest_night else None,
            latest_night.availability_basis if latest_night else None,
        )

    local_date = at.astimezone(ZoneInfo(timezone_name)).date()
    readiness = [
        item
        for item in bundle.readiness
        if item.subject_key == subject_key
        and 0 <= (local_date - item.local_date).days <= READINESS_MAX_LOCAL_DAY_LAG
        and item.available_at <= at
    ]
    latest_readiness = (
        max(readiness, key=lambda item: (item.local_date, item.source))
        if readiness
        else None
    )
    for feature in ("readiness_score", "readiness_hrv_balance"):
        value = (
            latest_readiness.metrics.get(feature)
            if latest_readiness is not None
            else None
        )
        store(
            feature,
            value,
            latest_readiness.source if latest_readiness else None,
            latest_readiness.available_at if latest_readiness else None,
            latest_readiness.available_at if latest_readiness else None,
            latest_readiness.ingested_at if latest_readiness else None,
            latest_readiness.availability_basis if latest_readiness else None,
        )

    missing = set(CONTEXT_FEATURE_NAMES) - set(values)
    if missing:
        raise AssertionError(f"context mapper omitted features: {sorted(missing)}")
    return ContextSnapshot(
        subject_key=subject_key,
        decision_at=at,
        values=values,
        available=available,
        provenance=provenance,
    )
