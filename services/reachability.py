"""
30-minute reachability from a Glasgow stop, with up to 1 transfer.

Strategy (no trip stop_times in the free REST API):
  1. Caller fetches departures for every Glasgow stop once and caches them.
  2. Build trip_index[trip_id][stop_id] = (departure_dt, stop_sequence, route_name, headsign).
  3. From the origin, find all downstream stops reachable in <= 30 min directly.
  4. For each directly-reachable stop with >= 5 min remaining, find its departures
     to further stops, still within the 30-min budget (1 transfer).
  5. Proximity transfers: stops within PROXIMITY_TRANSFER_METRES are treated as
     the same interchange (catches Partick rail <-> Partick subway, etc.).
"""

import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone

from clients.transitland import TransitlandClient
from config import PROXIMITY_TRANSFER_METRES
from models.reachability import PathLeg, ReachableStop
from models.stop import StopInfo

log = logging.getLogger(__name__)

WINDOW_SECONDS = 1800
BUDGET_MINUTES = 30
MIN_TRANSFER_MINUTES = 5


# ── Haversine distance (metres) ──────────────────────────────────────────────

def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _parse_dt(s: str) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _fmt(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _build_trip_index(stop_id: str, raw: dict) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for stop_block in raw.get("stops", []):
        for dep in stop_block.get("departures", []):
            trip = dep.get("trip", {})
            trip_id = trip.get("trip_id")
            if not trip_id:
                continue
            route = trip.get("route", {})
            route_name = (
                route.get("route_short_name")
                or route.get("route_long_name")
                or "Service"
            )
            headsign  = trip.get("trip_headsign", "")
            route_oid = route.get("onestop_id")
            seq = dep.get("stop_sequence", 0)
            dt = _parse_dt(dep.get("departure", {}).get("scheduled_local", ""))
            if dt is None:
                continue
            result.setdefault(trip_id, {})[stop_id] = {
                "dt": dt, "seq": seq, "route": route_name,
                "headsign": headsign, "route_oid": route_oid,
            }
    return result


# ── Bulk fetch (called once; result is cached by the router) ─────────────────

async def fetch_bulk_departures(
    client: TransitlandClient,
    all_stops: list[StopInfo],
) -> dict[str, dict]:
    """Fetch departures for all stops in parallel. Returns {stop_id: raw_response}."""
    log.info("Bulk-fetching departures for %d stops", len(all_stops))
    raws = await asyncio.gather(
        *[client.get_stop_departures(s.stop_id, next_seconds=WINDOW_SECONDS) for s in all_stops],
        return_exceptions=True,
    )
    result = {}
    for stop, raw in zip(all_stops, raws):
        if isinstance(raw, Exception):
            log.warning("Departures fetch failed for %s: %s", stop.stop_id, raw)
        else:
            result[stop.stop_id] = raw
    log.info("Bulk fetch complete: %d/%d stops succeeded", len(result), len(all_stops))
    return result


# ── Algorithm (pure, no I/O) ─────────────────────────────────────────────────

def compute_reachability(
    origin_id: str,
    all_stops: list[StopInfo],
    bulk_departures: dict[str, dict],
) -> list[ReachableStop]:
    now = datetime.now(tz=timezone.utc).astimezone()

    stop_map: dict[str, StopInfo] = {s.stop_id: s for s in all_stops}
    if origin_id not in stop_map:
        log.warning("Origin %s not in stops list", origin_id)
        return []

    origin = stop_map[origin_id]

    # ── Build merged trip index ───────────────────────────────────────────────
    trip_index: dict[str, dict] = {}
    for stop_id, raw in bulk_departures.items():
        for trip_id, entries in _build_trip_index(stop_id, raw).items():
            trip_index.setdefault(trip_id, {}).update(entries)

    log.info("Trip index: %d unique trips", len(trip_index))

    # ── Proximity map ─────────────────────────────────────────────────────────
    proximity: dict[str, list[str]] = {s.stop_id: [] for s in all_stops}
    for i, a in enumerate(all_stops):
        for b in all_stops[i + 1:]:
            if _dist_m(a.lat, a.lon, b.lat, b.lon) <= PROXIMITY_TRANSFER_METRES:
                proximity[a.stop_id].append(b.stop_id)
                proximity[b.stop_id].append(a.stop_id)

    # ── Direct reach ─────────────────────────────────────────────────────────
    reachable: dict[str, ReachableStop] = {}

    origin_entries = [
        (trip_id, entries[origin_id])
        for trip_id, entries in trip_index.items()
        if origin_id in entries
    ]

    for trip_id, origin_entry in origin_entries:
        dep_dt = origin_entry["dt"]
        dep_minutes = (dep_dt - now).total_seconds() / 60
        if dep_minutes < 0 or dep_minutes > BUDGET_MINUTES:
            continue

        route_name  = origin_entry["route"]
        headsign    = origin_entry["headsign"]
        route_oid   = origin_entry.get("route_oid")
        origin_seq  = origin_entry["seq"]
        leg_label   = f"{route_name} → {headsign}" if headsign else route_name

        for stop_id, entry in trip_index[trip_id].items():
            if stop_id == origin_id or entry["seq"] <= origin_seq:
                continue
            arrive_dt      = entry["dt"]
            arrive_minutes = (arrive_dt - now).total_seconds() / 60
            if arrive_minutes < 0 or arrive_minutes > BUDGET_MINUTES:
                continue
            info = stop_map.get(stop_id)
            if not info:
                continue
            if stop_id not in reachable or arrive_minutes < reachable[stop_id].arrival_minutes:
                reachable[stop_id] = ReachableStop(
                    stop_id=stop_id, stop_name=info.stop_name,
                    lat=info.lat, lon=info.lon,
                    arrival_minutes=int(arrive_minutes), arrive_time=_fmt(arrive_dt),
                    path=[PathLeg(
                        from_stop_name=origin.stop_name, route_name=leg_label,
                        route_onestop_id=route_oid,
                        depart_time=_fmt(dep_dt), arrive_time=_fmt(arrive_dt),
                        to_stop_name=info.stop_name,
                    )],
                )

    log.info("Direct reach: %d stops", len(reachable))

    # ── Transfer reach (max 1 transfer) ──────────────────────────────────────
    for transfer_stop_id, direct_rs in list(reachable.items()):
        if BUDGET_MINUTES - direct_rs.arrival_minutes < MIN_TRANSFER_MINUTES:
            continue

        arrive_at_transfer = now + timedelta(minutes=direct_rs.arrival_minutes)
        earliest_board     = arrive_at_transfer + timedelta(minutes=MIN_TRANSFER_MINUTES)
        interchange_ids    = [transfer_stop_id] + proximity.get(transfer_stop_id, [])

        for interchange_id in interchange_ids:
            interchange_info = stop_map.get(interchange_id)
            if not interchange_info:
                continue

            for entries2 in trip_index.values():
                if interchange_id not in entries2:
                    continue
                t2_entry = entries2[interchange_id]
                dep_dt2  = t2_entry["dt"]
                if dep_dt2 < earliest_board:
                    continue
                dep_minutes2 = (dep_dt2 - now).total_seconds() / 60
                if dep_minutes2 > BUDGET_MINUTES:
                    continue

                route_name2 = t2_entry["route"]
                headsign2   = t2_entry["headsign"]
                route_oid2  = t2_entry.get("route_oid")
                t2_seq      = t2_entry["seq"]
                leg2_label  = f"{route_name2} → {headsign2}" if headsign2 else route_name2

                for stop_id2, entry2 in entries2.items():
                    if stop_id2 in (origin_id, transfer_stop_id, interchange_id):
                        continue
                    if entry2["seq"] <= t2_seq:
                        continue
                    arrive_dt2      = entry2["dt"]
                    arrive_minutes2 = (arrive_dt2 - now).total_seconds() / 60
                    if arrive_minutes2 < 0 or arrive_minutes2 > BUDGET_MINUTES:
                        continue
                    info2 = stop_map.get(stop_id2)
                    if not info2:
                        continue
                    if stop_id2 not in reachable or arrive_minutes2 < reachable[stop_id2].arrival_minutes:
                        reachable[stop_id2] = ReachableStop(
                            stop_id=stop_id2, stop_name=info2.stop_name,
                            lat=info2.lat, lon=info2.lon,
                            arrival_minutes=int(arrive_minutes2), arrive_time=_fmt(arrive_dt2),
                            path=[
                                *direct_rs.path,
                                PathLeg(
                                    from_stop_name=interchange_info.stop_name,
                                    route_name=leg2_label,
                                    route_onestop_id=route_oid2,
                                    depart_time=_fmt(dep_dt2), arrive_time=_fmt(arrive_dt2),
                                    to_stop_name=info2.stop_name,
                                ),
                            ],
                        )

    log.info("Total reachable (direct + transfer): %d", len(reachable))
    return sorted(reachable.values(), key=lambda r: r.arrival_minutes)
