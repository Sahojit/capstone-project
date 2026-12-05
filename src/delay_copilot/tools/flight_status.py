"""AeroDataBox flight status.

Field names follow the published OpenAPI spec (rapidapi variant, v1.15.4.0). They have
not been verified against a live response because no API key was available.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from delay_copilot.schemas.evidence import FlightLeg, FlightState, SourceRef
from delay_copilot.tools.cache import Cache, cached_get

_STATUS: dict[str, FlightState] = {
    "Unknown": "scheduled",
    "Expected": "scheduled",
    "CheckIn": "scheduled",
    "Boarding": "scheduled",
    "GateClosed": "scheduled",
    "Delayed": "scheduled",
    "Departed": "active",
    "EnRoute": "active",
    "Approaching": "active",
    "Arrived": "landed",
    "Canceled": "cancelled",
    "CanceledUncertain": "cancelled",
    "Diverted": "diverted",
}


class UnexpectedResponse(RuntimeError):
    """The provider's response shape differs from what this tool expects."""


class FlightNotFound(LookupError):
    pass


def _time(movement: dict[str, Any], key: str) -> datetime | None:
    node = movement.get(key)
    if not node:
        return None
    return datetime.fromisoformat(node["utc"]).astimezone(UTC)


def _minutes(later: datetime | None, earlier: datetime) -> int | None:
    return None if later is None else round((later - earlier).total_seconds() / 60)


def parse_flight(item: dict[str, Any]) -> FlightLeg:
    try:
        dep, arr = item["departure"], item["arrival"]
        status = _STATUS[item["status"]]
        sched_dep = _time(dep, "scheduledTime")
        sched_arr = _time(arr, "scheduledTime")
        if sched_dep is None or sched_arr is None:
            raise UnexpectedResponse("scheduledTime missing")
        dep_best = _time(dep, "runwayTime") or _time(dep, "revisedTime")
        arr_best = _time(arr, "runwayTime") or _time(arr, "revisedTime")
        departed = status in ("active", "landed", "diverted")
        landed = status == "landed"
        return FlightLeg(
            flight_no=item["number"].replace(" ", ""),
            tail=(item.get("aircraft") or {}).get("reg"),
            dep_icao=dep["airport"]["icao"],
            arr_icao=arr["airport"]["icao"],
            sched_dep_utc=sched_dep,
            actual_dep_utc=dep_best if departed else None,
            sched_arr_utc=sched_arr,
            actual_arr_utc=arr_best if landed else None,
            status=status,
            # Before departure/arrival these are the provider's current estimates.
            dep_delay_min=_minutes(dep_best, sched_dep),
            arr_delay_min=_minutes(arr_best, sched_arr),
        )
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise UnexpectedResponse(f"unexpected AeroDataBox shape: {exc!r}") from exc


class AeroDataBox:
    def __init__(self, client: httpx.AsyncClient, cache: Cache, key: str, host: str) -> None:
        self.client, self.cache, self.key, self.host = client, cache, key, host

    async def _query(self, by: str, value: str, day: date) -> tuple[list[FlightLeg], SourceRef]:
        path = f"/flights/{by}/{value}/{day.isoformat()}"
        hit = await cached_get(
            self.client,
            self.cache,
            f"https://{self.host}{path}",
            params={"dateLocalRole": "Departure"},
            headers={"X-RapidAPI-Key": self.key, "X-RapidAPI-Host": self.host},
            ttl=timedelta(minutes=5),
        )
        if not isinstance(hit.payload, list):
            raise UnexpectedResponse("expected a JSON array of flights")
        ref = SourceRef(source="aerodatabox", endpoint=path, fetched_utc=hit.fetched_utc)
        return [parse_flight(item) for item in hit.payload], ref

    async def flight_status(self, flight_no: str, day: date) -> tuple[FlightLeg, SourceRef]:
        legs, ref = await self._query("number", flight_no.replace(" ", "").upper(), day)
        if not legs:
            raise FlightNotFound(f"{flight_no} on {day}")
        return min(legs, key=lambda leg: leg.sched_dep_utc), ref

    async def legs_by_tail(self, tail: str, day: date) -> tuple[list[FlightLeg], SourceRef]:
        return await self._query("reg", tail, day)
