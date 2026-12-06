"""One entry point: facts in, jurisdiction and entitlement out. No model is involved."""

from delay_copilot.rights import jurisdiction
from delay_copilot.rights.facts import Facts, JurisdictionResult
from delay_copilot.rights.rules import dgca, eu261, us_dot
from delay_copilot.schemas.entitlement import Entitlement

ENGINES = {"EU261": eu261.evaluate, "DGCA": dgca.evaluate, "US_DOT": us_dot.evaluate}


def decide(facts: Facts) -> tuple[JurisdictionResult, Entitlement]:
    where = jurisdiction.resolve(facts)
    if where.jurisdiction == "NONE":
        return where, Entitlement(
            jurisdiction="NONE", kind="none", eligible=False, cash_amount=None, currency=None,
            facilities=[], blocking_reason=where.reason, cited_clauses=[], rule_version="none/v1",
        )  # fmt: skip
    return where, ENGINES[where.jurisdiction](facts)
