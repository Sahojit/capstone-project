from datetime import timedelta
from typing import Any

import polars as pl
import pytest

from delay_copilot.backtest import baselines
from delay_copilot.backtest.build_snapshots import (
    SUBJECT_COLUMNS,
    LeakageError,
    WeatherIndex,
    assert_no_leakage,
    build_snapshot,
    label_of,
    mask_as_of,
    subject_leg,
)
from delay_copilot.backtest.ingest_bts import transform
from delay_copilot.schemas.diagnosis import CauseLabel
from tests.conftest import T0, inbound_leg

ROW: dict[str, Any] = {
    "Reporting_Airline": "AA",
    "Flight_Number_Reporting_Airline": "100",
    "Tail_Number": "N000XX",
    "dep_icao": "KORD",
    "arr_icao": "KJFK",
    "sched_dep_utc": T0,
    "sched_arr_utc": T0 + timedelta(hours=2),
}


def weather() -> WeatherIndex:
    times = [T0 - timedelta(minutes=9), T0 + timedelta(minutes=51)]
    return WeatherIndex(
        [
            pl.DataFrame(
                {
                    "icao": ["KORD", "KORD"],
                    "valid": times,
                    "metar": ["KORD 121751Z 10SM CLR", "KORD 121851Z 1/4SM +SN VV002"],
                }
            )
        ]
    )


@pytest.mark.parametrize(
    "column", ["ArrDelay", "DepDelay", "ArrTime", "WeatherDelay", "LateAircraftDelay"]
)
def test_leaked_field_raises(column: str) -> None:
    with pytest.raises(LeakageError, match=column):
        subject_leg({**ROW, column: 12})


def test_snapshot_excludes_everything_after_cutoff() -> None:
    assert set(ROW) == set(SUBJECT_COLUMNS)
    still_flying = inbound_leg(
        200, actual_dep_utc=T0 - timedelta(hours=1), actual_arr_utc=T0 + timedelta(hours=1)
    )
    snapshot = build_snapshot(ROW, [still_flying], weather())
    inbound = snapshot.prev_legs[0]
    assert (inbound.status, inbound.arr_delay_min, inbound.actual_arr_utc) == ("active", None, None)
    assert [o.raw_metar for o in snapshot.dep_wx] == ["KORD 121751Z 10SM CLR"]
    assert snapshot.subject.arr_delay_min is None


def test_tampered_snapshot_is_rejected() -> None:
    snapshot = build_snapshot(ROW, [inbound_leg(20)], weather())
    for bad in (
        snapshot.model_copy(
            update={"subject": snapshot.subject.model_copy(update={"arr_delay_min": 40})}
        ),
        snapshot.model_copy(update={"prev_legs": [inbound_leg(500)]}),
    ):
        with pytest.raises(LeakageError):
            assert_no_leakage(bad)
    assert mask_as_of(inbound_leg(20), T0).arr_delay_min == 20


@pytest.mark.parametrize(
    "minutes,expected",
    [
        ((30, 0, 0, 0, 0), CauseLabel.CARRIER),
        ((10, 0, 0, 0, 25), CauseLabel.LATE_AIRCRAFT),
        ((20, 20, 0, 0, 0), CauseLabel.MIXED),
        ((10, 10, 10, 0, 0), CauseLabel.MIXED),
        ((0, 0, 0, 0, 0), CauseLabel.UNKNOWN),
    ],
)
def test_label(minutes: tuple[int, ...], expected: CauseLabel) -> None:
    columns = ["CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"]
    assert label_of(dict(zip(columns, minutes, strict=True))) is expected


def test_rules_baseline() -> None:
    assert baselines.rules(build_snapshot(ROW, [inbound_leg(45)], weather())) == "LATE_AIRCRAFT"
    assert baselines.rules(build_snapshot(ROW, [inbound_leg(0)], weather())) == "CARRIER"


def test_bts_times_are_converted_from_local_and_columns_are_checked() -> None:
    columns = [
        "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Tail_Number",
        "Origin", "Dest", "CRSDepTime", "CRSElapsedTime", "DepDelay", "ArrDelay", "Cancelled",
        "Diverted", "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay",
        "LateAircraftDelay",
    ]  # fmt: skip
    values = ["2024-01-07", "AA", "295", "N938NN", "ORD", "PBI", "1850", "183.00"] + ["0"] * 9
    frame = pl.DataFrame({c: [v] for c, v in zip(columns, values, strict=True)})
    out = transform(frame).row(0, named=True)
    assert (out["dep_icao"], out["arr_icao"]) == ("KORD", "KPBI")
    assert out["sched_dep_utc"].isoformat() == "2024-01-08T00:50:00+00:00"
    with pytest.raises(ValueError, match="missing"):
        transform(frame.drop("NASDelay"))
