"""Download BTS On-Time months and store the needed columns as parquet.

Usage: python -m delay_copilot.backtest.ingest_bts 2023-01 2023-04 ...
"""

import io
import sys
import zipfile

import httpx
import polars as pl

from delay_copilot.airports import by_iata
from delay_copilot.config import DATA_DIR

URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)
CAUSE_COLUMNS = ["CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"]
FLOATS = ["CRSElapsedTime", "DepDelay", "ArrDelay", "Cancelled", "Diverted", *CAUSE_COLUMNS]
STRINGS = [
    "FlightDate",
    "Reporting_Airline",
    "Flight_Number_Reporting_Airline",
    "Tail_Number",
    "Origin",
    "Dest",
    "CRSDepTime",
]
BTS_DIR = DATA_DIR / "bts"


def transform(frame: pl.DataFrame) -> pl.DataFrame:
    """Add ICAO codes and UTC scheduled times (BTS times are airport-local)."""
    missing = sorted(set(STRINGS + FLOATS) - set(frame.columns))
    if missing:
        raise ValueError(f"BTS columns differ from what ingest assumes; missing {missing}")
    frame = frame.select(
        *[pl.col(c) for c in STRINGS],
        *[pl.col(c).cast(pl.Float64, strict=False) for c in FLOATS],
    )
    codes = sorted(set(frame["Origin"]) | set(frame["Dest"]))
    found = [a for a in (by_iata(c) for c in codes) if a and a.tz]
    ref = pl.DataFrame(
        {
            "iata": [a.iata for a in found],
            "icao": [a.icao for a in found],
            "tz": [a.tz for a in found],
        }
    )
    hhmm = pl.col("CRSDepTime").str.zfill(4)
    frame = (
        frame.join(ref.rename({"iata": "Origin", "icao": "dep_icao"}), on="Origin")
        .join(ref.select(Dest="iata", arr_icao="icao"), on="Dest")
        .with_columns(
            local=pl.col("FlightDate").str.to_date().cast(pl.Datetime)
            + pl.duration(
                hours=hhmm.str.slice(0, 2).cast(pl.Int32),
                minutes=hhmm.str.slice(2, 2).cast(pl.Int32),
            )
        )
    )
    parts = [
        group.with_columns(
            sched_dep_utc=pl.col("local")
            .dt.replace_time_zone(str(tz), ambiguous="earliest", non_existent="null")
            .dt.convert_time_zone("UTC")
        )
        for (tz,), group in frame.group_by(["tz"])
    ]
    return (
        pl.concat(parts)
        .filter(pl.col("sched_dep_utc").is_not_null() & pl.col("CRSElapsedTime").is_not_null())
        .with_columns(
            sched_arr_utc=pl.col("sched_dep_utc")
            + pl.duration(minutes=pl.col("CRSElapsedTime").cast(pl.Int64))
        )
        .drop("local", "tz")
    )


def ingest(year: int, month: int) -> None:
    target = BTS_DIR / f"{year}-{month:02d}.parquet"
    if target.exists():
        print(f"{target.name}: already ingested")
        return
    BTS_DIR.mkdir(parents=True, exist_ok=True)
    response = httpx.get(URL.format(year=year, month=month), timeout=900, follow_redirects=True)
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".csv"))
        raw = pl.read_csv(
            archive.read(name),
            columns=STRINGS + FLOATS,
            infer_schema=False,
            encoding="utf8-lossy",
        )
    frame = transform(raw)
    frame.write_parquet(target)
    print(f"{target.name}: {frame.height} rows kept of {raw.height}")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        year, month = arg.split("-")
        ingest(int(year), int(month))
