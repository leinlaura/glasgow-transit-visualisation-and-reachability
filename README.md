# Glasgow Transit Visualisation

A real-time transit dashboard for Glasgow, built with FastAPI and MapLibre GL. Two modes:

- **Departures** — live departure board for Glasgow Queen Street and Glasgow Central (rail) and all 15 Glasgow Subway stations
- **Reachability** — pick any Glasgow rail or subway stop and see every destination reachable within 30 minutes, with up to one transfer

Data is sourced from the [Transitland REST API v2](https://www.transit.land/documentation/rest-api/).

---

## Features

### Departures
- Live departures for Queen Street (High/Low Level), Central (High/Low Level), and all 15 subway stops
- Filter by station and transport mode (Rail / Subway)
- Route polylines drawn on the map, coloured per route; hover a departure to highlight its line
- Subway circle shown when Subway mode is active
- Loaded on demand to avoid unnecessary API calls

### Reachability
- Autocomplete search across all 78 Glasgow rail stops and 15 subway stops
- Computes reachable stops within 30 minutes from now using real-time departure data
- Allows up to 1 transfer, with a minimum 5-minute transfer time
- Proximity transfers (< 400 m) handled automatically — e.g. Partick rail ↔ Partick subway
- Results shown as a list (sorted by arrival time) and as colour-coded map markers (green → amber → orange by arrival time)
- Route lines for each path drawn on the map
- Click a result to fly the map to that stop

---

## Architecture

```
main.py                  FastAPI app, lifespan, router registration
config.py                Settings (API key, stop IDs, Glasgow bbox)

clients/
  transitland.py         Async HTTP wrapper around Transitland REST API v2

services/
  departures.py          Fetch and parse departures for GQS, GC, subway stops
  stops.py               Fetch all Glasgow rail + subway stops (for autocomplete)
  reachability.py        Reachability algorithm (pure, no I/O)

routers/
  departures.py          GET /departures/
  routes.py              GET /routes/  and  GET /routes/by_ids
  stops.py               GET /stops/
  reachability.py        GET /reachability/?from_stop_id=...

models/
  departure.py           Departure, StationDepartures
  stop.py                StopInfo
  reachability.py        PathLeg, ReachableStop

static/
  index.html             Single-page frontend (MapLibre GL, vanilla JS)
```

### Reachability algorithm

The Transitland free REST API does not expose trip-level stop times, so reachability is computed by cross-referencing departure data across all Glasgow stops:

1. Fetch departures for all ~93 Glasgow stops in parallel (`next=1800 s`)
2. Build a `trip_index[trip_id][stop_id]` mapping of departure times and stop sequences
3. **Direct reach**: for each trip departing the origin within 30 min, find all downstream Glasgow stops with arrival ≤ 30 min
4. **Transfer reach**: for each directly-reachable stop with ≥ 5 min remaining, check departures from that stop (and any stop within 400 m) for onward trips within the remaining budget
5. Return results sorted by arrival time

The bulk departure fetch (~93 API calls) is cached for 15 minutes and shared across all origin queries, so only the first reachability request in a session is expensive.

---

## Setup

### Prerequisites
- Python 3.12+
- A [Transitland API key](https://www.transit.land/documentation/rest-api/) (free tier works)

### Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Configure

Copy `.env` and fill in your API key and stop IDs:

```bash
cp .env .env.local  # or edit .env directly
```

Required variables:

```env
TRANSITLAND_API_KEY=your_key_here

GQS_HIGH_LEVEL_ONESTOP_ID=s-gcuvz32hvf-glasgowqueenstreetplatform
GQS_LOW_LEVEL_ONESTOP_ID=s-gcuvz32vb8-glasgowqsllplatform
GC_HIGH_LEVEL_ONESTOP_ID=s-gcuvz0gwtv-glasgowcentralplatform
GC_LOW_LEVEL_ONESTOP_ID=s-gcuvz0g03u-glasgowcentllplatform

# All 15 Glasgow Subway stations (comma-separated onestop IDs)
SUBWAY_STOP_ONESTOP_IDS=s-gcuvwzjehs-weststreetsptsubwaystation,...
```

### Run

```bash
uvicorn main:app --reload
```

Open [http://localhost:8000](http://localhost:8000).

---

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/departures/` | Live departures (rail + subway), cached 30 min |
| `GET` | `/routes/` | Route geometries for GQS/GC departures |
| `GET` | `/routes/by_ids?ids=...` | Route geometries for specific onestop IDs |
| `GET` | `/stops/` | All Glasgow rail + subway stops |
| `GET` | `/reachability/?from_stop_id=...` | Reachable stops within 30 min |
| `GET` | `/health` | Health check |

---

## Caching

All responses are cached in-process. TTLs:

| Data | TTL |
|------|-----|
| Departures board | 30 min |
| Glasgow stops list | 24 h |
| Bulk departures (reachability) | 15 min |
| Per-origin reachability result | 5 min |
| Route geometries | 30 min |
