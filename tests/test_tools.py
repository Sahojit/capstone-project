from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from delay_copilot.llm.limiter import TokenBucket
from delay_copilot.tools import airport_wx
from delay_copilot.tools.airport_wx import AirportWeather
from delay_copilot.tools.cache import MemoryCache, cached_get
from delay_copilot.tools.flight_status import AeroDataBox, UnexpectedResponse, parse_flight
from delay_copilot.tools.metar import parse_metar
from delay_copilot.tools.prev_leg import prev_legs
from tests.conftest import T0, cassette, inbound_leg, make_leg

HOST = "aerodatabox.p.rapidapi.com"


async def test_flight_status_and_prev_leg(no_network) -> None:  # type: ignore[no-untyped-def]
    number = no_network.get(url__regex=r".*/flights/number/AA100/.*").respond(
        json=cassette("aerodatabox_number.json")["body"]
    )
    no_network.get(url__regex=r".*/flights/reg/N000XX/2024-01-12.*").respond(
        json=cassette("aerodatabox_reg.json")["body"]
    )
    no_network.get(url__regex=r".*/flights/reg/N000XX/2024-01-11.*").respond(204)
    async with httpx.AsyncClient() as client:
        adb = AeroDataBox(client, MemoryCache(), "k", HOST)
        leg, ref = await adb.flight_status("aa 100", date(2024, 1, 12))
        again, ref2 = await adb.flight_status("AA100", date(2024, 1, 12))
        chain, _ = await prev_legs(adb, leg, date(2024, 1, 12), 3)
    assert (leg.status, leg.dep_delay_min, leg.actual_dep_utc) == ("scheduled", 90, None)
    assert again == leg and ref2 == ref and number.call_count == 1  # served from cache
    assert [(c.flight_no, c.arr_delay_min) for c in chain] == [("AA99", 85)]


def test_unexpected_shape_is_an_error_not_a_guess() -> None:
    with pytest.raises(UnexpectedResponse):
        parse_flight({"number": "AA 1", "status": "Arrived", "departure": {}, "arrival": {}})


def test_chain_requires_connecting_airports() -> None:
    from delay_copilot.tools.prev_leg import chain_backwards

    wrong_airport = inbound_leg(10, arr_icao="KDEN")
    assert chain_backwards(make_leg(), [wrong_airport], 3) == []


async def test_live_weather_from_recorded_cassette(no_network, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    rows = cassette("awc_metar_kord.json")
    no_network.get(url__regex=r".*/api/data/metar.*").respond(json=rows)
    no_network.get(url__regex=r".*/api/data/taf.*").respond(json=cassette("awc_taf_kord.json"))
    monkeypatch.setattr(airport_wx, "AWC_RETENTION", timedelta(days=100_000))
    at = datetime.fromtimestamp(max(r["obsTime"] for r in rows), UTC)
    async with httpx.AsyncClient() as client:
        weather = AirportWeather(client, MemoryCache())
        obs, ref = await weather.observations("KORD", at)
        taf, _ = await weather.taf("KORD", at)
    assert ref.source == "aviationweather" and obs[0].obs_time_utc == at
    assert obs[0].flight_category == rows[0]["fltCat"]
    assert taf and taf.startswith("TAF")


async def test_historical_weather_uses_iem(no_network) -> None:  # type: ignore[no-untyped-def]
    route = no_network.get(url__regex=r".*mesonet.*").respond(text=cassette("iem_ord_20240112.csv"))
    async with httpx.AsyncClient() as client:
        obs, ref = await AirportWeather(client, MemoryCache()).observations(
            "KORD", datetime(2024, 1, 12, 23, 0, tzinfo=UTC)
        )
    assert ref.source == "iem" and "station=ORD" in str(route.calls[0].request.url)
    assert obs and obs == sorted(obs, key=lambda o: o.obs_time_utc, reverse=True)


def test_metar_parser() -> None:
    obs = parse_metar("KORD", T0, "KORD 121800Z 04022G35KT 1 1/2SM -FZRA BR OVC007 M01/M02")
    assert (obs.visibility_sm, obs.wind_kt, obs.gust_kt, obs.ceiling_ft) == (1.5, 22, 35, 700)
    assert obs.flight_category == "IFR" and obs.freezing_precip and not obs.snow
    storm = parse_metar("KATL", T0, "KATL 121800Z 18010KT 10SM +TSRA BKN040CB RMK TSB05 SN")
    assert storm.thunderstorm and not storm.snow and storm.flight_category == "VFR"


async def test_retry_honours_retry_after(no_network) -> None:  # type: ignore[no-untyped-def]
    no_network.get("https://example.test/x").mock(
        side_effect=[
            httpx.Response(429, headers={"retry-after": "7"}),
            httpx.Response(200, json=[1]),
        ]
    )
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    async with httpx.AsyncClient() as client:
        hit = await cached_get(
            client,
            MemoryCache(),
            "https://example.test/x",
            ttl=timedelta(minutes=1),
            sleep=fake_sleep,
        )
    assert hit.payload == [1] and waits == [7.0]


async def test_token_bucket_waits_when_empty() -> None:
    now, waits = [0.0], []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    bucket = TokenBucket(2, clock=lambda: now[0], sleep=sleep)
    for _ in range(3):
        await bucket.acquire()
    assert waits == [pytest.approx(30.0)]
