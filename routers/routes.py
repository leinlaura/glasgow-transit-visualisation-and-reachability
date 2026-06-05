"""
Route geometry endpoint.

Strategy:
1. Fetch the next-hour departures for both platforms.
2. Collect every unique route_onestop_id seen in those trips (e.g. "r-gcv-edin~edin").
3. For each, call GET /routes?onestop_id=...&include_geometry=true — this reliably
   returns the full polyline for that rail route.
4. Assign a distinct colour per route and return.

Note: transit.land's REST API does not expose a /trips endpoint, so trip-level
geometry is not available. We use route-level geometry (the full line) instead.
Within the departure board, individual trips share a route colour; hover
highlights that route's polyline on the map.
"""

import asyncio
import colorsys
import logging
import time

from fastapi import APIRouter, HTTPException, Query, Request

from clients.transitland import TransitlandClient
from config import settings

log = logging.getLogger(__name__)
router = APIRouter(prefix="/routes", tags=["routes"])


def _route_color(index: int, total: int) -> str:
    """Return a hex color with hue evenly distributed across all routes."""
    hue = index / max(total, 1)
    r, g, b = colorsys.hls_to_rgb(hue, 0.60, 0.85)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def _collect_route_ids(raw: dict) -> dict[str, str]:
    """Return {route_onestop_id: short_name} for every route seen in a stop response."""
    found: dict[str, str] = {}
    for stop_block in raw.get("stops", []):
        for dep in stop_block.get("departures", []):
            route = dep.get("trip", {}).get("route", {})
            oid = route.get("onestop_id")
            if oid and oid not in found:
                found[oid] = route.get("route_short_name") or route.get("route_long_name") or oid
    return found


def _extract_geometry(data: dict) -> dict | None:
    """
    Handle two transit.land response shapes:
      • Path param:  {"id": ..., "geometry": {...}, ...}   (single route object)
      • Query param: {"routes": [{...}], "meta": {...}}    (list)
    """
    # Single-object path-param response
    if "geometry" in data:
        return data["geometry"] or None
    # List response
    routes = data.get("routes", [])
    if routes:
        return routes[0].get("geometry") or None
    return None


async def _fetch_geometry(client: TransitlandClient, route_oid: str) -> dict | None:
    try:
        data = await client.get_route(route_oid)
        geom = _extract_geometry(data)
        log.info("Route %s geometry → %s", route_oid, geom.get("type") if geom else "NULL")
        if not geom:
            return None
        return {"id": route_oid, "geometry": geom}
    except Exception as exc:
        log.warning("Geometry fetch failed for %s: %s", route_oid, exc)
        return None


@router.get("/debug")
async def debug_route_geometry(request: Request):
    """
    Visit /routes/debug to see exactly what transit.land returns for the first
    route found in the current departures. Useful for diagnosing geometry issues.
    """
    client: TransitlandClient = request.app.state.transitland_client
    raw = await client.get_stop_departures(
        settings.gqs_low_level_onestop_id,
        next_seconds=settings.departure_window_minutes * 60,
    )
    route_info = _collect_route_ids(raw)
    if not route_info:
        return {"error": "no routes found in departures"}

    oid = next(iter(route_info))
    data = await client.get_route(oid)
    geom = _extract_geometry(data)
    return {
        "route_onestop_id": oid,
        "response_top_level_keys": list(data.keys()),
        "geometry_present": geom is not None,
        "geometry_type": geom.get("type") if geom else None,
        "geometry_coordinate_count": (
            len(geom.get("coordinates", [])) if geom else None
        ),
        "raw_geometry": geom,
    }


@router.get("/")
async def get_routes(request: Request):
    """
    Returns one GeoJSON geometry per unique rail route serving GQS in the
    next-hour window, each with an assigned display colour.
    Cached for 5 minutes.
    """
    cache = request.app.state.cache
    cached = cache.get("routes")
    if cached and time.monotonic() - cached["ts"] < request.app.state.cache_ttl:
        return cached["data"]

    client: TransitlandClient = request.app.state.transitland_client
    window = settings.departure_window_minutes * 60

    rail_ids = [s for s in [
        settings.gqs_high_level_onestop_id,
        settings.gqs_low_level_onestop_id,
        settings.gc_high_level_onestop_id,
        settings.gc_low_level_onestop_id,
    ] if s]
    subway_ids = [s.strip() for s in settings.subway_stop_onestop_ids.split(",") if s.strip()]

    try:
        rail_raws, subway_raws = await asyncio.gather(
            asyncio.gather(*[client.get_stop_departures(sid, next_seconds=window) for sid in rail_ids]),
            asyncio.gather(*[client.get_stop_departures(sid, next_seconds=window) for sid in subway_ids]),
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    route_names: dict[str, str] = {}
    route_modes: dict[str, str] = {}
    for raw in rail_raws:
        for oid, name in _collect_route_ids(raw).items():
            route_names[oid] = name
            route_modes[oid] = "rail"
    for raw in subway_raws:
        for oid, name in _collect_route_ids(raw).items():
            route_names[oid] = name
            route_modes.setdefault(oid, "subway")
    log.info("Unique routes to fetch geometry for: %s", list(route_names.keys()))

    # Fetch all geometries concurrently
    tasks = [_fetch_geometry(client, oid) for oid in route_names]
    fetched = [r for r in await asyncio.gather(*tasks) if r is not None]

    # Merge in name, colour, and mode
    total = len(fetched)
    result = []
    for i, item in enumerate(fetched):
        oid = item["id"]
        result.append({
            "id": oid,
            "short_name": route_names.get(oid, oid),
            "color": _route_color(i, total),
            "mode": route_modes.get(oid, "rail"),
            "geometry": item["geometry"],
        })

    log.info("Route shapes ready: %d", len(result))
    cache["routes"] = {"ts": time.monotonic(), "data": result}
    return result


@router.get("/by_ids")
async def get_routes_by_ids(
    request: Request,
    ids: str = Query(..., description="Comma-separated route onestop IDs"),
):
    """
    Return geometry for specific route onestop IDs (used by the reachability view).
    Each route gets a fixed accent colour — not the same palette as the departures view.
    Cached per ID set for the session cache TTL.
    """
    route_ids = [r.strip() for r in ids.split(",") if r.strip()]
    if not route_ids:
        return []

    cache_key = "routes_by_ids:" + ",".join(sorted(route_ids))
    cache = request.app.state.cache
    cached = cache.get(cache_key)
    if cached and time.monotonic() - cached["ts"] < request.app.state.cache_ttl:
        return cached["data"]

    client: TransitlandClient = request.app.state.transitland_client
    fetched = [r for r in await asyncio.gather(
        *[_fetch_geometry(client, oid) for oid in route_ids]
    ) if r is not None]

    total = len(fetched)
    result = [
        {
            "id": item["id"],
            "color": _route_color(i, total),
            "geometry": item["geometry"],
        }
        for i, item in enumerate(fetched)
    ]

    cache[cache_key] = {"ts": time.monotonic(), "data": result}
    return result
