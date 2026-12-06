"""Explicit state machine with a fixed node order (design decision 1)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from delay_copilot.config import Settings
from delay_copilot.graph.nodes.check_entitlement import check_entitlement
from delay_copilot.graph.nodes.classify_cause import classify_cause
from delay_copilot.graph.nodes.draft_claim import draft_claim
from delay_copilot.graph.nodes.freeze_snapshot import freeze_snapshot
from delay_copilot.graph.nodes.gather_evidence import gather_evidence
from delay_copilot.graph.nodes.resolve_flight import resolve_flight
from delay_copilot.graph.nodes.resolve_jurisdiction import resolve_jurisdiction
from delay_copilot.graph.nodes.trace_propagation import trace_propagation
from delay_copilot.graph.state import DiagnosisState
from delay_copilot.llm.client import Llm
from delay_copilot.rights.retriever import Retriever
from delay_copilot.schemas.evidence import EvidenceSnapshot
from delay_copilot.tools.airport_wx import AirportWeather
from delay_copilot.tools.prev_leg import FlightProvider

Node = Callable[[DiagnosisState], Awaitable[dict[str, Any]]]


@dataclass
class Services:
    settings: Settings
    provider: FlightProvider
    weather: AirportWeather
    llm: Llm
    retriever: Retriever | None = None


def nodes(services: Services) -> list[tuple[str, Node]]:
    cfg, llm = services.settings, services.llm

    async def resolve(state: DiagnosisState) -> dict[str, Any]:
        return await resolve_flight(state, services.provider)

    async def gather(state: DiagnosisState) -> dict[str, Any]:
        return await gather_evidence(
            state, services.provider, services.weather, cfg.max_prev_leg_hops
        )

    async def classify(state: DiagnosisState) -> dict[str, Any]:
        snapshot = EvidenceSnapshot.model_validate(state["snapshot"])
        result = await classify_cause(snapshot, llm, cfg.litellm_classify_model)
        return {
            "classification": result.value.model_dump(mode="json"),
            "model_id": result.model_id,
            "latency_ms": result.latency_ms,
        }

    async def propagate(state: DiagnosisState) -> dict[str, Any]:
        return await trace_propagation(
            state, llm, cfg.litellm_classify_model, cfg.max_prev_leg_hops
        )

    async def jurisdiction_node(state: DiagnosisState) -> dict[str, Any]:
        return await resolve_jurisdiction(state)

    async def entitlement(state: DiagnosisState) -> dict[str, Any]:
        return await check_entitlement(state, services.retriever)

    async def claim(state: DiagnosisState) -> dict[str, Any]:
        return await draft_claim(state, llm, cfg.litellm_draft_model)

    return [
        ("resolve_flight", resolve),
        ("gather_evidence", gather),
        ("freeze_snapshot", freeze_snapshot),
        ("classify_cause", classify),
        ("trace_propagation", propagate),
        ("resolve_jurisdiction", jurisdiction_node),
        ("check_entitlement", entitlement),
        ("draft_claim", claim),
    ]


def build_graph(services: Services, checkpointer: BaseCheckpointSaver[Any]) -> Any:
    graph = StateGraph(DiagnosisState)
    previous = START
    for name, node in nodes(services):
        graph.add_node(name, node)  # type: ignore[call-overload]
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile(checkpointer=checkpointer)
