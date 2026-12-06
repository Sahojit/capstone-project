from typing import Any, TypedDict


class DiagnosisState(TypedDict, total=False):
    """Everything is JSON-compatible so the Postgres checkpointer can persist it."""

    diagnosis_id: str
    flight_no: str
    date: str
    passenger: dict[str, Any]
    subject: dict[str, Any]
    prev_legs: list[dict[str, Any]]
    dep_wx: list[dict[str, Any]]
    arr_wx: list[dict[str, Any]]
    dep_taf_raw: str | None
    sources: list[dict[str, Any]]
    snapshot: dict[str, Any]
    classification: dict[str, Any]
    model_id: str
    latency_ms: int
    diagnosis: dict[str, Any]
    facts: dict[str, Any]
    jurisdiction: dict[str, Any]
    retrieval: dict[str, Any]
    entitlement: dict[str, Any]
    claim: dict[str, Any] | None
