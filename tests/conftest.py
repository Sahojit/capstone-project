import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import respx

from delay_copilot.graph.nodes.freeze_snapshot import freeze
from delay_copilot.llm.client import LlmResult
from delay_copilot.schemas.evidence import FlightLeg, SourceRef

CASSETTES = Path(__file__).parent / "cassettes"
T0 = datetime(2024, 1, 12, 18, 0, tzinfo=UTC)


def cassette(name: str) -> Any:
    text = (CASSETTES / name).read_text()
    return json.loads(text) if name.endswith(".json") else text


@pytest.fixture(autouse=True)
def no_network() -> Any:
    """Any HTTP call not explicitly mocked fails the test."""
    with respx.mock(assert_all_called=False) as router:
        yield router


def make_leg(**changes: Any) -> FlightLeg:
    base: dict[str, Any] = {
        "flight_no": "AA100",
        "tail": "N000XX",
        "dep_icao": "KORD",
        "arr_icao": "KJFK",
        "sched_dep_utc": T0,
        "actual_dep_utc": None,
        "sched_arr_utc": T0 + timedelta(hours=2, minutes=30),
        "actual_arr_utc": None,
        "status": "scheduled",
        "dep_delay_min": None,
        "arr_delay_min": None,
    }
    return FlightLeg(**{**base, **changes})


def inbound_leg(arr_delay: int, **changes: Any) -> FlightLeg:
    sched_arr = T0 - timedelta(hours=2)
    return make_leg(
        **{
            "flight_no": "AA99",
            "dep_icao": "KDFW",
            "arr_icao": "KORD",
            "sched_dep_utc": T0 - timedelta(hours=5),
            "sched_arr_utc": sched_arr,
            "actual_arr_utc": sched_arr + timedelta(minutes=arr_delay),
            "status": "landed",
            "arr_delay_min": arr_delay,
            **changes,
        }
    )


def make_snapshot(prev: list[FlightLeg] | None = None) -> Any:
    return freeze(
        subject=make_leg(),
        prev_legs=prev or [],
        dep_wx=[],
        arr_wx=[],
        dep_taf_raw=None,
        sources=[SourceRef(source="bts", endpoint="/x", fetched_utc=T0)],
    )


class FakeLlm:
    """Returns queued payloads, validated exactly as a real response would be."""

    def __init__(self, *payloads: dict[str, Any]) -> None:
        self.payloads = list(payloads)
        self.calls = 0

    async def structured(
        self, model: str, messages: Any, response_model: Any, context: Any = None
    ) -> LlmResult[Any]:
        payload = self.payloads[min(self.calls, len(self.payloads) - 1)]
        self.calls += 1
        value = response_model.model_validate(payload, context=context)
        return LlmResult(value, model, 5, 1, 1, 0.0)


def answer(cause: str, citation: str = "$.subject.dep_icao") -> dict[str, Any]:
    return {
        "primary_cause": cause,
        "confidence": 0.8,
        "reasoning": "test",
        "evidence_citations": [citation],
    }
