"""Historical METARs from the Iowa Environmental Mesonet ASOS archive (design decision 8).

Usage: python -m delay_copilot.backtest.ingest_iem_wx 2023-01 2024-07 ...
"""

import io
import sys
import time
from datetime import date, timedelta

import httpx
import polars as pl

from delay_copilot.backtest.ingest_bts import BTS_DIR
from delay_copilot.config import DATA_DIR
from delay_copilot.tools.airport_wx import IEM, iem_station
from delay_copilot.tools.cache import retry_after_seconds

WX_DIR = DATA_DIR / "wx"
BATCH = 60


def _fetch(client: httpx.Client, stations: list[str], start: date, end: date) -> str:
    params: list[tuple[str, str | int | float | bool | None]] = [("station", s) for s in stations]
    params += [
        ("data", "metar"),
        ("sts", f"{start}T00:00Z"),
        ("ets", f"{end}T00:00Z"),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("report_type", "3"),
        ("report_type", "4"),
    ]
    for attempt in range(1, 7):
        try:
            return client.get(IEM, params=params).raise_for_status().text
        except (httpx.HTTPStatusError, httpx.TransportError) as exc:
            if attempt == 6:
                raise
            time.sleep(retry_after_seconds(exc, attempt) + 5)
    raise AssertionError("unreachable")


def ingest(month: str, client: httpx.Client) -> None:
    target = WX_DIR / f"{month}.parquet"
    if target.exists():
        print(f"{month}: already ingested")
        return
    flights = pl.read_parquet(BTS_DIR / f"{month}.parquet", columns=["dep_icao", "arr_icao"])
    airports = sorted(set(flights["dep_icao"]) | set(flights["arr_icao"]))
    by_station = {iem_station(icao): icao for icao in airports}
    first = date.fromisoformat(f"{month}-01")
    start = first - timedelta(days=1)
    end = (first + timedelta(days=32)).replace(day=1) + timedelta(days=2)
    frames = []
    codes = sorted(by_station)
    for i in range(0, len(codes), BATCH):
        text = _fetch(client, codes[i : i + BATCH], start, end)
        frame = pl.read_csv(
            io.StringIO(text), infer_schema=False, quote_char=None, truncate_ragged_lines=True
        )
        frames.append(frame.select("station", "valid", "metar"))
        time.sleep(1)  # be polite to a free public archive
    combined = (
        pl.concat(frames)
        .filter(pl.col("metar").is_not_null() & (pl.col("metar") != "M"))
        .with_columns(
            icao=pl.col("station").replace_strict(by_station, default=None),
            valid=pl.col("valid").str.to_datetime("%Y-%m-%d %H:%M", time_zone="UTC"),
        )
        .filter(pl.col("icao").is_not_null())
        .select("icao", "valid", "metar")
    )
    WX_DIR.mkdir(parents=True, exist_ok=True)
    combined.write_parquet(target)
    covered = combined["icao"].n_unique()
    print(
        f"{month}: {combined.height} observations, {covered}/{len(airports)} airports", flush=True
    )


def main(months: list[str]) -> None:
    with httpx.Client(timeout=600, headers={"User-Agent": "delay-copilot"}) as client:
        for month in months:
            ingest(month, client)


if __name__ == "__main__":
    main(sys.argv[1:])
