from datetime import date
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError

from delay_copilot.config import Settings
from delay_copilot.db.models import DiagnosisRecord
from delay_copilot.db.repo import MemoryRepo
from delay_copilot.graph.build import Services, build_graph
from delay_copilot.graph.nodes.classify_cause import Classification, resolve_path
from delay_copilot.graph.nodes.trace_propagation import trace
from delay_copilot.graph.runner import run_diagnosis
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.evidence import FlightLeg, SourceRef, compute_hash
from tests.conftest import T0, FakeLlm, answer, inbound_leg, make_leg, make_snapshot


def test_snapshot_hash_is_stable_and_content_sensitive() -> None:
    first, second = make_snapshot(), make_snapshot()
    assert first == second and first.snapshot_hash == compute_hash(first)
    assert make_snapshot([inbound_leg(50)]).snapshot_hash != first.snapshot_hash


@pytest.mark.parametrize("bad", ["$.nope", "$.dep_wx[0].icao", "subject", "$.subject..x"])
def test_citations_must_point_at_real_paths(bad: str) -> None:
    snapshot = make_snapshot().model_dump(mode="json")
    with pytest.raises(KeyError):
        resolve_path(snapshot, bad)
    with pytest.raises(ValidationError):
        Classification.model_validate(answer("CARRIER", bad), context={"snapshot": snapshot})


def test_empty_citations_rejected() -> None:
    with pytest.raises(ValidationError):
        Classification.model_validate({**answer("CARRIER"), "evidence_citations": []})


async def test_propagation_reaches_root_cause() -> None:
    snapshot = make_snapshot([inbound_leg(85)])
    llm = FakeLlm(answer("WEATHER"))
    root, chain, _ = await trace(snapshot, CauseLabel.LATE_AIRCRAFT, llm, "m", 3)
    assert root is CauseLabel.WEATHER and len(chain) == 2 and llm.calls == 1


async def test_propagation_stops_when_inbound_was_on_time() -> None:
    llm = FakeLlm(answer("WEATHER"))
    root, chain, _ = await trace(
        make_snapshot([inbound_leg(3)]), CauseLabel.LATE_AIRCRAFT, llm, "m", 3
    )
    assert root is CauseLabel.LATE_AIRCRAFT and llm.calls == 0 and "not supported" in chain[-1]


class StubProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def flight_status(self, flight_no: str, day: date) -> tuple[FlightLeg, SourceRef]:
        self.calls += 1
        return make_leg(), SourceRef(source="bts", endpoint="/f", fetched_utc=T0)

    async def legs_by_tail(self, tail: str, day: date) -> tuple[list[FlightLeg], SourceRef]:
        return [inbound_leg(85)], SourceRef(source="bts", endpoint="/t", fetched_utc=T0)


class StubWeather:
    async def observations(self, icao: str, at: Any) -> tuple[list[Any], SourceRef]:
        return [], SourceRef(source="iem", endpoint="/w", fetched_utc=T0)

    async def taf(self, icao: str, at: Any) -> tuple[None, None]:
        return None, None


def services(llm: Any, provider: StubProvider | None = None) -> Services:
    cfg = Settings(_env_file=None, litellm_classify_model="test/model")  # type: ignore[call-arg]
    return Services(cfg, provider or StubProvider(), StubWeather(), llm)  # type: ignore[arg-type]


async def new_record(repo: MemoryRepo, diagnosis_id: str) -> None:
    await repo.create(
        DiagnosisRecord(
            id=diagnosis_id,
            status="pending",
            flight_no="AA100",
            flight_date="2024-01-12",
            passenger={},
            events=[],
        )
    )


ID = "00000000-0000-0000-0000-000000000001"


async def test_resumes_from_checkpoint_instead_of_restarting() -> None:
    class Flaky(FakeLlm):
        failed = False

        async def structured(self, *args: Any, **kwargs: Any) -> Any:
            if not self.failed:
                self.failed = True
                raise KeyboardInterruptLike
            return await super().structured(*args, **kwargs)

    class KeyboardInterruptLike(Exception):
        pass

    provider, repo, saver = StubProvider(), MemoryRepo(), InMemorySaver()
    graph = build_graph(services(Flaky(answer("CARRIER")), provider), saver)
    await new_record(repo, ID)
    await run_diagnosis(graph, repo, ID)
    assert repo.records[ID].status == "failed"
    repo.records[ID].status = "running"  # what a killed process leaves behind
    await run_diagnosis(graph, repo, ID)
    record = repo.records[ID]
    assert record.status == "done" and provider.calls == 1  # resolve_flight not repeated
    assert record.result is not None and record.result["primary_cause"] == "CARRIER"
    nodes = [e["node"] for e in record.events]
    assert len(nodes) == len(set(nodes))
