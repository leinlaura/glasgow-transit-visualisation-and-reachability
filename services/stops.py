"""Fetch and cache all Glasgow transit stops (rail + subway)."""

import re

from clients.transitland import TransitlandClient
from config import settings
from models.stop import StopInfo


def _clean_rail_name(raw: str) -> str:
    name = re.sub(r"\s+[Pp]latform.*$", "", raw).strip().title()
    # Fix abbreviated names from Transitland data
    name = name.replace("Qs Ll", "Queen Street (Low Level)")
    name = name.replace("Cent Ll", "Central (Low Level)")
    return name


async def fetch_glasgow_stops(client: TransitlandClient) -> list[StopInfo]:
    rail_raw = await client.get_glasgow_rail_stops()

    rail_stops = []
    for s in rail_raw:
        coords = s.get("geometry", {}).get("coordinates", [])
        if len(coords) < 2:
            continue
        rail_stops.append(StopInfo(
            stop_id=s["onestop_id"],
            stop_name=_clean_rail_name(s.get("stop_name", s["onestop_id"])),
            lon=coords[0],
            lat=coords[1],
            mode="rail",
        ))

    subway_ids = [sid.strip() for sid in settings.subway_stop_onestop_ids.split(",") if sid.strip()]
    # Subway coords match the hardcoded JS list; we inline them here keyed by onestop_id
    SUBWAY_COORDS: dict[str, tuple[float, float, str]] = {
        "s-gcuvwzjehs-weststreetsptsubwaystation":    (-4.25525, 55.85727, "West Street"),
        "s-gcuvvcmj5x-govansptsubwaystation":         (-4.31061, 55.86226, "Govan"),
        "s-gcuvwrm8zc-kinningparksptsubwaystation":   (-4.28777, 55.85051, "Kinning Park"),
        "s-gcuvz1qy2k-buchananstreetsptsubwaystation":(-4.25341, 55.86246, "Buchanan Street"),
        "s-gcuvwxnv2r-shieldsroadsptsubwaystation":   (-4.27538, 55.84994, "Shields Road"),
        "s-gcuvyg532d-stgeorgescrosssptsubwaystation":(-4.26919, 55.87120, "St Georges Cross"),
        "s-gcuvxpdbgr-bridgestreetsptsubwaystation":  (-4.25877, 55.85192, "Bridge Street"),
        "s-gcuvy012tg-ibroxsptsubwaystation":         (-4.30467, 55.85460, "Ibrox"),
        "s-gcuvy7c8u3-hillheadsptsubwaystation":      (-4.29341, 55.87523, "Hillhead"),
        "s-gcuvwr8czp-cessnocksptsubwaystation":      (-4.29431, 55.85209, "Cessnock"),
        "s-gcuvvfy92h-particksptsubwaystation":       (-4.30869, 55.86984, "Partick"),
        "s-gcuvz0t2js-stenochsptsubwaystation":       (-4.25993, 55.86807, "St Enoch"),
        "s-gcuvz46p07-cowcaddenssptsubwaystation":    (-4.25993, 55.86807, "Cowcaddens"),
        "s-gcuvy4uzd6-kelvinhallsptsubwaystation":    (-4.30001, 55.87090, "Kelvinhall"),
        "s-gcuvyeeeq7-kelvinbridgesptsubwaystation":  (-4.27959, 55.87430, "Kelvinbridge"),
    }

    subway_stops = []
    for sid in subway_ids:
        if sid in SUBWAY_COORDS:
            lon, lat, name = SUBWAY_COORDS[sid]
            subway_stops.append(StopInfo(stop_id=sid, stop_name=name, lat=lat, lon=lon, mode="subway"))

    return rail_stops + subway_stops
