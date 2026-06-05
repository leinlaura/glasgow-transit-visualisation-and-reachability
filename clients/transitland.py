"""Thin async wrapper around the transit.land REST API v2."""

import json
import logging

import httpx

from config import GLASGOW_BBOX, settings

log = logging.getLogger(__name__)


class TransitlandClient:
    def __init__(self) -> None:
        self._base = settings.transitland_base_url
        self._key = settings.transitland_api_key
        self._http = httpx.AsyncClient(timeout=10.0)

    async def aclose(self) -> None:
        await self._http.aclose()

    def _params(self, extra: dict) -> dict:
        return {"apikey": self._key, **extra}

    async def get_stop_departures(
        self,
        onestop_id: str,
        *,
        next_seconds: int = 1800,
    ) -> dict:
        """
        GET /stops/{onestop_id}/departures

        Returns departures within the next `next_seconds` window.
        """
        url = f"{self._base}/stops/{onestop_id}/departures"
        params = self._params({"next": next_seconds, "include_alerts": "false"})
        log.debug("GET %s next=%s", url, next_seconds)
        response = await self._http.get(url, params=params)
        log.info("transit.land %s → HTTP %s", url, response.status_code)
        response.raise_for_status()
        data = response.json()
        log.debug("raw response (first 2000 chars): %s", json.dumps(data)[:2000])
        return data

    async def get_route(self, route_onestop_id: str) -> dict:
        """GET /routes/{onestop_id}?include_geometry=true — route polyline via path param."""
        url = f"{self._base}/routes/{route_onestop_id}"
        params = self._params({"include_geometry": "true"})
        log.debug("GET route geometry (path) for %s", route_onestop_id)
        response = await self._http.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        log.info(
            "Route %s response keys: %s | geometry: %s",
            route_onestop_id,
            list(data.keys()),
            data.get("geometry", {}).get("type") if isinstance(data.get("geometry"), dict) else data.get("geometry"),
        )
        return data

    async def get_glasgow_rail_stops(self) -> list[dict]:
        """GET /stops?bbox=...&served_by_route_types=2 — all rail platform stops in Glasgow."""
        url = f"{self._base}/stops"
        params = self._params({
            "bbox": GLASGOW_BBOX,
            "served_by_route_types": "2",
            "limit": 200,
        })
        response = await self._http.get(url, params=params)
        response.raise_for_status()
        return response.json().get("stops", [])

    async def get_routes_for_stop(self, onestop_id: str) -> dict:
        """GET /routes?served_by_onestop_ids=... — routes passing through a stop, with geometry."""
        url = f"{self._base}/routes"
        params = self._params({
            "served_by_onestop_ids": onestop_id,
            "include_geometry": "true",
            "limit": 50,
        })
        log.debug("GET routes for stop %s", onestop_id)
        response = await self._http.get(url, params=params)
        log.info("transit.land routes for %s → HTTP %s", onestop_id, response.status_code)
        response.raise_for_status()
        return response.json()
