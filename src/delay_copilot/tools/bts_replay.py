"""Replay provider: real historical flights from BTS parquet, queried in place with DuckDB."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from delay_copilot.schemas.evidence import FlightLeg, SourceRef
from delay_copilot.tools.flight_status import FlightNotFound


def leg_from_row(row: dict[str, Any]) -> FlightLeg:
    sched_dep: datetime = row["sched_dep_utc"].astimezone(UTC)
    sched_arr: datetime = row["sched_arr_utc"].astimezone(UTC)
    cancelled, diverted = bool(row.get("Cancelled")), bool(row.get("Diverted"))
    dep_delay, arr_delay = row.get("DepDelay"), row.get("ArrDelay")
    status = "cancelled" if cancelled else "diverted" if diverted else "landed"
    return FlightLeg(
        flight_no=f"{row['Reporting_Airline']}{row['Flight_Number_Reporting_Airline']}",
        tail=row.get("Tail_Number") or None,
        dep_icao=row["dep_icao"],
        arr_icao=row["arr_icao"],
        sched_dep_utc=sched_dep,
        actual_dep_utc=None if dep_delay is None else sched_dep + timedelta(minutes=dep_delay),
        sched_arr_utc=sched_arr,
        actual_arr_utc=None if arr_delay is None else sched_arr + timedelta(minutes=arr_delay),
        status=status,  # type: ignore[arg-type]
        dep_delay_min=None if dep_delay is None else round(dep_delay),
        arr_delay_min=None if arr_delay is None else round(arr_delay),
    )


class BtsReplay:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def _query(self, where: str, params: list[Any]) -> list[FlightLeg]:
        files = sorted(str(p) for p in self.directory.glob("*.parquet"))
        if not files:
            raise FlightNotFound("no BTS parquet ingested; run backtest.ingest_bts")
        with duckdb.connect() as con:
            con.execute("SET TimeZone='UTC'")
            cursor = con.execute(
                f"SELECT * FROM read_parquet(?) WHERE {where} ORDER BY sched_dep_utc",
                [files, *params],
            )
            names = [d[0] for d in cursor.description]
            rows = [dict(zip(names, values, strict=True)) for values in cursor.fetchall()]
        return [leg_from_row(r) for r in rows]

    def _ref(self, endpoint: str, day: date) -> SourceRef:
        # Historical files are immutable; a fixed timestamp keeps snapshot hashes stable.
        path = self.directory / f"{day:%Y-%m}.parquet"
        stamp = path.stat().st_mtime if path.exists() else 0
        return SourceRef(
            source="bts", endpoint=endpoint, fetched_utc=datetime.fromtimestamp(int(stamp), UTC)
        )

    async def flight_status(self, flight_no: str, day: date) -> tuple[FlightLeg, SourceRef]:
        code = flight_no.replace(" ", "").upper()
        legs = self._query(
            "FlightDate = ? AND Reporting_Airline = ? AND Flight_Number_Reporting_Airline = ?",
            [day.isoformat(), code[:2], code[2:]],
        )
        if not legs:
            raise FlightNotFound(f"{flight_no} on {day} not in ingested BTS data")
        return legs[0], self._ref(f"/flight/{code}/{day}", day)

    async def legs_by_tail(self, tail: str, day: date) -> tuple[list[FlightLeg], SourceRef]:
        legs = self._query("FlightDate = ? AND Tail_Number = ?", [day.isoformat(), tail])
        return legs, self._ref(f"/tail/{tail}/{day}", day)
