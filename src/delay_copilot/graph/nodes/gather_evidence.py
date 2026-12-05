from datetime import date
from typing import Any

from delay_copilot.graph.state import DiagnosisState
from delay_copilot.schemas.evidence import FlightLeg, SourceRef, WxObs
from delay_copilot.tools.airport_wx import AirportWeather
from delay_copilot.tools.prev_leg import FlightProvider, prev_legs


async def gather_evidence(
    state: DiagnosisState, provider: FlightProvider, weather: AirportWeather, hops: int
) -> dict[str, Any]:
    subject = FlightLeg.model_validate(state["subject"])
    chain, refs = await prev_legs(provider, subject, date.fromisoformat(state["date"]), hops)

    dep_wx: list[WxObs] = []
    seen: set[str] = set()
    for leg in [subject, *chain]:
        if leg.dep_icao in seen:
            continue
        seen.add(leg.dep_icao)
        obs, ref = await weather.observations(leg.dep_icao, leg.sched_dep_utc)
        dep_wx += obs
        refs.append(ref)
    arr_wx, arr_ref = await weather.observations(subject.arr_icao, subject.sched_arr_utc)
    refs.append(arr_ref)
    taf, taf_ref = await weather.taf(subject.dep_icao, subject.sched_dep_utc)
    if taf_ref:
        refs.append(taf_ref)

    sources = [SourceRef.model_validate(s) for s in state["sources"]] + refs
    return {
        "prev_legs": [leg.model_dump(mode="json") for leg in chain],
        "dep_wx": [o.model_dump(mode="json") for o in dep_wx],
        "arr_wx": [o.model_dump(mode="json") for o in arr_wx],
        "dep_taf_raw": taf,
        "sources": [s.model_dump(mode="json") for s in sources],
    }
