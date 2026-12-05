"""Pre-departure snapshots for the backtest. The leakage guard lives here.

The prediction time (cutoff) is the subject's scheduled departure. Nothing observed after
that instant, and nothing about how the subject flight turned out, may enter a snapshot.
"""

import bisect
import json
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from delay_copilot.backtest.ingest_bts import BTS_DIR, CAUSE_COLUMNS
from delay_copilot.backtest.ingest_iem_wx import WX_DIR
from delay_copilot.config import DATA_DIR
from delay_copilot.graph.nodes.freeze_snapshot import freeze
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import EvidenceSnapshot, FlightLeg, SourceRef, WxObs
from delay_copilot.tools.bts_replay import leg_from_row
from delay_copilot.tools.metar import parse_metar
from delay_copilot.tools.prev_leg import chain_backwards

SUBJECT_COLUMNS = (
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "Tail_Number",
    "dep_icao",
    "arr_icao",
    "sched_dep_utc",
    "sched_arr_utc",
)
FORBIDDEN = frozenset(
    {"DepDelay", "ArrDelay", "DepTime", "ArrTime", "Cancelled", "Diverted", *CAUSE_COLUMNS}
)
LABEL_FOR_COLUMN = dict(
    zip(
        CAUSE_COLUMNS,
        [
            CauseLabel.CARRIER,
            CauseLabel.WEATHER,
            CauseLabel.NAS,
            CauseLabel.SECURITY,
            CauseLabel.LATE_AIRCRAFT,
        ],
        strict=True,
    )
)
TRAIN_MONTHS = ["2023-01", "2023-04", "2023-07", "2023-10"]
TEST_MONTHS = ["2024-01", "2024-07"]
TRAIN_PER_CLASS = 4000
TEST_PER_CLASS = 700
SEED = 42


class LeakageError(ValueError):
    pass


def label_of(row: Mapping[str, Any]) -> CauseLabel:
    """argmax of the five BTS cause-minute columns; MIXED when no bucket is over 50%."""
    minutes = {c: float(row.get(c) or 0) for c in CAUSE_COLUMNS}
    total = sum(minutes.values())
    if total <= 0:
        return CauseLabel.UNKNOWN
    top = max(CAUSE_COLUMNS, key=lambda c: minutes[c])
    return LABEL_FOR_COLUMN[top] if minutes[top] > total / 2 else CauseLabel.MIXED


def subject_leg(row: Mapping[str, Any]) -> FlightLeg:
    leaked = sorted(FORBIDDEN & set(row))
    if leaked:
        raise LeakageError(f"outcome columns must not reach the snapshot builder: {leaked}")
    return leg_from_row(dict(row)).model_copy(update={"status": "scheduled"})


def mask_as_of(leg: FlightLeg, cutoff: datetime) -> FlightLeg:
    """Reduce an earlier leg to what was knowable at `cutoff`."""
    departed = leg.actual_dep_utc is not None and leg.actual_dep_utc <= cutoff
    arrived = leg.actual_arr_utc is not None and leg.actual_arr_utc <= cutoff
    if arrived:
        return leg
    update: dict[str, Any] = {
        "actual_arr_utc": None,
        "arr_delay_min": None,
        "status": "active" if departed else "scheduled",
    }
    if not departed:
        update.update(actual_dep_utc=None, dep_delay_min=None)
    return leg.model_copy(update=update)


def assert_no_leakage(snapshot: EvidenceSnapshot) -> None:
    cutoff = snapshot.subject.sched_dep_utc
    s = snapshot.subject
    if (
        s.status != "scheduled"
        or s.actual_dep_utc
        or s.actual_arr_utc
        or s.dep_delay_min is not None
        or s.arr_delay_min is not None
    ):
        raise LeakageError("subject leg carries outcome information")
    for leg in snapshot.prev_legs:
        for stamp in (leg.actual_dep_utc, leg.actual_arr_utc):
            if stamp and stamp > cutoff:
                raise LeakageError(f"{leg.flight_no}: event after cutoff {cutoff}")
        if leg.arr_delay_min is not None and leg.actual_arr_utc is None:
            raise LeakageError(f"{leg.flight_no}: arrival delay known before arrival")
        if leg.dep_delay_min is not None and leg.actual_dep_utc is None:
            raise LeakageError(f"{leg.flight_no}: departure delay known before departure")
    for obs in [*snapshot.dep_wx, *snapshot.arr_wx]:
        if obs.obs_time_utc > cutoff:
            raise LeakageError(f"{obs.icao}: weather observed after cutoff")


class WeatherIndex:
    def __init__(self, frames: list[pl.DataFrame]) -> None:
        self.times: dict[str, list[datetime]] = {}
        self.metars: dict[str, list[str]] = {}
        merged = pl.concat(frames).unique(["icao", "valid"]).sort("icao", "valid")
        for (icao,), group in merged.group_by(["icao"], maintain_order=True):
            self.times[str(icao)] = group["valid"].to_list()
            self.metars[str(icao)] = group["metar"].to_list()

    def latest(self, icao: str, at: datetime, count: int = 3) -> list[WxObs]:
        times = self.times.get(icao, [])
        end = bisect.bisect_right(times, at)
        found = []
        for i in range(end - 1, max(end - 1 - count, -1), -1):
            if at - times[i] > timedelta(hours=3):
                break
            found.append(parse_metar(icao, times[i], self.metars[icao][i]))
        return found


