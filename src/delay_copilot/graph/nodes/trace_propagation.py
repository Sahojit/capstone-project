"""LATE_AIRCRAFT is propagation, not a cause: walk the tail chain to the root."""

from typing import Any
from uuid import UUID

from delay_copilot.graph.nodes.classify_cause import classify_cause
from delay_copilot.graph.nodes.freeze_snapshot import freeze
from delay_copilot.graph.state import DiagnosisState
from delay_copilot.llm.client import Llm
from delay_copilot.schemas.diagnosis import CauseLabel, Diagnosis
from delay_copilot.schemas.evidence import EvidenceSnapshot, FlightLeg

DELAY_THRESHOLD_MIN = 15


def sub_snapshot(snapshot: EvidenceSnapshot, hop: int) -> EvidenceSnapshot:
    """Deterministic view of the frozen snapshot with previous leg `hop` as the subject."""
    leg = snapshot.prev_legs[hop]
    return freeze(
        subject=leg,
        prev_legs=snapshot.prev_legs[hop + 1 :],
        dep_wx=[o for o in snapshot.dep_wx if o.icao == leg.dep_icao],
        arr_wx=[o for o in snapshot.dep_wx if o.icao == leg.arr_icao],
        dep_taf_raw=None,
        sources=snapshot.sources,
    )


def _describe(leg: FlightLeg, cause: CauseLabel) -> str:
    delay = "unknown" if leg.arr_delay_min is None else f"{leg.arr_delay_min} min"
    return f"{leg.flight_no} {leg.dep_icao}->{leg.arr_icao} (arrival delay {delay}): {cause.value}"


async def trace(
    snapshot: EvidenceSnapshot, primary: CauseLabel, llm: Llm, model: str, max_hops: int
) -> tuple[CauseLabel, list[str], int]:
    root, chain, extra_ms = primary, [_describe(snapshot.subject, primary)], 0
    for hop, leg in enumerate(snapshot.prev_legs[:max_hops]):
        if root is not CauseLabel.LATE_AIRCRAFT:
            break
        if leg.arr_delay_min is not None and leg.arr_delay_min < DELAY_THRESHOLD_MIN:
            chain.append(
                f"{leg.flight_no} arrived on time; the late-aircraft link is not supported"
            )
            break
        result = await classify_cause(sub_snapshot(snapshot, hop), llm, model)
        extra_ms += result.latency_ms
        root = result.value.primary_cause
        chain.append(_describe(leg, root))
    return root, chain, extra_ms


async def trace_propagation(
    state: DiagnosisState, llm: Llm, model: str, max_hops: int
) -> dict[str, Any]:
    snapshot = EvidenceSnapshot.model_validate(state["snapshot"])
    found = state["classification"]
    primary = CauseLabel(found["primary_cause"])
    root, chain, extra_ms = await trace(snapshot, primary, llm, model, max_hops)
    diagnosis = Diagnosis(
        diagnosis_id=UUID(state["diagnosis_id"]),
        snapshot_id=snapshot.snapshot_id,
        snapshot_hash=snapshot.snapshot_hash,
        primary_cause=primary,
        confidence=found["confidence"],
        root_cause=root,
        propagation_chain=chain,
        reasoning=found["reasoning"],
        evidence_citations=found["evidence_citations"],
        model_id=state["model_id"],
        latency_ms=state["latency_ms"] + extra_ms,
    )
    return {"diagnosis": diagnosis.model_dump(mode="json")}
