"""DGCA CAR Section 3, Series M, Part IV (Rev. 4, effective 15 Feb 2023).

Asymmetry to keep in mind: a delay alone never earns cash here. Cash applies to
cancellation and denied boarding only.

Assumptions where the text leaves a boundary open (also stated in the README):
  * "between 2000 and 0300 hrs" (3.4.3) is read as inclusive at both ends.
  * Compensation under 3.3.2 is owed when the passenger was informed less than 24 hours
    before departure or not at all; 3.3.1 only promises an alternate flight or refund to
    those informed earlier.
  * "Extraordinary circumstances" (1.4, 1.5) is inferred from the diagnosed cause.
"""

from decimal import Decimal

from delay_copilot.rights.facts import Facts
from delay_copilot.rights.rules.common import build
from delay_copilot.schemas.entitlement import Entitlement

VERSION = "dgca/v1"
DOC = "dgca"
CASH_BLOCK_TIERS = ((60, Decimal(5000)), (120, Decimal(7500)))  # (block time <= minutes, INR)
CASH_BLOCK_OVER = Decimal(10000)


def _extraordinary() -> list[tuple[str, str]]:
    return [(DOC, "1.4"), (DOC, "1.5")]


def _delay_meal_threshold(block_min: int) -> int:
    if block_min <= 150:
        return 120
    return 180 if block_min <= 300 else 240


def _in_night_window(minute: int | None) -> bool:
    """Scheduled between 2000 and 0300 hrs, inclusive."""
    return minute is not None and (minute >= 20 * 60 or minute <= 3 * 60)


def evaluate(f: Facts) -> Entitlement:
    if f.event == "delay":
        return _delay(f)
    if f.event == "cancellation":
        return _cancellation(f)
    return _denied_boarding(f)


def _delay(f: Facts) -> Entitlement:
    if f.dep_delay_min is None or f.block_time_min is None:
        return build(
            "DGCA", VERSION, [(DOC, "3.4.1")],
            blocking_reason="departure delay or block time unknown",
        )  # fmt: skip
    domestic = f.dep_country == "IN" and f.arr_country == "IN"
    facilities: list[str] = []
    cited: list[tuple[str, str]] = []
    if f.checked_in_on_time and f.dep_delay_min >= _delay_meal_threshold(f.block_time_min):
        facilities.append("meals_and_refreshments")
        cited.append((DOC, "3.4.1"))
    night = _in_night_window(f.sched_dep_local_minute)
    if f.dep_delay_min > 24 * 60 or (night and f.dep_delay_min > 6 * 60):
        facilities.append("hotel_and_transfers")
        cited.append((DOC, "3.4.3"))
    blocked = None
    if f.is_extraordinary and facilities:
        facilities, cited = [], []
        blocked = "facilities not owed: extraordinary circumstances (3.4.4)"
        cited = [(DOC, "3.4.4"), *_extraordinary()]
    if domestic and f.dep_delay_min > 6 * 60:
        facilities.append("refund_or_alternate_flight")
        cited.append((DOC, "3.4.2"))
    if not facilities and blocked is None:
        blocked = "delay below the 3.4.1 thresholds; DGCA gives no cash for delay"
        cited = [(DOC, "3.4.1")]
    return build("DGCA", VERSION, cited, facilities=facilities, blocking_reason=blocked)


def _cancellation(f: Facts) -> Entitlement:
    refund = ["refund_or_alternate_flight"]
    if f.notice_hours is not None and f.notice_hours >= 14 * 24:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.1")], facilities=refund,
            blocking_reason="no compensation: informed at least two weeks ahead (3.3.1)",
        )  # fmt: skip
    if f.notice_hours is not None and f.notice_hours >= 24:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.1")], facilities=refund,
            blocking_reason="no compensation: informed at least 24 hours ahead (3.3.1)",
        )  # fmt: skip
    if f.is_extraordinary:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.4"), *_extraordinary(), (DOC, "3.3.1")],
            facilities=refund,
            blocking_reason="no compensation: extraordinary circumstances (3.3.4)",
        )  # fmt: skip
    if not f.contact_info_provided:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.3")], facilities=refund,
            blocking_reason="no financial compensation without contact information (3.3.3)",
        )  # fmt: skip
    if f.accepted_alternative:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.2")],
            blocking_reason="passenger accepted an alternate flight (3.3.2)",
        )  # fmt: skip
    if f.block_time_min is None:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.2")], cash_owed=True, currency="INR", facilities=refund,
            blocking_reason="block time unknown: the INR cap cannot be chosen",
        )  # fmt: skip
    cap = next((c for limit, c in CASH_BLOCK_TIERS if f.block_time_min <= limit), CASH_BLOCK_OVER)
    facilities = [*refund, *(["meals_and_refreshments"] if f.checked_in_on_time else [])]
    if f.basic_fare_inr is None:
        return build(
            "DGCA", VERSION, [(DOC, "3.3.2")], cash_owed=True, currency="INR",
            facilities=facilities,
            blocking_reason=f"amount is the lesser of INR {cap:,} and the booked one-way basic "
            "fare plus fuel charge; the fare was not provided",
        )  # fmt: skip
    return build(
        "DGCA", VERSION, [(DOC, "3.3.2")], cash=min(cap, f.basic_fare_inr), currency="INR",
        facilities=facilities,
    )  # fmt: skip


def _denied_boarding(f: Facts) -> Entitlement:
    if f.voluntary:
        return build(
            "DGCA", VERSION, [(DOC, "3.2.1")],
            blocking_reason="volunteer: benefits are at the airline's discretion (3.2.1)",
        )  # fmt: skip
    opted_out = f.accepted_alternative is False
    if f.alt_dep_after_min is not None and not opted_out and f.alt_dep_after_min <= 60:
        return build(
            "DGCA", VERSION, [(DOC, "3.2.2")],
            blocking_reason="alternate flight departs within one hour of the original (3.2.2)",
        )  # fmt: skip
    if opted_out or f.alt_dep_after_min is None:
        multiple, cap, facilities = 4, Decimal(20000), ["full_refund"]
    elif f.alt_dep_after_min <= 24 * 60:
        multiple, cap, facilities = 2, Decimal(10000), []
    else:
        multiple, cap, facilities = 4, Decimal(20000), []
    if f.basic_fare_inr is None:
        return build(
            "DGCA", VERSION, [(DOC, "3.2.2")], cash_owed=True, currency="INR",
            facilities=facilities,
            blocking_reason=f"amount is {multiple * 100}% of the booked one-way basic fare "
            f"plus fuel charge, up to INR {cap:,}; the fare was not provided",
        )  # fmt: skip
    amount = min(cap, f.basic_fare_inr * multiple)
    return build(
        "DGCA", VERSION, [(DOC, "3.2.2")], cash=amount, currency="INR", facilities=facilities,
    )  # fmt: skip
