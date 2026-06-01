import asyncio
import logging

from clients.transitland import TransitlandClient
from config import settings
from models.departure import Departure, Mode, Platform

log = logging.getLogger(__name__)


def _scheduled_time(dep_block: dict) -> str:
    iso = dep_block.get("departure", {}).get("scheduled_local", "")
    if iso:
        try:
            return iso[11:16]
        except IndexError:
            pass
    raw = dep_block.get("departure_time", "")
    return raw[:5] if len(raw) >= 5 else raw


def _parse_departures(
    raw: dict,
    mode: Mode,
    station: str,
    station_name: str,
    platform: Platform | None = None,
) -> list[Departure]:
    stops = raw.get("stops", [])
    log.info("[%s/%s] stops: %d", mode.value, station, len(stops))

    departures: list[Departure] = []
    for stop_block in stops:
        for dep in stop_block.get("departures", []):
            trip = dep.get("trip", {})
            route = trip.get("route", {})
            departures.append(
                Departure(
                    trip_id=trip.get("trip_id", "unknown"),
                    route_onestop_id=route.get("onestop_id"),
                    stop_pattern_id=trip.get("stop_pattern_id"),
                    route_short_name=route.get("route_short_name"),
                    route_long_name=route.get("route_long_name"),
                    headsign=trip.get("trip_headsign"),
                    mode=mode,
                    station=station,
                    station_name=station_name,
                    platform=platform,
                    scheduled_time=_scheduled_time(dep),
                    scheduled_local=dep.get("departure", {}).get("scheduled_local", ""),
                    service_date=dep.get("service_date", ""),
                )
            )
    return departures


async def _fetch_rail_stop(
    client: TransitlandClient,
    onestop_id: str,
    station: str,
    station_name: str,
    platform: Platform,
    window: int,
) -> list[Departure]:
    if not onestop_id:
        return []
    raw = await client.get_stop_departures(onestop_id, next_seconds=window)
    return _parse_departures(raw, Mode.RAIL, station, station_name, platform)


async def _fetch_subway_stop(
    client: TransitlandClient,
    onestop_id: str,
    window: int,
) -> list[Departure]:
    raw = await client.get_stop_departures(onestop_id, next_seconds=window)
    stops = raw.get("stops", [])
    station_name = ""
    if stops:
        station_name = stops[0].get("stop_name") or stops[0].get("name") or ""
        # Departures are nested under children for parent stations
        children = stops[0].get("children", [])
        if children:
            flat = {"stops": children}
            return _parse_departures(flat, Mode.SUBWAY, onestop_id, station_name or onestop_id)
    return _parse_departures(raw, Mode.SUBWAY, onestop_id, station_name or onestop_id)


async def fetch_all_departures(client: TransitlandClient) -> list[Departure]:
    window_seconds = settings.departure_window_minutes * 60

    subway_ids = [s.strip() for s in settings.subway_stop_onestop_ids.split(",") if s.strip()]

    results = await asyncio.gather(
        _fetch_rail_stop(client, settings.gqs_high_level_onestop_id, "gqs", "Glasgow Queen Street", Platform.HIGH_LEVEL, window_seconds),
        _fetch_rail_stop(client, settings.gqs_low_level_onestop_id,  "gqs", "Glasgow Queen Street", Platform.LOW_LEVEL,  window_seconds),
        _fetch_rail_stop(client, settings.gc_high_level_onestop_id,  "gc",  "Glasgow Central",      Platform.HIGH_LEVEL, window_seconds),
        _fetch_rail_stop(client, settings.gc_low_level_onestop_id,   "gc",  "Glasgow Central",      Platform.LOW_LEVEL,  window_seconds),
        *[_fetch_subway_stop(client, sid, window_seconds) for sid in subway_ids],
    )

    departures = [d for deps in results for d in deps]
    departures.sort(key=lambda d: d.scheduled_local)
    return departures
