from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from delay_copilot.graph.state import DiagnosisState
from delay_copilot.schemas.evidence import EvidenceSnapshot, compute_hash


def freeze(**evidence: Any) -> EvidenceSnapshot:
    """Identical evidence gives an identical id and hash, so runs are replayable."""
    created = max(
        s.fetched_utc if hasattr(s, "fetched_utc") else s["fetched_utc"]
        for s in evidence["sources"]
    )
    draft = EvidenceSnapshot(
        snapshot_id=UUID(int=0), snapshot_hash="", created_utc=created, **evidence
    )
    draft = draft.model_copy(update={"snapshot_id": uuid5(NAMESPACE_URL, compute_hash(draft))})
    return draft.model_copy(update={"snapshot_hash": compute_hash(draft)})


async def freeze_snapshot(state: DiagnosisState) -> dict[str, Any]:
    snapshot = freeze(
        subject=state["subject"],
        prev_legs=state["prev_legs"],
        dep_wx=state["dep_wx"],
        arr_wx=state["arr_wx"],
        dep_taf_raw=state["dep_taf_raw"],
        sources=state["sources"],
    )
    return {"snapshot": snapshot.model_dump(mode="json")}