def build_snapshot(
    row: Mapping[str, Any],
    earlier: list[FlightLeg],
    weather: WeatherIndex,
    hops: int = 3,
) -> EvidenceSnapshot:
    subject = subject_leg(row)
    cutoff = subject.sched_dep_utc
    chain = [mask_as_of(leg, cutoff) for leg in chain_backwards(subject, earlier, hops)]
    dep_wx: list[WxObs] = []
    for icao in dict.fromkeys([subject.dep_icao, *(leg.dep_icao for leg in chain)]):
        at = next(leg.sched_dep_utc for leg in [subject, *chain] if leg.dep_icao == icao)
        dep_wx += weather.latest(icao, at)
    snapshot = freeze(
        subject=subject,
        prev_legs=chain,
        dep_wx=dep_wx,
        arr_wx=weather.latest(subject.arr_icao, cutoff),
        dep_taf_raw=None,
        sources=[SourceRef(source="bts", endpoint="/backtest", fetched_utc=cutoff)],
    )
    assert_no_leakage(snapshot)
    return snapshot


def _sample(con: duckdb.DuckDBPyConnection, months: list[str], per_class: int) -> pl.DataFrame:
    files = [str(BTS_DIR / f"{m}.parquet") for m in months]
    causes = ", ".join(CAUSE_COLUMNS)
    cursor = con.execute(
        f"SELECT {', '.join(SUBJECT_COLUMNS)}, {causes} FROM read_parquet(?) "
        "WHERE Cancelled = 0 AND Diverted = 0 AND ArrDelay >= 15 AND Tail_Number IS NOT NULL "
        "AND CarrierDelay IS NOT NULL "
        "ORDER BY md5(concat_ws('|', FlightDate, Reporting_Airline, "
        f"Flight_Number_Reporting_Airline, Origin, '{SEED}'))",
        [files],
    )
    names = [d[0] for d in cursor.description]
    taken: dict[CauseLabel, int] = defaultdict(int)
    chosen: list[dict[str, Any]] = []
    while batch := cursor.fetchmany(20_000):
        for values in batch:
            row = dict(zip(names, values, strict=True))
            label = label_of(row)
            if label is CauseLabel.UNKNOWN or taken[label] >= per_class:
                continue
            taken[label] += 1
            row["label"] = label.value
            row["id"] = len(chosen)
            chosen.append(row)
    return pl.DataFrame(chosen, infer_schema_length=None)


def build(split: str, months: list[str], per_class: int) -> Path:
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    sample = _sample(con, months, per_class)
    keys = sample.select("id", tail="Tail_Number", cutoff="sched_dep_utc")
    con.register("sample", keys.to_arrow())
    files = [str(BTS_DIR / f"{m}.parquet") for m in months]
    cursor = con.execute(
        "SELECT s.id, f.* FROM sample s JOIN read_parquet(?) f ON f.Tail_Number = s.tail "
        "AND f.sched_dep_utc < s.cutoff AND f.sched_dep_utc >= s.cutoff - INTERVAL 30 HOUR",
        [files],
    )
    names = [d[0] for d in cursor.description]
    earlier: dict[int, list[FlightLeg]] = defaultdict(list)
    while batch := cursor.fetchmany(20_000):
        for values in batch:
            row = dict(zip(names, values, strict=True))
            earlier[row["id"]].append(leg_from_row(row))
    weather = WeatherIndex([pl.read_parquet(WX_DIR / f"{m}.parquet") for m in months])
    target = DATA_DIR / f"snapshots_{split}.jsonl"
    with target.open("w") as out:
        for row in sample.iter_rows(named=True):
            subject = {k: row[k] for k in SUBJECT_COLUMNS}
            for key in ("sched_dep_utc", "sched_arr_utc"):
                subject[key] = subject[key].astimezone(UTC)
            snapshot = build_snapshot(subject, earlier[row["id"]], weather)
            record = {"label": row["label"], "snapshot": snapshot.model_dump(mode="json")}
            out.write(json.dumps(record) + "\n")
    print(split, sample.height, dict(sample["label"].value_counts().iter_rows()))
    return target


def load(split: str) -> list[tuple[CauseLabel, EvidenceSnapshot]]:
    rows = []
    for line in (DATA_DIR / f"snapshots_{split}.jsonl").read_text().splitlines():
        record = json.loads(line)
        snapshot = EvidenceSnapshot.model_validate(record["snapshot"])
        assert_no_leakage(snapshot)
        rows.append((CauseLabel(record["label"]), snapshot))
    return rows


def main() -> None:
    build("train", TRAIN_MONTHS, TRAIN_PER_CLASS)
    build("test", TEST_MONTHS, TEST_PER_CLASS)


if __name__ == "__main__":
    main()
