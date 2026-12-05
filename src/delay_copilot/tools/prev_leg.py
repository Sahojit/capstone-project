"""Walk a tail number backwards from the subject leg."""

from datetime import date, timedelta
from typing import Protocol

from delay_copilot.schemas.evidence import FlightLeg, SourceRef

MAX_GROUND_TIME = timedelta(hours=24)


class FlightProvider(Protocol):
    async def flight_status(self, flight_no: str, day: date) -> tuple[FlightLeg, SourceRef]: ...
    async def legs_by_tail(self, tail: str, day: date) -> tuple[list[FlightLeg], SourceRef]: ...


def chain_backwards(subject: FlightLeg, candidates: list[FlightLeg], hops: int) -> list[FlightLeg]:
    """Most-recent-first, only legs that physically connect (arrive where the next departs)."""
    chain: list[FlightLeg] = []
    current = subject
    ordered = sorted(candidates, key=lambda leg: leg.sched_dep_utc, reverse=True)
    for leg in ordered:
        if len(chain) >= hops:
            break
        if leg.sched_dep_utc >= current.sched_dep_utc or leg.status == "cancelled":
            continue
        if leg.arr_icao != current.dep_icao:
            continue
        if current.sched_dep_utc - leg.sched_dep_utc > MAX_GROUND_TIME:
            break
        chain.append(leg)
        current = leg
    return chain


async def prev_legs(
    provider: FlightProvider, subject: FlightLeg, day: date, hops: int
) -> tuple[list[FlightLeg], list[SourceRef]]:
    if not subject.tail or hops <= 0:
        return [], []
    candidates: list[FlightLeg] = []
    refs: list[SourceRef] = []
    for query_day in (day, day - timedelta(days=1)):
        legs, ref = await provider.legs_by_tail(subject.tail, query_day)
        candidates += legs
        refs.append(ref)
    return chain_backwards(subject, candidates, hops), refs
