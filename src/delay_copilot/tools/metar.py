"""One METAR parser shared by the live and historical paths, so both see the same features."""

import re
from datetime import datetime

from delay_copilot.schemas.evidence import FlightCategory, WxObs

_WIND = re.compile(r"^(?:\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?(KT|MPS)$")
_CLOUD = re.compile(r"^(BKN|OVC|VV)(\d{3})")
_WX = re.compile(r"^(?:[-+]|VC)?(?:MI|PR|BC|DR|BL|SH|TS|FZ|DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG)+$")


def _visibility(tokens: list[str]) -> float | None:
    for i, tok in enumerate(tokens):
        if tok == "CAVOK":
            return 6.0
        if tok.endswith("SM"):
            body = tok[:-2].lstrip("PM")
            try:
                if "/" in body:
                    num, den = body.split("/")
                    value = int(num) / int(den)
                    if i and tokens[i - 1].isdigit() and len(tokens[i - 1]) == 1:
                        value += int(tokens[i - 1])
                    return value
                return float(body)
            except (ValueError, ZeroDivisionError):
                return None
        if i >= 2 and re.fullmatch(r"\d{4}", tok):  # ICAO metres
            return 6.0 if tok == "9999" else round(int(tok) / 1609.344, 2)
    return None


def _category(vis: float | None, ceiling: int | None) -> FlightCategory | None:
    if vis is None and ceiling is None:
        return None
    v = 99.0 if vis is None else vis
    c = 99999 if ceiling is None else ceiling
    if v < 1 or c < 500:
        return "LIFR"
    if v < 3 or c < 1000:
        return "IFR"
    if v <= 5 or c <= 3000:
        return "MVFR"
    return "VFR"


def parse_metar(icao: str, obs_time_utc: datetime, raw: str) -> WxObs:
    body = raw.split(" RMK")[0].split()
    wind = gust = ceiling = None
    weather: list[str] = []
    for tok in body:
        if m := _WIND.match(tok):
            factor = 1.94384 if m.group(3) == "MPS" else 1.0
            wind = round(int(m.group(1)) * factor)
            gust = round(int(m.group(2)) * factor) if m.group(2) else None
        elif m := _CLOUD.match(tok):
            height = int(m.group(2)) * 100
            ceiling = height if ceiling is None else min(ceiling, height)
        elif _WX.match(tok):
            weather.append(tok)
    vis = _visibility(body)
    return WxObs(
        icao=icao,
        obs_time_utc=obs_time_utc,
        raw_metar=raw,
        visibility_sm=vis,
        wind_kt=wind,
        gust_kt=gust,
        ceiling_ft=ceiling,
        flight_category=_category(vis, ceiling),
        thunderstorm=any("TS" in w for w in weather),
        snow=any("SN" in w or "SG" in w for w in weather),
        freezing_precip=any("FZRA" in w or "FZDZ" in w for w in weather),
    )
