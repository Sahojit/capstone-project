"""Draft the claim email. The model writes prose only: the amount and clauses are given."""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

import structlog
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from delay_copilot.graph.state import DiagnosisState
from delay_copilot.llm.client import Llm
from delay_copilot.schemas.entitlement import Entitlement

log = structlog.get_logger()
DISCLAIMER = "This is not legal advice."
SYSTEM_PROMPT = """You write a short, polite claim email from an air passenger to an airline.
Use ONLY the facts in the JSON the user sends. Rules:
- If cash_amount is given, ask for exactly that amount and currency. Never write any other \
money amount.
- If there is no cash amount, ask only for the listed facilities or refund.
- Cite the clauses in cited_clauses by document name and clause number, starting with the
  first one. Never cite a clause that is not in cited_clauses.
- Do not invent flight details, dates, names or reference numbers. Use [brackets] for unknown \
personal details.
- Do not give legal advice and do not threaten legal action.
Reply with subject (one line) and body_markdown (the email body, without a subject line)."""

_MONEY = re.compile(
    r"(?:€|EUR|INR|Rs\.?|₹|\$|USD|£|GBP)\s?(\d[\d,]*(?:\.\d+)?)"
    r"|(\d[\d,]*(?:\.\d+)?)\s?(?:€|EUR|INR|euros?|rupees|USD|dollars?|GBP)",
    re.IGNORECASE,
)


def clause_core(clause: str) -> str:
    return re.sub(r"^(Article|para|Recital|§)\s*", "", clause).split(" ")[0]


_CITED = re.compile(
    r"(?:Article|Art\.|para(?:graph)?|Recital|§)\s*(\d+(?:\.\d+)*(?:\([a-z0-9]+\))*)", re.IGNORECASE
)


def cited_numbers(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(1) for m in _CITED.finditer(text)))


def money_amounts(text: str) -> set[Decimal]:
    found: set[Decimal] = set()
    for match in _MONEY.finditer(text):
        raw = (match.group(1) or match.group(2)).replace(",", "").rstrip(".")
        try:
            found.add(Decimal(raw))
        except InvalidOperation:
            continue
    return found


class ClaimDraft(BaseModel):
    subject: str = Field(min_length=3)
    body_markdown: str = Field(min_length=40)

    @field_validator("body_markdown")
    @classmethod
    def only_given_facts(cls, value: str, info: ValidationInfo) -> str:
        ctx = info.context or {}
        expected = ctx.get("cash_amount")
        amounts = money_amounts(value)
        if expected is None:
            if amounts:
                raise ValueError(f"no cash amount is owed but the email mentions {sorted(amounts)}")
        else:
            wanted = Decimal(str(expected))
            if wanted not in amounts:
                raise ValueError(f"the email must state the amount {wanted} exactly")
            extra = amounts - {wanted}
            if extra:
                raise ValueError(f"the email states amounts that were not given: {sorted(extra)}")
        cores: list[str] = ctx.get("clause_cores", [])
        if cores and cores[0] not in value:
            raise ValueError(f"the email must cite the decisive clause {cores[0]}")
        invented = [
            c for c in cited_numbers(value) if not any(core.startswith(c) for core in cores)
        ]
        if cores and invented:
            raise ValueError(f"the email cites clauses that were not provided: {invented}")
        return value


def build_messages(
    state: DiagnosisState, ent: Entitlement, passenger_name: str | None
) -> list[dict[str, str]]:
    import json

    subject, diagnosis = state["subject"], state["diagnosis"]
    payload = {
        "passenger_name": passenger_name or "[Passenger name]",
        "flight": subject["flight_no"],
        "date": state["date"],
        "route": f"{subject['dep_icao']} to {subject['arr_icao']}",
        "arrival_delay_minutes": subject.get("arr_delay_min"),
        "diagnosed_root_cause": diagnosis["root_cause"],
        "propagation_chain": diagnosis["propagation_chain"],
        "jurisdiction": ent.jurisdiction,
        "cash_amount": None if ent.cash_amount is None else str(ent.cash_amount),
        "currency": ent.currency,
        "facilities": ent.facilities,
        "cited_clauses": [
            {"document": c.document, "clause": c.clause, "text": c.text[:500]}
            for c in ent.cited_clauses
        ],
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


async def draft(
    state: DiagnosisState, llm: Llm, model: str, passenger_name: str | None = None
) -> dict[str, Any]:
    ent = Entitlement.model_validate(state["entitlement"])
    if not ent.eligible:
        raise ValueError("nothing is owed, so there is nothing to claim")
    result = await llm.structured(
        model,
        build_messages(state, ent, passenger_name),
        ClaimDraft,
        context={
            "cash_amount": ent.cash_amount,
            "clause_cores": [clause_core(c.clause) for c in ent.cited_clauses],
        },
    )
    return {
        "subject": result.value.subject,
        "body_markdown": result.value.body_markdown,
        "disclaimer": DISCLAIMER,
        "model_id": result.model_id,
        "latency_ms": result.latency_ms,
    }


async def draft_claim(state: DiagnosisState, llm: Llm, model: str) -> dict[str, Any]:
    ent = Entitlement.model_validate(state["entitlement"])
    if not model or not ent.eligible:
        return {"claim": None}
    name = (state.get("passenger") or {}).get("passenger_name")
    try:
        return {"claim": await draft(state, llm, model, name)}
    except Exception as exc:  # a failed draft must not discard a finished diagnosis
        log.exception("claim_draft_failed")
        return {"claim": {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}}
