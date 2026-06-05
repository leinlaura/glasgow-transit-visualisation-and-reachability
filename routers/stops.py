import time

from fastapi import APIRouter, HTTPException, Request

from models.stop import StopInfo
from services.stops import fetch_glasgow_stops

router = APIRouter(prefix="/stops", tags=["stops"])

STOPS_CACHE_TTL = 86_400  # 24 h — stops rarely change


@router.get("/", response_model=list[StopInfo])
async def get_glasgow_stops(request: Request):
    """All Glasgow rail + subway stops, used for the reachability autocomplete."""
    cache = request.app.state.cache
    cached = cache.get("glasgow_stops")
    if cached and time.monotonic() - cached["ts"] < STOPS_CACHE_TTL:
        return cached["data"]

    client = request.app.state.transitland_client
    try:
        stops = await fetch_glasgow_stops(client)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    cache["glasgow_stops"] = {"ts": time.monotonic(), "data": stops}
    return stops
