"""Deterministic airport reference lookups over the committed airports.csv."""

import csv
import math
from dataclasses import dataclass
from functools import lru_cache

from delay_copilot.config import PACKAGE_DIR


@dataclass(frozen=True)
class Airport:
    icao: str
    iata: str
    lat: float
    lon: float
    country: str
    tz: str


@lru_cache
def _index() -> tuple[dict[str, Airport], dict[str, Airport]]:
    by_icao: dict[str, Airport] = {}
    by_iata: dict[str, Airport] = {}
    with (PACKAGE_DIR / "airports.csv").open() as fh:
        for row in csv.DictReader(fh):
            airport = Airport(
                row["icao"],
                row["iata"],
                float(row["lat"]),
                float(row["lon"]),
                row["country"],
                row["tz"],
            )
            by_icao[airport.icao] = airport
            by_iata[airport.iata] = airport
    return by_icao, by_iata


def by_icao(code: str) -> Airport | None:
    return _index()[0].get(code.upper())


def by_iata(code: str) -> Airport | None:
    return _index()[1].get(code.upper())


def great_circle_km(a: Airport, b: Airport) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat, dlon = lat2 - lat1, math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(h))
