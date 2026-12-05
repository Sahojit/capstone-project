import hashlib
import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

FlightState = Literal["scheduled", "active", "landed", "cancelled", "diverted"]
FlightCategory = Literal["VFR", "MVFR", "IFR", "LIFR"]


class FlightLeg(BaseModel):
    flight_no: str
    tail: str | None
    dep_icao: str
    arr_icao: str
    sched_dep_utc: datetime
    actual_dep_utc: datetime | None
    sched_arr_utc: datetime
    actual_arr_utc: datetime | None
    status: FlightState
    dep_delay_min: int | None
    arr_delay_min: int | None


class WxObs(BaseModel):
    icao: str
    obs_time_utc: datetime
    raw_metar: str
    visibility_sm: float | None
    wind_kt: int | None
    gust_kt: int | None
    ceiling_ft: int | None
    flight_category: FlightCategory | None
    thunderstorm: bool
    snow: bool
    freezing_precip: bool


class SourceRef(BaseModel):
    source: Literal["aerodatabox", "aviationweather", "iem", "bts"]
    endpoint: str
    fetched_utc: datetime


class EvidenceSnapshot(BaseModel):
    snapshot_id: UUID
    snapshot_hash: str  # sha256 of canonical JSON, excluding this field
    created_utc: datetime
    subject: FlightLeg
    prev_legs: list[FlightLeg]  # ordered most-recent-first, max 3
    # dep_wx holds departure airports of the whole chain (subject airport first).
    dep_wx: list[WxObs]
    arr_wx: list[WxObs]
    dep_taf_raw: str | None
    sources: list[SourceRef]


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(snapshot: EvidenceSnapshot) -> str:
    data = snapshot.model_dump(mode="json", exclude={"snapshot_hash"})
    return hashlib.sha256(canonical_json(data).encode()).hexdigest()
