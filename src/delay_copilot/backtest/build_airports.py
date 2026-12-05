"""Regenerate airports.csv (reference data for jurisdiction, distance and local time).

Sources: OurAirports (public domain) for codes/coordinates/country, and the Iowa
Environmental Mesonet station network metadata for US time zones.
"""

import io

import httpx
import polars as pl

from delay_copilot.config import PACKAGE_DIR

OURAIRPORTS = "https://davidmegginson.github.io/ourairports-data/airports.csv"
IEM_NETWORK = "https://mesonet.agron.iastate.edu/geojson/network/{}_ASOS.geojson"
US_NETWORKS = (
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR VI GU AS MP"
).split()

# Codes BTS uses in historical files that differ from today's OurAirports code
# (renames such as PBI -> DJT, or FAA/IATA mismatches): BTS code -> (ICAO, current ICAO).
BTS_ALIASES = {
    "PBI": ("KPBI", "KDJT"),
    "AZA": ("KIWA", "KIWA"),
    "FCA": ("KGPI", "KGPI"),
    "USA": ("KJQF", "KJQF"),
    "HHH": ("KHXD", "KHXD"),
    "BJI": ("KBJI", "KBJI"),
    "SPN": ("PGSN", "PGSN"),
    "MQT": ("KSAW", "KSAW"),
    "SCE": ("KUNV", "KUNV"),
}


def main() -> None:
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        raw = client.get(OURAIRPORTS).raise_for_status().content
        zones: dict[str, str] = {}
        for state in US_NETWORKS:
            resp = client.get(IEM_NETWORK.format(state))
            if resp.status_code != 200:
                continue
            for feature in resp.json()["features"]:
                zones[feature["id"]] = feature["properties"]["tzname"]
    frame = (
        pl.read_csv(io.BytesIO(raw), infer_schema=False)
        .filter(
            pl.col("type").is_in(["large_airport", "medium_airport", "small_airport"])
            & (pl.col("scheduled_service") == "yes")
        )
        .select(
            icao=pl.coalesce("icao_code", "gps_code", "ident"),
            iata=pl.col("iata_code"),
            lat=pl.col("latitude_deg"),
            lon=pl.col("longitude_deg"),
            country=pl.col("iso_country"),
        )
        .filter(pl.col("iata").is_not_null() & (pl.col("icao").str.len_chars() == 4))
        .unique(subset="iata", keep="first", maintain_order=True)
        .with_columns(
            tz=pl.struct("iata", "icao", "country").map_elements(
                lambda r: zones.get(r["iata"]) or zones.get(r["icao"]) or "",
                return_dtype=pl.String,
            )
        )
    )
    extra = []
    for code, (icao, current) in BTS_ALIASES.items():
        found = frame.filter(pl.col("icao") == current)
        if found.is_empty():
            print(f"alias {code}: {current} not in OurAirports, skipped")
            continue
        row = found.row(0, named=True)
        zone = row["tz"] or zones.get(icao[1:]) or zones.get(icao) or ""
        extra.append({**row, "icao": icao, "iata": code, "tz": zone})
    frame = pl.concat(
        [frame.filter(~pl.col("iata").is_in(list(BTS_ALIASES))), pl.DataFrame(extra)]
    ).sort("icao")
    frame.write_csv(PACKAGE_DIR / "airports.csv")
    print(f"wrote {frame.height} airports, {frame.filter(pl.col('tz') != '').height} with tz")


if __name__ == "__main__":
    main()
