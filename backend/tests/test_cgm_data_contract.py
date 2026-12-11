"""M0 contract tests; intentionally pure and DB-independent."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from services.cgm_data_contract import (
    CgmDataContract,
    ContractConfig,
    RawCgmReading,
    prepare_readings,
)


UTC = timezone.utc


@pytest.fixture(scope="session")
def setup_schema():
    """Override the suite-wide PostgreSQL fixture for this pure module."""

    yield


def reading(
    reading_id: int | str,
    minute: int,
    value: float = 6.0,
    *,
    source: str = "libre_api",
    serial: str | None = "sensor-a",
    available_minute: int | None = None,
    deleted: bool = False,
    calibration: bool = False,
) -> RawCgmReading:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    measured_at = start + timedelta(minutes=minute)
    available_at = (
        start + timedelta(minutes=available_minute)
        if available_minute is not None
        else measured_at
    )
    return RawCgmReading(
        reading_id=reading_id,
        value=value,
        timestamp=measured_at,
        available_at=available_at,
        source=source,
        sensor_serial=serial,
        is_deleted=deleted,
        is_calibration=calibration,
    )


def test_hard_exclusions_remove_deleted_manual_mock_and_calibration() -> None:
    result = prepare_readings(
        [
            reading("real", 0),
            reading("deleted", 5, deleted=True),
            reading("manual", 10, source="manual"),
            reading("mock", 15, source="mock"),
            reading("cal", 20, calibration=True),
        ]
    )

    assert [item.reading_id for item in result.readings] == ["real"]
    reasons = {str(item.reading_id): item.reason for item in result.excluded}
    assert reasons == {
        "cal": "calibration",
        "deleted": "deleted",
        "manual": "manual",
        "mock": "mock",
    }


def test_sessionization_uses_source_serial_and_strictly_greater_gap() -> None:
    prepared = prepare_readings(
        [
            reading(1, 0),
            reading(2, 30),  # exactly 30 min stays in the same session
            reading(3, 61),  # 31 min starts a new session
            reading(4, 62, serial="sensor-b"),
            reading(5, 63, source="dexcom_g7", serial="sensor-a"),
        ]
    ).readings
    by_id = {item.reading_id: item for item in prepared}

    assert by_id[1].session_id == by_id[2].session_id
    assert by_id[2].session_id != by_id[3].session_id
    assert by_id[3].session_id != by_id[4].session_id
    assert by_id[3].session_id != by_id[5].session_id


def test_equivalent_duplicate_is_deduplicated_and_conflict_is_fully_excluded() -> None:
    result = prepare_readings(
        [
            reading("a", 0, 6.0),
            reading("b", 0, 6.0),
            reading("c", 5, 6.1),
            reading("d", 5, 7.2),
        ]
    )

    assert [item.reading_id for item in result.readings] == ["a"]
    assert [group.reason for group in result.duplicate_groups] == [
        "duplicate_exact",
        "duplicate_conflict",
    ]
    reasons = {str(item.reading_id): item.reason for item in result.excluded}
    assert reasons == {
        "b": "duplicate_exact",
        "c": "duplicate_conflict",
        "d": "duplicate_conflict",
    }


def test_source_selection_is_point_in_time_and_ignores_future_availability() -> None:
    decisions = []
    contract = CgmDataContract(
        [
            reading("libre-now", 0, 6.0, available_minute=0),
            # Measured already, but a delayed ingest makes it unavailable at t=5.
            reading(
                "dexcom-delayed",
                4,
                9.0,
                source="dexcom_g7",
                serial="dex-a",
                available_minute=20,
            ),
            # Full-period future coverage must never influence the choice at t=5.
            *[
                reading(
                    f"future-{minute}",
                    minute,
                    9.0,
                    source="dexcom_g7",
                    serial="dex-a",
                )
                for minute in range(10, 61, 5)
            ],
        ],
        decision_sink=decisions.append,
    )

    decision = contract.select_source(datetime(2026, 1, 1, 0, 5, tzinfo=UTC))

    assert decision.selected is not None
    assert decision.selected.reading_id == "libre-now"
    assert decision.reason == "single_causal_candidate"
    assert decisions == [decision]


def test_concurrent_disagreement_abstains_and_agreement_chooses_freshest() -> None:
    at = datetime(2026, 1, 1, 0, 5, tzinfo=UTC)
    conflict = CgmDataContract(
        [
            reading("libre", 4, 5.0),
            reading("dexcom", 5, 6.2, source="dexcom_g7", serial="dex-a"),
        ]
    ).select_source(at)
    assert conflict.abstained
    assert conflict.reason == "concurrent_sensor_conflict"

    agreement = CgmDataContract(
        [
            reading("libre", 4, 5.8),
            reading("dexcom", 5, 6.2, source="dexcom_g7", serial="dex-a"),
        ]
    ).select_source(at)
    assert not agreement.abstained
    assert agreement.selected is not None
    assert agreement.selected.reading_id == "dexcom"
    assert agreement.reason == "concurrent_sensors_agree_freshest_causal"


def test_label_is_direct_observation_with_tolerance_and_same_session() -> None:
    contract = CgmDataContract(
        [reading(index, index * 5, 6 + index / 10) for index in range(8)]
    )
    decision = contract.select_source(datetime(2026, 1, 1, tzinfo=UTC))
    label = contract.construct_label(decision)

    assert label.reason == "observed_same_session"
    assert label.reading is not None
    assert label.reading.timestamp == datetime(2026, 1, 1, 0, 30, tzinfo=UTC)
    assert label.value == pytest.approx(6.6)

    # A point at +32:31 is just outside the frozen +/-2:30 tolerance.
    outside = CgmDataContract(
        [
            reading("anchor", 0),
            RawCgmReading(
                reading_id="late",
                value=7.0,
                timestamp=datetime(2026, 1, 1, 0, 32, 31, tzinfo=UTC),
                source="libre_api",
                sensor_serial="sensor-a",
            ),
        ]
    )
    missing = outside.construct_label(
        outside.select_source(datetime(2026, 1, 1, tzinfo=UTC))
    )
    assert missing.reading is None
    assert missing.reason == "missing_target_in_session"


def test_label_never_crosses_gap_or_sensor_transition() -> None:
    gap_contract = CgmDataContract(
        [
            reading("anchor", 0),
            reading("p1", 5),
            reading("p2", 27),  # 22-min hole: still exceeds even the Libre v2 gap
            reading("label", 30),
        ]
    )
    gap_label = gap_contract.construct_label(
        gap_contract.select_source(datetime(2026, 1, 1, tzinfo=UTC))
    )
    assert gap_label.reading is None
    assert gap_label.reason == "label_path_crosses_gap"

    transition_contract = CgmDataContract(
        [
            reading("anchor", 0, serial="old"),
            reading("old-5", 5, serial="old"),
            reading("new-label", 30, serial="new"),
        ]
    )
    transition_label = transition_contract.construct_label(
        transition_contract.select_source(datetime(2026, 1, 1, tzinfo=UTC))
    )
    assert transition_label.reading is None
    assert transition_label.reason == "missing_target_in_session"


def test_utc_normalization_is_dst_safe_for_spring_and_fall_transitions() -> None:
    prague = ZoneInfo("Europe/Prague")
    spring = prepare_readings(
        [
            RawCgmReading(
                1,
                6.0,
                datetime(2026, 3, 29, 1, 55, tzinfo=prague),
                "libre_api",
                "sensor-a",
            ),
            RawCgmReading(
                2,
                6.1,
                datetime(2026, 3, 29, 3, 0, tzinfo=prague),
                "libre_api",
                "sensor-a",
            ),
        ]
    ).readings
    assert spring[1].timestamp - spring[0].timestamp == timedelta(minutes=5)
    assert spring[0].session_id == spring[1].session_id

    # The repeated 02:xx hour has two distinct instants, selected via fold.
    fall = prepare_readings(
        [
            RawCgmReading(
                3,
                6.0,
                datetime(2026, 10, 25, 2, 55, tzinfo=prague, fold=0),
                "libre_api",
                "sensor-a",
            ),
            RawCgmReading(
                4,
                6.1,
                datetime(2026, 10, 25, 2, 0, tzinfo=prague, fold=1),
                "libre_api",
                "sensor-a",
            ),
        ]
    ).readings
    assert fall[1].timestamp - fall[0].timestamp == timedelta(minutes=5)
    assert fall[0].session_id == fall[1].session_id


def test_naive_timestamp_is_rejected() -> None:
    result = prepare_readings(
        [
            RawCgmReading(
                reading_id="naive",
                value=6.0,
                timestamp=datetime(2026, 1, 1),
                source="libre_api",
            )
        ]
    )
    assert result.readings == ()
    assert result.excluded[0].reason == "invalid_timestamp"


def test_v2_source_aware_gap_recovers_libre_15min_series() -> None:
    # Regression for the "118k -> 1043" Libre loss: a well-formed 15-minute Libre
    # series produced ZERO CGM(t+30) labels under the strict 10-minute path gap,
    # because every 15-minute step was rejected as label_path_crosses_gap. The v2
    # source-aware gap (Libre 20 min) admits the native cadence -- no interpolation,
    # the label is still a real observed reading within +/-2m30s.
    libre = [reading(index, 15 * index, value=6.0 + index / 10) for index in range(9)]

    v2 = CgmDataContract(libre)  # frozen real-data result: Libre path gap 16 min
    labels_v2 = sum(
        v2.construct_label(v2.select_source(at)).reading is not None
        for at in v2.decision_times()
    )
    assert labels_v2 == 7

    strict = CgmDataContract(
        libre, config=ContractConfig(max_label_path_gap_libre=timedelta(minutes=10))
    )
    labels_strict = sum(
        strict.construct_label(strict.select_source(at)).reading is not None
        for at in strict.decision_times()
    )
    assert labels_strict == 0  # reproduces the pre-v2 loss


def test_v2_source_aware_gap_leaves_dexcom_unchanged() -> None:
    dex = [
        reading(
            f"d{index}", 5 * index, value=6.0 + index / 20,
            source="dexcom_share", serial="dex-1",
        )
        for index in range(13)
    ]

    def labels(cfg: ContractConfig | None) -> int:
        contract = CgmDataContract(dex, config=cfg) if cfg else CgmDataContract(dex)
        return sum(
            contract.construct_label(contract.select_source(at)).reading is not None
            for at in contract.decision_times()
        )

    # Dexcom keeps the strict 10-minute gap regardless of the Libre setting.
    assert labels(None) == labels(
        ContractConfig(max_label_path_gap_libre=timedelta(minutes=10))
    )


def test_v2_real_outage_still_breaks_libre_label_path() -> None:
    # A genuine 22-minute hole (< session_gap so the session continues, but >
    # the Libre 16-minute path gap) must NOT be silently bridged into a label.
    holed = [reading("g0", 0), reading("g1", 22), reading("g2", 30)]
    contract = CgmDataContract(holed)
    result = contract.construct_label(
        contract.select_source(datetime(2026, 1, 1, tzinfo=UTC))
    )
    assert result.reading is None
    assert result.reason == "label_path_crosses_gap"
