"""Inputs to the deterministic rights layer.

Everything the rule engines need is an explicit field here, so a result can be traced to
its inputs. Nothing in this module calls a model.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from delay_copilot.schemas.diagnosis import CauseLabel
from delay_copilot.schemas.entitlement import Jurisdiction

# EU Member States, plus the French outermost regions that OurAirports lists under their own
# ISO codes. EEA states and Switzerland are NOT included: the corpus does not cover them.
EU_COUNTRIES = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE "
    "GP MQ GF RE YT".split()
)
EXTRAORDINARY_CAUSES = frozenset({CauseLabel.WEATHER, CauseLabel.NAS, CauseLabel.SECURITY})


class Facts(BaseModel):
    event: Literal["delay", "cancellation", "denied_boarding"]
    flight_date: date
    dep_country: str = Field(description="ISO 3166 alpha-2 of the departure airport")
    arr_country: str
    distance_km: float = Field(ge=0, description="great-circle distance, Article 7(4)")

    carrier_is_eu: bool | None = Field(None, description="operating carrier is a Community carrier")
    cause: CauseLabel | None = Field(None, description="root cause from the diagnosis")
    extraordinary: bool | None = Field(None, description="overrides the cause-based inference")

    block_time_min: int | None = None
    sched_dep_local_minute: int | None = Field(None, ge=0, lt=1440)
    dep_delay_min: int | None = None
    arr_delay_min: int | None = None

    notice_hours: float | None = Field(
        None, description="hours before departure the passenger was told of a cancellation"
    )
    reroute_dep_offset_min: int | None = Field(
        None,
        description="offered alternative departs this long after schedule (negative = earlier)",
    )
    reroute_arr_delay_min: int | None = Field(
        None,
        description="offered alternative arrives this many minutes after the scheduled arrival",
    )
    alt_dep_after_min: int | None = Field(
        None, description="denied boarding: alternative departs this long after the original"
    )
    accepted_alternative: bool | None = None
    voluntary: bool = False
    basic_fare_inr: Decimal | None = None
    contact_info_provided: bool = True
    checked_in_on_time: bool = True

    @property
    def is_extraordinary(self) -> bool:
        """Weather, ATC and security are treated as extraordinary; anything else is not.

        An unresolved cause (LATE_AIRCRAFT, MIXED, UNKNOWN, None) does not establish an
        extraordinary circumstance: the burden of proof is on the carrier.
        """
        if self.extraordinary is not None:
            return self.extraordinary
        return self.cause in EXTRAORDINARY_CAUSES

    @property
    def eu_intra(self) -> bool:
        return self.dep_country in EU_COUNTRIES and self.arr_country in EU_COUNTRIES


class JurisdictionResult(BaseModel):
    jurisdiction: Jurisdiction
    also_applicable: list[Jurisdiction] = []
    reason: str


class PassengerInput(BaseModel):
    """What only the passenger knows. Every field is optional; omitted means unknown."""

    passenger_name: str | None = None
    event: Literal["delay", "cancellation", "denied_boarding"] | None = None
    carrier_is_eu: bool | None = None
    extraordinary: bool | None = None
    notice_hours: float | None = None
    reroute_dep_offset_min: int | None = None
    reroute_arr_delay_min: int | None = None
    alt_dep_after_min: int | None = None
    accepted_alternative: bool | None = None
    voluntary: bool | None = None
    basic_fare_inr: Decimal | None = None
    contact_info_provided: bool | None = None
    checked_in_on_time: bool | None = None
