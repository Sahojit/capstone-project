"""Deterministic jurisdiction resolver. Priority when several apply: EU261 > DGCA > US_DOT."""

from delay_copilot.rights.facts import EU_COUNTRIES, Facts, JurisdictionResult
from delay_copilot.schemas.entitlement import Jurisdiction


def resolve(facts: Facts) -> JurisdictionResult:
    applicable: list[Jurisdiction] = []
    notes: list[str] = []
    if facts.dep_country in EU_COUNTRIES:
        applicable.append("EU261")
        notes.append("departs from an EU Member State (Article 3(1)(a))")
    elif facts.arr_country in EU_COUNTRIES:
        if facts.carrier_is_eu:
            applicable.append("EU261")
            notes.append("arrives in an EU Member State on a Community carrier (Article 3(1)(b))")
        elif facts.carrier_is_eu is None:
            notes.append(
                "EU261 covers this inbound flight only on a Community carrier; not provided"
            )
        else:
            notes.append("inbound to the EU on a non-Community carrier: outside Article 3(1)(b)")
    if "IN" in (facts.dep_country, facts.arr_country):
        applicable.append("DGCA")
        notes.append("to, from or within India (CAR 1.2, 1.7)")
    if "US" in (facts.dep_country, facts.arr_country):
        applicable.append("US_DOT")
        notes.append("to, from or within the United States (14 CFR 260.6(a)(1))")
    if not applicable:
        return JurisdictionResult(
            jurisdiction="NONE", reason="; ".join(notes) or "no covered airport"
        )
    return JurisdictionResult(
        jurisdiction=applicable[0], also_applicable=applicable[1:], reason="; ".join(notes)
    )
