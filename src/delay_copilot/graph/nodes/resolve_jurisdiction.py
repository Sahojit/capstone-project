"""Turn the frozen diagnosis into the facts the rule engines need, then pick the law."""

from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from delay_copilot.airports import by_icao, great_circle_km
from delay_copilot.graph.state import DiagnosisState
from delay_copilot.rights import jurisdiction
from delay_copilot.rights.facts import Facts
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import FlightLeg

COUNTRY_TZ = {"IN": "Asia/Kolkata"}  # one zone for the whole country


def local_minute(leg: FlightLeg) -> int | None:
    airport = by_icao(leg.dep_icao)
    zone = (airport.tz if airport else "") or COUNTRY_TZ.get(airport.country if airport else "")
    if not zone:
        return None
    local = leg.sched_dep_utc.astimezone(ZoneInfo(zone))
    return local.hour * 60 + local.minute


def build_facts(state: DiagnosisState) -> Facts:
    subject = FlightLeg.model_validate(state["subject"])
    dep, arr = by_icao(subject.dep_icao), by_icao(subject.arr_icao)
    block = round((subject.sched_arr_utc - subject.sched_dep_utc).total_seconds() / 60)
    root = CauseLabel(state["diagnosis"]["root_cause"])
    event = "cancellation" if subject.status == "cancelled" else "delay"
    base: dict[str, Any] = {
        "event": event,
        "flight_date": date.fromisoformat(state["date"]),
        "dep_country": dep.country if dep else "",
        "arr_country": arr.country if arr else "",
        "distance_km": great_circle_km(dep, arr) if dep and arr else 0.0,
        "cause": root,
        "block_time_min": block,
        "sched_dep_local_minute": local_minute(subject),
        "dep_delay_min": subject.dep_delay_min,
        "arr_delay_min": subject.arr_delay_min,
    }
    given = state.get("passenger") or {}
    overrides = {
        key: value
        for key, value in given.items()
        if value is not None and key in Facts.model_fields
    }
    return Facts.model_validate({**base, **overrides})


async def resolve_jurisdiction(state: DiagnosisState) -> dict[str, Any]:
    facts = build_facts(state)
    where = jurisdiction.resolve(facts)
    return {
        "facts": facts.model_dump(mode="json"),
        "jurisdiction": where.model_dump(mode="json"),
    }
