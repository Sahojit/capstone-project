from decimal import Decimal

from delay_copilot.rights.chunker import lookup
from delay_copilot.schemas.entitlement import ClauseRef, Entitlement, Jurisdiction

REFUND_ONLY = {"reimbursement_or_rerouting", "refund_or_alternate_flight", "full_refund"}


def clause_ref(doc_id: str, clause: str) -> ClauseRef:
    chunk = lookup(doc_id, clause)
    return ClauseRef(
        jurisdiction=chunk.jurisdiction,
        document=chunk.document,
        clause=chunk.clause,
        revision=chunk.revision,
        text=chunk.text,
    )


def build(
    jurisdiction: Jurisdiction,
    rule_version: str,
    clauses: list[tuple[str, str]],
    *,
    cash: Decimal | None = None,
    cash_owed: bool = False,
    currency: str | None = None,
    facilities: list[str] | None = None,
    blocking_reason: str | None = None,
) -> Entitlement:
    facilities = list(dict.fromkeys(facilities or []))
    owed_cash = cash is not None or cash_owed
    if owed_cash:
        kind = "cash"
    elif any(f not in REFUND_ONLY for f in facilities):
        kind = "facility"
    elif facilities:
        kind = "refund_right"
    else:
        kind = "none"
    return Entitlement(
        jurisdiction=jurisdiction,
        kind=kind,  # type: ignore[arg-type]
        eligible=kind != "none",
        cash_amount=cash,
        currency=currency if owed_cash else None,
        facilities=facilities,
        blocking_reason=blocking_reason,
        cited_clauses=[clause_ref(*c) for c in dict.fromkeys(clauses)],
        rule_version=rule_version,
    )
