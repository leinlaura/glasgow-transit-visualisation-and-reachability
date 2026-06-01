from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class Mode(str, Enum):
    RAIL = "rail"
    SUBWAY = "subway"


class Platform(str, Enum):
    HIGH_LEVEL = "high_level"
    LOW_LEVEL = "low_level"


class Departure(BaseModel):
    trip_id: str
    route_onestop_id: Optional[str] = None
    stop_pattern_id: Optional[int] = None
    route_short_name: Optional[str] = None
    route_long_name: Optional[str] = None
    headsign: Optional[str] = None
    mode: Mode
    station: str              # "gqs", "gc", or subway stop onestop_id
    station_name: str         # human-readable
    platform: Optional[Platform] = None
    scheduled_time: str
    scheduled_local: str
    service_date: str


class StationDepartures(BaseModel):
    fetched_at: datetime
    window_minutes: int = 60
    rail_count: int
    subway_count: int
    departures: list[Departure]
