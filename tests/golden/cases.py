"""Hand-built golden cases for the rights layer.

Each expected value was worked out by hand from the clause text in rights/corpus, not by
running the engine. Caveat to state in any write-up: the same people wrote the rule engines
and these cases, so a shared misreading of a clause would pass. Cases marked ASSUMPTION
test a boundary the text leaves open.

expect keys:  jur, eligible, clause (must be among the cited clauses; None = not checked),
              cash + currency (when cash is owed; cash None = owed, amount unknown),
              facilities (exact set, required when no cash amount is expected),
              also_facilities (subset check, used alongside cash).
"""

from typing import Any

EU = dict(
    flight_date="2026-06-15", dep_country="DE", arr_country="ES", distance_km=1200, cause="CARRIER"
)  # noqa: C408, E501
IN = dict(
    flight_date="2026-06-15",
    dep_country="IN",
    arr_country="IN",
    distance_km=1100,
    cause="CARRIER",
    block_time_min=120,
)  # noqa: C408, E501
US = dict(
    flight_date="2026-06-15", dep_country="US", arr_country="US", distance_km=1500, cause="CARRIER"
)  # noqa: C408, E501
NO = {"eligible": False, "facilities": []}
MEALS = ["meals_and_refreshments", "communications"]
CANCEL_CARE = ["reimbursement_or_rerouting", "meals_and_refreshments", "communications"]

CASES: list[dict[str, Any]] = []


def case(cid: str, base: dict[str, Any], event: str, facts: dict[str, Any], **expect: Any) -> None:
    CASES.append({"id": cid, "facts": {**base, "event": event, **facts}, "expect": expect})


