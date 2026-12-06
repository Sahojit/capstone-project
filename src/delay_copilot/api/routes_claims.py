from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from delay_copilot.graph.nodes.draft_claim import draft
from delay_copilot.graph.state import DiagnosisState
from delay_copilot.schemas.entitlement import Entitlement

router = APIRouter(prefix="/v1/claims", tags=["claims"])


class DraftRequest(BaseModel):
    diagnosis_id: str
    passenger_name: str | None = None


class DraftResponse(BaseModel):
    subject: str
    body_markdown: str
    disclaimer: str


@router.post("/draft", response_model=DraftResponse)
async def draft_claim(body: DraftRequest, request: Request) -> DraftResponse:
    state = request.app.state
    record = await state.repo.get(body.diagnosis_id)
    if record is None:
        raise HTTPException(404, "unknown diagnosis_id")
    if record.status != "done" or not record.entitlement:
        raise HTTPException(409, "the diagnosis has not finished")
    if not Entitlement.model_validate(record.entitlement).eligible:
        raise HTTPException(409, "nothing is owed for this flight, so there is nothing to claim")
    if not state.settings.litellm_draft_model:
        raise HTTPException(503, "no draft model configured (LITELLM_DRAFT_MODEL)")
    graph_state = DiagnosisState(
        subject=(record.snapshot or {})["subject"],
        date=record.flight_date,
        diagnosis=record.result or {},
        entitlement=record.entitlement,
    )
    claim = await draft(
        graph_state, state.llm, state.settings.litellm_draft_model, body.passenger_name
    )
    await state.repo.update(body.diagnosis_id, claim=claim)
    return DraftResponse(**{k: claim[k] for k in ("subject", "body_markdown", "disclaimer")})
