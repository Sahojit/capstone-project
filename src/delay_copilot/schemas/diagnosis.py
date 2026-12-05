from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class CauseLabel(str, Enum):  # noqa: UP042 - contract fixed by spec
    CARRIER = "CARRIER"
    WEATHER = "WEATHER"
    NAS = "NAS"  # ATC, volume, airport closure
    LATE_AIRCRAFT = "LATE_AIRCRAFT"
    SECURITY = "SECURITY"
    MIXED = "MIXED"  # no bucket > 50%
    UNKNOWN = "UNKNOWN"


class Diagnosis(BaseModel):
    diagnosis_id: UUID
    snapshot_id: UUID
    snapshot_hash: str
    primary_cause: CauseLabel
    confidence: float = Field(ge=0, le=1)
    root_cause: CauseLabel  # after propagation trace
    propagation_chain: list[str]  # human-readable hops
    reasoning: str
    evidence_citations: list[str]  # JSONPath into the snapshot
    model_id: str  # resolved LiteLLM id actually used
    latency_ms: int