# ----------------------------------------------------------------- EU261: delay compensation
D = "delay"
case(
    "eu-delay-250",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=190),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
    also_facilities=MEALS,
)  # noqa: E501
case(
    "eu-delay-179-none",
    EU,
    D,
    dict(arr_delay_min=179, dep_delay_min=100),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="para 61",
)  # noqa: E501
case(
    "eu-delay-180-boundary",
    EU,
    D,
    dict(arr_delay_min=180, dep_delay_min=100),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-1500km-boundary",
    EU,
    D,
    dict(arr_delay_min=240, dep_delay_min=200, distance_km=1500),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-1501km-intra",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=100, distance_km=1501),
    jur="EU261",
    eligible=True,
    cash=400,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-1800km-extra",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=100, distance_km=1800, arr_country="TR"),
    jur="EU261",
    eligible=True,
    cash=400,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-3500km-boundary",
    EU,
    D,
    dict(arr_delay_min=250, dep_delay_min=100, distance_km=3500, arr_country="EG"),
    jur="EU261",
    eligible=True,
    cash=400,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-intra-over-3500",
    EU,
    D,
    dict(arr_delay_min=250, dep_delay_min=100, distance_km=4500, dep_country="FI"),
    jur="EU261",
    eligible=True,
    cash=400,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-600-over-3500",
    EU,
    D,
    dict(arr_delay_min=250, dep_delay_min=100, distance_km=3501, arr_country="US"),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-600-exactly-4h",
    EU,
    D,
    dict(arr_delay_min=240, dep_delay_min=100, distance_km=6000, arr_country="US"),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-300-reduced",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=100, distance_km=6000, arr_country="US"),
    jur="EU261",
    eligible=True,
    cash=300,
    currency="EUR",
    clause="para 63",
)  # noqa: E501
case(
    "eu-delay-weather-blocked",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=280, cause="WEATHER"),
    jur="EU261",
    eligible=True,
    facilities=MEALS,
    clause="Article 5(3)",
)  # noqa: E501
case(
    "eu-delay-nas-blocked",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=100, cause="NAS"),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 5(3)",
)  # noqa: E501
case(
    "eu-delay-security-blocked",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=100, cause="SECURITY"),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 5(3)",
)  # noqa: E501
case(
    "eu-delay-late-aircraft-unresolved",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=100, cause="LATE_AIRCRAFT"),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-technical-not-extraordinary",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=100),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="para 72",
)  # noqa: E501
case(
    "eu-delay-override-extraordinary",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=100, extraordinary=True),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 5(3)",
)  # noqa: E501
case(
    "eu-delay-override-ordinary",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=100, cause="WEATHER", extraordinary=False),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-not-checked-in",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=290, checked_in_on_time=False),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 3(2)",
)  # noqa: E501
case(
    "eu-delay-inbound-community-carrier",
    EU,
    D,
    dict(
        arr_delay_min=250,
        dep_delay_min=100,
        dep_country="US",
        arr_country="DE",
        distance_km=6200,
        carrier_is_eu=True,
    ),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-delay-after-amendment",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=290, flight_date="2027-11-01"),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause=None,
)  # noqa: E501
# ----------------------------------------------------------------- EU261: delay care
case(
    "eu-care-2h-boundary",
    EU,
    D,
    dict(arr_delay_min=120, dep_delay_min=120),
    jur="EU261",
    eligible=True,
    facilities=MEALS,
    clause="Article 6(1)",
)  # noqa: E501
case(
    "eu-care-3h-tier-179-none",
    EU,
    D,
    dict(arr_delay_min=179, dep_delay_min=179, distance_km=2000),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="para 61",
)  # noqa: E501
case(
    "eu-care-3h-tier-180",
    EU,
    D,
    dict(arr_delay_min=180, dep_delay_min=180, distance_km=2000),
    jur="EU261",
    eligible=True,
    cash=400,
    currency="EUR",
    clause="Article 6(1)",
    also_facilities=MEALS,
)  # noqa: E501
case(
    "eu-care-5h-reimbursement",
    EU,
    D,
    dict(arr_delay_min=300, dep_delay_min=300),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 8(1)",
    also_facilities=["reimbursement_or_rerouting", *MEALS],
)  # noqa: E501
case(
    "eu-care-next-day-hotel",
    EU,
    D,
    dict(arr_delay_min=200, dep_delay_min=150, cause="WEATHER", sched_dep_local_minute=1380),
    jur="EU261",
    eligible=True,
    facilities=[*MEALS, "hotel_and_transfers"],
    clause="Article 9(1)",
)  # noqa: E501
# ----------------------------------------------------------------- EU261: cancellation
C = "cancellation"
case(
    "eu-cancel-3days",
    EU,
    C,
    dict(notice_hours=72),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 5(1)",
    also_facilities=CANCEL_CARE,
)  # noqa: E501
case(
    "eu-cancel-15days-exempt",
    EU,
    C,
    dict(notice_hours=360),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(1)",
)  # noqa: E501
case(
    "eu-cancel-14days-boundary-exempt",
    EU,
    C,
    dict(notice_hours=336),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(1)",
)  # noqa: E501
case(
    "eu-cancel-10days-reroute-exempt",
    EU,
    C,
    dict(notice_hours=240, reroute_dep_offset_min=-90, reroute_arr_delay_min=200),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(1)",
)  # noqa: E501
case(
    "eu-cancel-10days-reroute-too-early",
    EU,
    C,
    dict(notice_hours=240, reroute_dep_offset_min=-121, reroute_arr_delay_min=200),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-cancel-10days-arrives-4h",
    EU,
    C,
    dict(notice_hours=240, reroute_dep_offset_min=-60, reroute_arr_delay_min=240),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-cancel-5days-reroute-exempt",
    EU,
    C,
    dict(notice_hours=120, reroute_dep_offset_min=-30, reroute_arr_delay_min=90),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(1)",
)  # noqa: E501
case(
    "eu-cancel-5days-too-early-reduced",
    EU,
    C,
    dict(notice_hours=120, reroute_dep_offset_min=-61, reroute_arr_delay_min=90),
    jur="EU261",
    eligible=True,
    cash=125,
    currency="EUR",
    clause="Article 7(2)",
)  # noqa: E501
case(
    "eu-cancel-5days-arrives-2h-reduced",
    EU,
    C,
    dict(notice_hours=120, reroute_dep_offset_min=-30, reroute_arr_delay_min=120),
    jur="EU261",
    eligible=True,
    cash=125,
    currency="EUR",
    clause="Article 7(2)",
)  # noqa: E501
case(
    "eu-cancel-7days-boundary-exempt",
    EU,
    C,
    dict(notice_hours=168, reroute_dep_offset_min=-100, reroute_arr_delay_min=200),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(1)",
)  # noqa: E501
case(
    "eu-cancel-just-under-7days",
    EU,
    C,
    dict(notice_hours=167, reroute_dep_offset_min=-100, reroute_arr_delay_min=200),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-cancel-never-informed",
    EU,
    C,
    dict(),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-cancel-weather",
    EU,
    C,
    dict(notice_hours=5, cause="WEATHER"),
    jur="EU261",
    eligible=True,
    facilities=CANCEL_CARE,
    clause="Article 5(3)",
)  # noqa: E501
case(
    "eu-cancel-long-reroute-reduced",
    EU,
    C,
    dict(
        notice_hours=24,
        distance_km=4000,
        arr_country="US",
        reroute_dep_offset_min=0,
        reroute_arr_delay_min=200,
    ),
    jur="EU261",
    eligible=True,
    cash=300,
    currency="EUR",
    clause="Article 7(2)",
)  # noqa: E501
case(
    "eu-cancel-long-no-reroute",
    EU,
    C,
    dict(notice_hours=24, distance_km=4000, arr_country="US"),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "eu-cancel-overnight-hotel",
    EU,
    C,
    dict(
        notice_hours=48,
        reroute_dep_offset_min=600,
        reroute_arr_delay_min=900,
        sched_dep_local_minute=1000,
    ),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 5(1)",
    also_facilities=[*CANCEL_CARE, "hotel_and_transfers"],
)  # noqa: E501
# ----------------------------------------------------------------- EU261: denied boarding
B = "denied_boarding"
case(
    "eu-denied-250",
    EU,
    B,
    dict(),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 4(3)",
    also_facilities=CANCEL_CARE,
)  # noqa: E501
case(
    "eu-denied-reroute-reduced",
    EU,
    B,
    dict(reroute_arr_delay_min=100),
    jur="EU261",
    eligible=True,
    cash=125,
    currency="EUR",
    clause="Article 7(2)",
)  # noqa: E501
case(
    "eu-denied-reroute-121",
    EU,
    B,
    dict(reroute_arr_delay_min=121),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 4(3)",
)  # noqa: E501
case(
    "eu-denied-volunteer",
    EU,
    B,
    dict(voluntary=True),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 4(1)",
)  # noqa: E501
case(
    "eu-denied-long-reduced",
    EU,
    B,
    dict(distance_km=4000, arr_country="US", reroute_arr_delay_min=240),
    jur="EU261",
    eligible=True,
    cash=300,
    currency="EUR",
    clause="Article 7(2)",
)  # noqa: E501
case(
    "eu-denied-weather-no-exemption",
    EU,
    B,
    dict(cause="WEATHER"),
    jur="EU261",
    eligible=True,
    cash=250,
    currency="EUR",
    clause="Article 4(3)",
)  # noqa: E501
case(
    "eu-denied-not-checked-in",
    EU,
    B,
    dict(checked_in_on_time=False),
    jur="EU261",
    eligible=False,
    facilities=[],
    clause="Article 3(2)",
)  # noqa: E501
# ----------------------------------------------------------------- DGCA: delay (facilities only)
M = ["meals_and_refreshments"]
case(
    "in-delay-2h-block150",
    IN,
    D,
    dict(block_time_min=150, dep_delay_min=120, arr_delay_min=120),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-119-none",
    IN,
    D,
    dict(block_time_min=150, dep_delay_min=119, arr_delay_min=119),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-block151-179-none",
    IN,
    D,
    dict(block_time_min=151, dep_delay_min=179, arr_delay_min=179),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-block151-180",
    IN,
    D,
    dict(block_time_min=151, dep_delay_min=180, arr_delay_min=180),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-block300-179-none",
    IN,
    D,
    dict(block_time_min=300, dep_delay_min=179, arr_delay_min=179),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-block301-240",
    IN,
    D,
    dict(block_time_min=301, dep_delay_min=240, arr_delay_min=240, arr_country="AE"),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-not-checked-in",
    IN,
    D,
    dict(dep_delay_min=200, arr_delay_min=200, checked_in_on_time=False),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-over-6h-refund",
    IN,
    D,
    dict(dep_delay_min=361, arr_delay_min=361, sched_dep_local_minute=600),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "refund_or_alternate_flight"],
    clause="3.4.2",
)  # noqa: E501
case(
    "in-delay-exactly-6h-no-refund",
    IN,
    D,
    dict(dep_delay_min=360, arr_delay_min=360, sched_dep_local_minute=600),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-international-no-refund-option",
    IN,
    D,
    dict(
        block_time_min=200,
        dep_delay_min=400,
        arr_delay_min=400,
        arr_country="AE",
        sched_dep_local_minute=600,
    ),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "in-delay-night-2000-hotel",
    IN,
    D,
    dict(dep_delay_min=361, arr_delay_min=361, sched_dep_local_minute=1200),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "hotel_and_transfers", "refund_or_alternate_flight"],
    clause="3.4.3",
)  # noqa: E501
case(
    "in-delay-night-0300-hotel-ASSUMPTION",
    IN,
    D,
    dict(dep_delay_min=361, arr_delay_min=361, sched_dep_local_minute=180),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "hotel_and_transfers", "refund_or_alternate_flight"],
    clause="3.4.3",
)  # noqa: E501
case(
    "in-delay-0301-no-hotel",
    IN,
    D,
    dict(dep_delay_min=361, arr_delay_min=361, sched_dep_local_minute=181),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "refund_or_alternate_flight"],
    clause="3.4.2",
)  # noqa: E501
case(
    "in-delay-over-24h-hotel",
    IN,
    D,
    dict(dep_delay_min=1441, arr_delay_min=1441, sched_dep_local_minute=600),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "hotel_and_transfers", "refund_or_alternate_flight"],
    clause="3.4.3",
)  # noqa: E501
case(
    "in-delay-exactly-24h-no-hotel",
    IN,
    D,
    dict(dep_delay_min=1440, arr_delay_min=1440, sched_dep_local_minute=600),
    jur="DGCA",
    eligible=True,
    facilities=[*M, "refund_or_alternate_flight"],
    clause="3.4.2",
)  # noqa: E501
case(
    "in-delay-weather-no-facilities",
    IN,
    D,
    dict(dep_delay_min=300, arr_delay_min=300, cause="WEATHER"),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.4.4",
)  # noqa: E501
case(
    "in-delay-weather-refund-remains",
    IN,
    D,
    dict(dep_delay_min=400, arr_delay_min=400, cause="WEATHER", sched_dep_local_minute=600),
    jur="DGCA",
    eligible=True,
    facilities=["refund_or_alternate_flight"],
    clause="3.4.4",
)  # noqa: E501
# ----------------------------------------------------------------- DGCA: cancellation
INR = "INR"
case(
    "in-cancel-cap-fare-lower",
    IN,
    C,
    dict(notice_hours=12, block_time_min=90, basic_fare_inr=5000),
    jur="DGCA",
    eligible=True,
    cash=5000,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-cap-lower",
    IN,
    C,
    dict(notice_hours=12, block_time_min=90, basic_fare_inr=9000),
    jur="DGCA",
    eligible=True,
    cash=7500,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-block60-cap5000",
    IN,
    C,
    dict(notice_hours=12, block_time_min=60, basic_fare_inr=8000),
    jur="DGCA",
    eligible=True,
    cash=5000,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-block121-cap10000",
    IN,
    C,
    dict(notice_hours=12, block_time_min=121, basic_fare_inr=20000),
    jur="DGCA",
    eligible=True,
    cash=10000,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-never-informed",
    IN,
    C,
    dict(block_time_min=90, basic_fare_inr=9000),
    jur="DGCA",
    eligible=True,
    cash=7500,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-24h-boundary-ASSUMPTION",
    IN,
    C,
    dict(notice_hours=24, basic_fare_inr=9000),
    jur="DGCA",
    eligible=True,
    facilities=["refund_or_alternate_flight"],
    clause="3.3.1",
)  # noqa: E501
case(
    "in-cancel-23h-compensation",
    IN,
    C,
    dict(notice_hours=23.9, block_time_min=90, basic_fare_inr=9000),
    jur="DGCA",
    eligible=True,
    cash=7500,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-two-weeks-no-compensation",
    IN,
    C,
    dict(notice_hours=336, basic_fare_inr=9000),
    jur="DGCA",
    eligible=True,
    facilities=["refund_or_alternate_flight"],
    clause="3.3.1",
)  # noqa: E501
case(
    "in-cancel-no-contact-info",
    IN,
    C,
    dict(notice_hours=5, basic_fare_inr=9000, contact_info_provided=False),
    jur="DGCA",
    eligible=True,
    facilities=["refund_or_alternate_flight"],
    clause="3.3.3",
)  # noqa: E501
case(
    "in-cancel-weather",
    IN,
    C,
    dict(notice_hours=5, basic_fare_inr=9000, cause="WEATHER"),
    jur="DGCA",
    eligible=True,
    facilities=["refund_or_alternate_flight"],
    clause="3.3.4",
)  # noqa: E501
case(
    "in-cancel-accepted-alternate",
    IN,
    C,
    dict(notice_hours=5, basic_fare_inr=9000, accepted_alternative=True),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.3.2",
)  # noqa: E501
case(
    "in-cancel-fare-unknown",
    IN,
    C,
    dict(notice_hours=5),
    jur="DGCA",
    eligible=True,
    cash=None,
    currency=INR,
    clause="3.3.2",
)  # noqa: E501
# ----------------------------------------------------------------- DGCA: denied boarding
case(
    "in-denied-within-1h",
    IN,
    B,
    dict(alt_dep_after_min=60, basic_fare_inr=4000),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-61min-200pct",
    IN,
    B,
    dict(alt_dep_after_min=61, basic_fare_inr=4000),
    jur="DGCA",
    eligible=True,
    cash=8000,
    currency=INR,
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-200pct-capped",
    IN,
    B,
    dict(alt_dep_after_min=61, basic_fare_inr=6000),
    jur="DGCA",
    eligible=True,
    cash=10000,
    currency=INR,
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-24h-boundary",
    IN,
    B,
    dict(alt_dep_after_min=1440, basic_fare_inr=6000),
    jur="DGCA",
    eligible=True,
    cash=10000,
    currency=INR,
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-over-24h-400pct",
    IN,
    B,
    dict(alt_dep_after_min=1441, basic_fare_inr=4000),
    jur="DGCA",
    eligible=True,
    cash=16000,
    currency=INR,
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-400pct-capped",
    IN,
    B,
    dict(alt_dep_after_min=1441, basic_fare_inr=6000),
    jur="DGCA",
    eligible=True,
    cash=20000,
    currency=INR,
    clause="3.2.2",
)  # noqa: E501
case(
    "in-denied-declined-alternate",
    IN,
    B,
    dict(alt_dep_after_min=120, accepted_alternative=False, basic_fare_inr=3000),
    jur="DGCA",
    eligible=True,
    cash=12000,
    currency=INR,
    clause="3.2.2",
    also_facilities=["full_refund"],
)  # noqa: E501
case(
    "in-denied-no-alternate",
    IN,
    B,
    dict(basic_fare_inr=3000),
    jur="DGCA",
    eligible=True,
    cash=12000,
    currency=INR,
    clause="3.2.2",
    also_facilities=["full_refund"],
)  # noqa: E501
case(
    "in-denied-volunteer",
    IN,
    B,
    dict(voluntary=True),
    jur="DGCA",
    eligible=False,
    facilities=[],
    clause="3.2.1",
)  # noqa: E501
# ----------------------------------------------------------------- US DOT
R = ["full_refund"]
case(
    "us-cancel-refund",
    US,
    C,
    dict(),
    jur="US_DOT",
    eligible=True,
    facilities=R,
    clause="§ 260.6(a)",
)  # noqa: E501
case(
    "us-cancel-accepted-rebooking",
    US,
    C,
    dict(accepted_alternative=True),
    jur="US_DOT",
    eligible=False,
    facilities=[],
    clause="§ 260.6(a)",
)  # noqa: E501
case(
    "us-delay-3h-domestic",
    US,
    D,
    dict(arr_delay_min=180),
    jur="US_DOT",
    eligible=True,
    facilities=R,
    clause="§ 260.6(a)",
)  # noqa: E501
case(
    "us-delay-179-domestic",
    US,
    D,
    dict(arr_delay_min=179),
    jur="US_DOT",
    eligible=False,
    facilities=[],
    clause="§ 260.2 Significantly delayed or changed flight",
)  # noqa: E501
case(
    "us-delay-intl-359",
    US,
    D,
    dict(arr_delay_min=359, arr_country="GB"),
    jur="US_DOT",
    eligible=False,
    facilities=[],
    clause="§ 260.2 Significantly delayed or changed flight",
)  # noqa: E501
case(
    "us-delay-intl-360",
    US,
    D,
    dict(arr_delay_min=360, arr_country="GB"),
    jur="US_DOT",
    eligible=True,
    facilities=R,
    clause="§ 260.6(a)",
)  # noqa: E501
case(
    "us-denied-not-implemented",
    US,
    B,
    dict(),
    jur="US_DOT",
    eligible=False,
    facilities=[],
    clause=None,
)  # noqa: E501
# ----------------------------------------------------------------- jurisdiction priority
case(
    "jur-india-to-eu-non-community",
    IN,
    D,
    dict(arr_country="DE", carrier_is_eu=False, dep_delay_min=200, arr_delay_min=200),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "jur-india-to-eu-community",
    IN,
    D,
    dict(
        arr_country="DE", carrier_is_eu=True, distance_km=6500, dep_delay_min=250, arr_delay_min=250
    ),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "jur-eu-to-india",
    EU,
    D,
    dict(arr_country="IN", distance_km=6500, dep_delay_min=250, arr_delay_min=250),
    jur="EU261",
    eligible=True,
    cash=600,
    currency="EUR",
    clause="Article 7(1)",
)  # noqa: E501
case(
    "jur-us-to-india",
    IN,
    D,
    dict(
        dep_country="US", arr_country="IN", dep_delay_min=250, arr_delay_min=250, block_time_min=900
    ),
    jur="DGCA",
    eligible=True,
    facilities=M,
    clause="3.4.1",
)  # noqa: E501
case(
    "jur-none-japan-singapore",
    EU,
    D,
    dict(dep_country="JP", arr_country="SG", arr_delay_min=300, dep_delay_min=300),
    jur="NONE",
    eligible=False,
    facilities=[],
    clause=None,
)  # noqa: E501
case(
    "jur-uk-to-eu-carrier-unknown",
    EU,
    D,
    dict(dep_country="GB", arr_country="FR", arr_delay_min=300, dep_delay_min=300),
    jur="NONE",
    eligible=False,
    facilities=[],
    clause=None,
)  # noqa: E501
