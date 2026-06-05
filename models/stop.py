from pydantic import BaseModel


class StopInfo(BaseModel):
    stop_id: str        # onestop_id
    stop_name: str
    lat: float
    lon: float
    mode: str           # "rail" | "subway"
