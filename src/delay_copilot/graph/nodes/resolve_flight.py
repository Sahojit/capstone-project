from datetime import date
from typing import Any

from delay_copilot.graph.state import DiagnosisState
from delay_copilot.tools.prev_leg import FlightProvider


async def resolve_flight(state: DiagnosisState, provider: FlightProvider) -> dict[str, Any]:
    leg, ref = await provider.flight_status(state["flight_no"], date.fromisoformat(state["date"]))
    return {"subject": leg.model_dump(mode="json"), "sources": [ref.model_dump(mode="json")]}
