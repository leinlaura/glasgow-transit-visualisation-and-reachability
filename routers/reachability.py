import time

from fastapi import APIRouter, HTTPException, Query, Request

from models.reachability import ReachableStop
from services.reachability import compute_reachability, fetch_bulk_departures
from services.stops import fetch_glasgow_stops

router = APIRouter(prefix="/reachability", tags=["reachability"])

REACH_CACHE_TTL = 300       # 5 min per-origin result
BULK_DEP_TTL    = 900       # 15 min shared bulk departures — amortises ~93 API calls


@router.get("/", response_model=list[ReachableStop])
async def get_reachability(
    request: Request,
    from_stop_id: str = Query(..., description="Onestop ID of the origin stop"),
):
    """
    Returns all Glasgow stops reachable within 30 minutes from from_stop_id,
    with up to one transfer. Results sorted by arrival time.

    API call cost: ~93 calls on first request, 0 for subsequent requests
    within the 15-minute bulk-departures cache window.
    """
    cache = request.app.state.cache

    # Per-origin result cache
    reach_key = f"reach:{from_stop_id}"
    cached = cache.get(reach_key)
    if cached and time.monotonic() - cached["ts"] < REACH_CACHE_TTL:
        return cached["data"]

    client = request.app.state.transitland_client

    # Stops list (24 h cache)
    stops_cached = cache.get("glasgow_stops")
    if stops_cached and time.monotonic() - stops_cached["ts"] < 86_400:
        all_stops = stops_cached["data"]
    else:
        try:
            all_stops = await fetch_glasgow_stops(client)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        cache["glasgow_stops"] = {"ts": time.monotonic(), "data": all_stops}

    # Bulk departures cache — shared across all origin queries
    bulk_cached = cache.get("bulk_departures")
    if bulk_cached and time.monotonic() - bulk_cached["ts"] < BULK_DEP_TTL:
        bulk_deps = bulk_cached["data"]
    else:
        try:
            bulk_deps = await fetch_bulk_departures(client, all_stops)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        cache["bulk_departures"] = {"ts": time.monotonic(), "data": bulk_deps}

    result = compute_reachability(from_stop_id, all_stops, bulk_deps)

    cache[reach_key] = {"ts": time.monotonic(), "data": result}
    return result
