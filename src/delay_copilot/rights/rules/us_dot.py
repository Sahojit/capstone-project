"""14 CFR Part 260: refund rights. The US imposes no general delay-compensation mandate here."""

from delay_copilot.rights.facts import Facts
from delay_copilot.rights.rules.common import build
from delay_copilot.schemas.entitlement import Entitlement

VERSION = "us_dot/v1"
DOC = "us260"
SIGNIFICANT_DOMESTIC_MIN = 3 * 60
SIGNIFICANT_INTERNATIONAL_MIN = 6 * 60


def evaluate(f: Facts) -> Entitlement:
    if f.event == "denied_boarding":
        return build(
            "US_DOT", VERSION, [],
            blocking_reason="oversale compensation under 14 CFR Part 250 is not implemented "
            "in this rule engine",
        )  # fmt: skip
    if f.event == "cancellation":
        if f.accepted_alternative:
            return build(
                "US_DOT", VERSION, [(DOC, "§ 260.6(a)")],
                blocking_reason="passenger accepted rebooking or a voucher (§ 260.6(a)(1))",
            )  # fmt: skip
        refund = [(DOC, "§ 260.6(a)"), (DOC, "§ 260.1(c)")]
        return build("US_DOT", VERSION, refund, facilities=["full_refund"])
    domestic = f.dep_country == "US" and f.arr_country == "US"
    limit = SIGNIFICANT_DOMESTIC_MIN if domestic else SIGNIFICANT_INTERNATIONAL_MIN
    definition = (DOC, "§ 260.2 Significantly delayed or changed flight")
    if f.arr_delay_min is None or f.arr_delay_min < limit:
        return build(
            "US_DOT", VERSION, [definition],
            blocking_reason=f"arrival delay under the {limit // 60}-hour significant-delay "
            "threshold; no federal delay compensation applies",
        )  # fmt: skip
    if f.accepted_alternative:
        return build(
            "US_DOT", VERSION, [definition, (DOC, "§ 260.6(a)")],
            blocking_reason="passenger accepted the delayed flight, rebooking or a voucher",
        )  # fmt: skip
    return build(
        "US_DOT", VERSION, [(DOC, "§ 260.6(a)"), definition], facilities=["full_refund"]
    )  # fmt: skip
