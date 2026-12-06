import asyncio
import json
from collections.abc import AsyncIterator
from datetime import date
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from delay_copilot.db.models import DiagnosisRecord
from delay_copilot.graph.runner import run_diagnosis
from delay_copilot.rights.facts import PassengerInput
from delay_copilot.schemas.diagnosis import Diagnosis
from delay_copilot.schemas.entitlement import Entitlement

router = APIRouter(prefix="/v1/diagnose", tags=["diagnose"])
POLL_SECONDS = 0.5


class DiagnoseRequest(BaseModel):
    flight_no: str = Field(pattern=r"^\s*[A-Za-z0-9]{2}\s?\d{1,4}[A-Za-z]?\s*$", examples=["AA295"])
    date: date
    facts: PassengerInput | None = Field(
        None, description="what only the passenger knows (fare, notice period, ...)"
    )


class Accepted(BaseModel):
    diagnosis_id: str
    status_url: str


class StatusResponse(BaseModel):
    status: Literal["pending", "running", "done", "failed"]
    result: Diagnosis | None = None
    entitlement: Entitlement | None = None
    claim: dict[str, Any] | None = None
    events: list[dict[str, Any]] = []
    error: str | None = None


@router.post("", status_code=202, response_model=Accepted)
async def create(body: DiagnoseRequest, request: Request, tasks: BackgroundTasks) -> Accepted:
    diagnosis_id = str(uuid4())
    state = request.app.state
    await state.repo.create(
        DiagnosisRecord(
            id=diagnosis_id,
            status="pending",
            flight_no=body.flight_no.replace(" ", "").upper(),
            flight_date=body.date.isoformat(),
            passenger=(body.facts.model_dump(mode="json", exclude_none=True) if body.facts else {}),
            events=[],
        )
    )
    tasks.add_task(run_diagnosis, state.graph, state.repo, diagnosis_id, state.callbacks)
    return Accepted(diagnosis_id=diagnosis_id, status_url=f"/v1/diagnose/{diagnosis_id}")


async def _record(request: Request, diagnosis_id: str) -> DiagnosisRecord:
    record: DiagnosisRecord | None = await request.app.state.repo.get(diagnosis_id)
    if record is None:
        raise HTTPException(404, "unknown diagnosis_id")
    return record


@router.get("/{diagnosis_id}", response_model=StatusResponse)
async def status(diagnosis_id: str, request: Request) -> StatusResponse:
    record = await _record(request, diagnosis_id)
    return StatusResponse.model_validate(
        {
            "status": record.status,
            "result": record.result,
            "entitlement": record.entitlement,
            "claim": record.claim,
            "events": record.events or [],
            "error": record.error,
        }
    )


@router.get("/{diagnosis_id}/stream")
async def stream(diagnosis_id: str, request: Request) -> StreamingResponse:
    await _record(request, diagnosis_id)

    async def events() -> AsyncIterator[str]:
        sent = 0
        while True:
            record = await _record(request, diagnosis_id)
            for event in (record.events or [])[sent:]:
                yield f"event: node\ndata: {json.dumps(event)}\n\n"
                sent += 1
            if record.status in ("done", "failed"):
                payload = {"status": record.status, "error": record.error}
                yield f"event: end\ndata: {json.dumps(payload)}\n\n"
                return
            if await request.is_disconnected():
                return
            await asyncio.sleep(POLL_SECONDS)

    return StreamingResponse(events(), media_type="text/event-stream")
