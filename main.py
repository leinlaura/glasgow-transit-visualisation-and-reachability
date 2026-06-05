import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)

from clients.transitland import TransitlandClient
from config import settings
from routers import departures, reachability, routes, stops


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.transitland_client = TransitlandClient()
    app.state.cache: dict = {}
    app.state.cache_ttl = settings.cache_ttl_seconds
    app.state.departure_window_minutes = settings.departure_window_minutes
    yield
    await app.state.transitland_client.aclose()


app = FastAPI(
    title="Glasgow Queen Street Departures",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(departures.router)
app.include_router(routes.router)
app.include_router(stops.router)
app.include_router(reachability.router)
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", include_in_schema=False)
async def serve_frontend():
    return FileResponse("static/index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}
