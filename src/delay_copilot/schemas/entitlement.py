from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

Jurisdiction = Literal["EU261", "DGCA", "US_DOT", "NONE"]


class ClauseRef(BaseModel):
    jurisdiction: str
    document: str
    clause: str
    revision: str
    text: str


class Entitlement(BaseModel):
    jurisdiction: Jurisdiction
    kind: Literal["cash", "facility", "refund_right", "none"]
    eligible: bool
    cash_amount: Decimal | None
    currency: str | None
    facilities: list[str]
    blocking_reason: str | None
    cited_clauses: list[ClauseRef]
    rule_version: str
