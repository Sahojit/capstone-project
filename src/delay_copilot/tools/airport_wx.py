"""Airport weather: aviationweather.gov for recent data, IEM ASOS archive for history."""

import csv
import io
from datetime import UTC, datetime, timedelta

import httpx

from delay_copilot.airports import by_icao
from delay_copilot.schemas.evidence import SourceRef, WxObs
from delay_copilot.tools.cache import Cache, cached_get
from delay_copilot.tools.metar import parse_metar

AWC = "https://aviationweather.gov/api/data"
IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
AWC_RETENTION = timedelta(days=14)
MAX_OBS = 3


def iem_station(icao: str) -> str:
    """IEM uses the three-letter FAA id for contiguous-US stations, ICAO elsewhere."""
    airport = by_icao(icao)
    if airport and airport.country == "US" and icao.startswith("K"):
        return icao[1:]
    return icao


class AirportWeather:
    def __init__(self, client: httpx.AsyncClient, cache: Cache) -> None:
        self.client, self.cache = client, cache

    async def observations(self, icao: str, at: datetime) -> tuple[list[WxObs], SourceRef]:
        """Latest observations at or before `at`, most recent first."""
        at = at.astimezone(UTC)
        if datetime.now(UTC) - at > AWC_RETENTION:
            return await self._iem(icao, at)
        end = min(at, datetime.now(UTC))
        params = {
            "ids": icao,
            "format": "json",
            "hours": "3",
            "date": end.strftime("%Y%m%d_%H%M"),
        }
        hit = await cached_get(
            self.client,
            self.cache,
            f"{AWC}/metar",
            params=params,
            ttl=timedelta(minutes=10),
        )
        obs = [
            parse_metar(icao, datetime.fromtimestamp(row["obsTime"], UTC), row["rawOb"])
            for row in hit.payload
        ]
        obs = sorted((o for o in obs if o.obs_time_utc <= at), key=lambda o: o.obs_time_utc)
        ref = SourceRef(source="aviationweather", endpoint="/metar", fetched_utc=hit.fetched_utc)
        return obs[::-1][:MAX_OBS], ref

    async def _iem(self, icao: str, at: datetime) -> tuple[list[WxObs], SourceRef]:
        start = at - timedelta(hours=3)
        params = {
            "station": iem_station(icao),
            "data": "metar",
            "sts": start.strftime("%Y-%m-%dT%H:%MZ"),
            "ets": (at + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%MZ"),
            "tz": "Etc/UTC",
            "format": "onlycomma",
            # routine + special reports only, matching the backtest ingest
            "report_type": "3,4",
        }
        hit = await cached_get(
            self.client,
            self.cache,
            IEM,
            params=params,
            ttl=timedelta(days=365),
            decode=lambda r: r.text,
        )
        obs = []
        for row in csv.DictReader(io.StringIO(hit.payload)):
            when = datetime.strptime(row["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
            if when <= at and row["metar"] not in ("", "M"):
                obs.append(parse_metar(icao, when, row["metar"]))
        obs.sort(key=lambda o: o.obs_time_utc, reverse=True)
        ref = SourceRef(
            source="iem", endpoint="/cgi-bin/request/asos.py", fetched_utc=hit.fetched_utc
        )
        return obs[:MAX_OBS], ref

    async def taf(self, icao: str, at: datetime) -> tuple[str | None, SourceRef | None]:
        if datetime.now(UTC) - at > AWC_RETENTION:
            return None, None
        hit = await cached_get(
            self.client,
            self.cache,
            f"{AWC}/taf",
            params={"ids": icao, "format": "json"},
            ttl=timedelta(minutes=30),
        )
        ref = SourceRef(source="aviationweather", endpoint="/taf", fetched_utc=hit.fetched_utc)
        return (hit.payload[0]["rawTAF"] if hit.payload else None), ref
