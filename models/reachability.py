from pydantic import BaseModel


class PathLeg(BaseModel):
    from_stop_name: str
    route_name: str
    route_onestop_id: str | None = None
    depart_time: str    # "HH:MM"
    arrive_time: str    # "HH:MM"
    to_stop_name: str


class ReachableStop(BaseModel):
    stop_id: str
    stop_name: str
    lat: float
    lon: float
    arrival_minutes: int    # minutes from now
    arrive_time: str        # "HH:MM"
    path: list[PathLeg]
