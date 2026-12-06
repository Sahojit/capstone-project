"""Regulation (EC) 261/2004, with delay compensation per CJEU Sturgeon (C-402/07).

Every amount comes from a lookup table below; the clause text is fetched, never generated.
"""

from datetime import date
from decimal import Decimal

from delay_copilot.rights.facts import Facts
from delay_copilot.rights.rules.common import build
from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.entitlement import Entitlement

VERSION = "eu261/v1"
REG, CASE = "eu261", "sturgeon"
# Regulation (EU) 2026/2202 amends 261/2004 from this date; this engine encodes the original.
AMENDMENT_APPLIES_FROM = date(2027, 10, 23)
DELAY_THRESHOLD_MIN = 180  # Sturgeon para 61: three hours or more at final destination
FIVE_HOURS_MIN = 300  # Article 6(1)(iii)


def distance_tier(f: Facts) -> tuple[int, int]:
    """(compensation in EUR, care/reduction threshold in minutes) per Articles 6 and 7(1)."""
    if f.distance_km <= 1500:
        return 250, 120
    if f.eu_intra or f.distance_km <= 3500:
        return 400, 180
    return 600, 240


def _extraordinary_clauses(f: Facts) -> list[tuple[str, str]]:
    recital = "Recital 15" if f.cause is CauseLabel.NAS else "Recital 14"
    clauses = [(REG, "Article 5(3)"), (CASE, "para 67")]
    if f.extraordinary is None:
        clauses.append((REG, recital))
    return clauses


def _delay_care(f: Facts, threshold: int) -> tuple[list[str], list[tuple[str, str]]]:
    if f.dep_delay_min is None or f.dep_delay_min < threshold:
        return [], []
    facilities = ["meals_and_refreshments", "communications"]
    clauses = [(REG, "Article 6(1)"), (REG, "Article 9(1)"), (REG, "Article 9(2)")]
    local = f.sched_dep_local_minute
    next_day = f.dep_delay_min >= 1440 or (local is not None and local + f.dep_delay_min >= 1440)
    if next_day:
        facilities.append("hotel_and_transfers")
    if f.dep_delay_min >= FIVE_HOURS_MIN:
        facilities.append("reimbursement_or_rerouting")
        clauses.append((REG, "Article 8(1)"))
    return facilities, clauses


def _reduced(f: Facts, amount: int, threshold: int) -> bool:
    """Article 7(2): re-routing arriving within the tier's limit allows a 50% reduction."""
    return f.reroute_arr_delay_min is not None and f.reroute_arr_delay_min <= threshold


def evaluate(f: Facts) -> Entitlement:
    if f.flight_date >= AMENDMENT_APPLIES_FROM:
        return build(
            "EU261", VERSION, [],
            blocking_reason="Regulation (EU) 2026/2202 amends 261/2004 from 23 October 2027; "
            "this rule engine encodes the original text only",
        )  # fmt: skip
    if f.event != "cancellation" and not f.checked_in_on_time:
        return build(
            "EU261", VERSION, [(REG, "Article 3(2)")],
            blocking_reason="passenger did not check in on time (Article 3(2)(a))",
        )  # fmt: skip
    if f.event == "delay":
        return _delay(f)
    if f.event == "cancellation":
        return _cancellation(f)
    return _denied_boarding(f)


def _delay(f: Facts) -> Entitlement:
    amount, threshold = distance_tier(f)
    facilities, clauses = _delay_care(f, threshold)
    if f.arr_delay_min is None:
        return build(
            "EU261", VERSION, clauses, facilities=facilities,
            blocking_reason="arrival delay unknown: cash compensation cannot be assessed",
        )  # fmt: skip
    if f.arr_delay_min < DELAY_THRESHOLD_MIN:
        return build(
            "EU261", VERSION, [(CASE, "para 61"), *clauses], facilities=facilities,
            blocking_reason="arrival delay under three hours: no compensation (Sturgeon para 61)",
        )  # fmt: skip
    if f.is_extraordinary:
        return build(
            "EU261", VERSION, [*_extraordinary_clauses(f), *clauses], facilities=facilities,
            blocking_reason="no cash compensation: extraordinary circumstances (Article 5(3))",
        )  # fmt: skip
    cited = [(CASE, "para 61"), (REG, "Article 7(1)")]
    if f.cause is CauseLabel.CARRIER:
        cited.append((CASE, "para 72"))
    if amount == 600 and f.arr_delay_min < 240:
        amount = 300
        cited += [(CASE, "para 63"), (REG, "Article 7(2)")]
    return build(
        "EU261", VERSION, [*cited, *clauses],
        cash=Decimal(amount), currency="EUR", facilities=facilities,
    )  # fmt: skip


def _cancellation(f: Facts) -> Entitlement:
    amount, threshold = distance_tier(f)
    facilities = ["reimbursement_or_rerouting", "meals_and_refreshments", "communications"]
    clauses = [(REG, "Article 5(1)"), (REG, "Article 8(1)"), (REG, "Article 9(1)")]
    local = f.sched_dep_local_minute
    if (
        f.reroute_dep_offset_min is not None
        and local is not None
        and local + f.reroute_dep_offset_min >= 1440
    ):
        facilities.append("hotel_and_transfers")
    if f.is_extraordinary:
        return build(
            "EU261", VERSION, [*_extraordinary_clauses(f), *clauses], facilities=facilities,
            blocking_reason="no cash compensation: extraordinary circumstances (Article 5(3))",
        )  # fmt: skip
    notice, off, arr = f.notice_hours, f.reroute_dep_offset_min, f.reroute_arr_delay_min
    exempt = False
    if notice is not None:
        if notice >= 14 * 24:
            exempt = True
        elif notice >= 7 * 24:
            exempt = off is not None and arr is not None and off >= -120 and arr < 240
        else:
            exempt = off is not None and arr is not None and off >= -60 and arr < 120
    if exempt:
        return build(
            "EU261", VERSION, clauses, facilities=facilities,
            blocking_reason="no cash compensation: informed in time (Article 5(1)(c))",
        )  # fmt: skip
    if _reduced(f, amount, threshold):
        return build(
            "EU261", VERSION, [(REG, "Article 5(1)"), (REG, "Article 7(1)"), (REG, "Article 7(2)")],
            cash=Decimal(amount) / 2, currency="EUR", facilities=facilities,
        )  # fmt: skip
    return build(
        "EU261", VERSION, [(REG, "Article 5(1)"), (REG, "Article 7(1)")],
        cash=Decimal(amount), currency="EUR", facilities=facilities,
    )  # fmt: skip


def _denied_boarding(f: Facts) -> Entitlement:
    if f.voluntary:
        return build(
            "EU261", VERSION, [(REG, "Article 4(1)")],
            blocking_reason="volunteer: benefits are agreed with the carrier (Article 4(1))",
        )  # fmt: skip
    amount, threshold = distance_tier(f)
    facilities = ["reimbursement_or_rerouting", "meals_and_refreshments", "communications"]
    cited = [(REG, "Article 4(3)"), (REG, "Article 7(1)")]
    if _reduced(f, amount, threshold):
        cited.append((REG, "Article 7(2)"))
        amount_final = Decimal(amount) / 2
    else:
        amount_final = Decimal(amount)
    return build(
        "EU261", VERSION, [*cited, (REG, "Article 8(1)"), (REG, "Article 9(1)")],
        cash=amount_final, currency="EUR", facilities=facilities,
    )  # fmt: skip
