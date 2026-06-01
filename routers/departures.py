import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from models.departure import Mode, StationDepartures
from services.departures import fetch_all_departures

router = APIRouter(prefix="/departures", tags=["departures"])


@router.get("/", response_model=StationDepartures)
async def get_departures(request: Request):
    """
    Return all departures (rail + subway) sorted by scheduled time.
    Cached for `cache_ttl_seconds`; all mode/station filtering is done client-side.
    """
    cache = request.app.state.cache
    cached = cache.get("departures")
    if cached and time.monotonic() - cached["ts"] < request.app.state.cache_ttl:
        return cached["data"]

    client = request.app.state.transitland_client
    try:
        all_deps = await fetch_all_departures(client)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"transit.land error: {exc}") from exc

    result = StationDepartures(
        fetched_at=datetime.now(tz=timezone.utc),
        window_minutes=request.app.state.departure_window_minutes,
        rail_count=sum(1 for d in all_deps if d.mode == Mode.RAIL),
        subway_count=sum(1 for d in all_deps if d.mode == Mode.SUBWAY),
        departures=all_deps,
    )

    cache["departures"] = {"ts": time.monotonic(), "data": result}
    return result
