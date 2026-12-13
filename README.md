# Weather-Aware Truck Routing

Picks the safest truck route by comparing three route options against the
weather forecast **at the time the truck will actually reach each point**,
using wind, rain and snow thresholds plus load-weight rules.

React + Django. No API keys needed: routing uses OSRM, place search uses
Photon (OpenStreetMap) and weather uses Open-Meteo.

> Status: backend complete (phase 1). Frontend (map, heatmap, slider) is phase 2.

## Run the backend

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver    # http://localhost:8000
python -m pytest              # 110 tests
```

## API

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/geocode?q=dallas` | Place suggestions for the search boxes |
| `POST` | `/api/plan` | Plans the trip: 3 routes, checkpoints, risk, recommendation |
| `GET` | `/api/heatmap/{corridor_id}` | Risk for the trip corridor, hour 0 to 48 after departure |
| `GET` | `/api/health` | Health check |

Example request:

```json
POST /api/plan
{
  "origin": "Dallas, Texas",
  "destination": {"label": "Kansas City", "lat": 39.0997, "lon": -94.5786},
  "departure_at": "2026-12-14T08:00:00-06:00",
  "load_lb": 42000,
  "interval_mi": 25
}
```

`origin` and `destination` take either text (geocoded on the server) or a
`{label, lat, lon}` object from the autocomplete. `interval_mi` is 10, 25 or 50.

## How it works

```
POST /api/plan
  -> geocode origin/destination            (Photon)
  -> 3 distinct routes                      (OSRM + via-point fallback)
  -> checkpoint every N miles, with ETA     (from per-segment road speeds)
  -> forecast at each checkpoint's ETA      (Open-Meteo, batched + cached)
  -> risk level per checkpoint              (brief's thresholds + load rules)
  -> miles per level, ranking, reasons
  -> corridor grid stored for the heatmap
```

Code layout:

```
backend/planner/
  domain/        pure logic, no I/O, fully unit-tested
    risk.py        thresholds and load rules
    sampling.py    route line, checkpoints, ETAs
    forecast.py    reading an hourly forecast at any moment
    recommend.py   per-route summary and ranking
    corridor.py    heatmap grid around the routes
  providers/     OSRM, Photon, Open-Meteo clients
  services.py    plan_trip / corridor_heatmap use cases
  views.py       thin DRF views
```

## Decisions and assumptions

The brief leaves some points open. These are the choices made, and why.

**Risk rules**
- **Band edges.** The brief's ranges touch (rain "0.10–0.25" and "0.25–0.50").
  Each band includes its lower bound, so 0.25 in/hr is High. The top bands are
  written ">1.00" and ">3.0", so exactly 1.00 in/hr rain is still Severe.
  Wind is written "≥55", so 55 mph is No Travel.
- **Several conditions at once.** A checkpoint takes the worst of its wind,
  rain and snow levels. The response lists which condition caused it.
- **Wind** is classified on sustained wind speed, as in the brief's table.
  Gusts are returned for display only.
- **Rain** is Open-Meteo's `rain + showers`. Its `precipitation` total also
  includes snow, which would count snow twice.
- **Load rules** use "more than" exactly as written: 30,000 lb and 40,000 lb
  themselves do not trigger the override.

**Timing**
- ETAs come from the router's travel time for every road segment, so the
  truck is slow in cities and fast on interstates rather than moving at one
  average speed.
- OSRM uses car speeds, so no segment is driven faster than
  `TRUCK_MAX_SPEED_MPH` (default 65 mph, a typical governed truck).
- Wind is interpolated between forecast hours. Rain and snow are hourly
  totals, so a moment takes the value of the hour that contains it.
- Mandatory rest breaks (hours-of-service) are not modelled; a long trip is
  treated as one continuous drive.
- Departures are limited to the next 5 days, where forecasts are useful.

**Miles and ranking**
- Each checkpoint stands for the road halfway back to the previous checkpoint
  and halfway on to the next. These stretches add up to the whole route.
- Ranking follows the brief: fewest Severe miles, then fewest High miles,
  then lowest average risk (mile-weighted, Low = 0 … No Travel = 4), then
  shortest time.
- **No Travel miles are compared first.** The brief does not rank them, but
  they are worse than Severe.
- **Average risks within 0.10 count as a tie.** Otherwise Los Angeles to
  Denver recommended a route 7 hours longer because 25 fewer miles were
  Moderate (average 0.02 instead of 0.05).
- If every route crosses No Travel conditions, the least bad route is still
  shown, with a warning to change the departure time.

**Routes**
- OSRM often returns fewer than 3 alternatives. The backend then requests
  routes through a via point left and right of the fastest route's midpoint,
  further out each round, and keeps only routes that share less than 75% of
  their length with routes already found and are at most 45% longer than the
  fastest.

**Heatmap**
- The corridor is a grid of points within 40 km of any route, spaced so the
  grid has around 450 points. Grid spacing is a multiple of 0.1°, matching the
  weather cache, so heatmap cells and checkpoints share forecasts.
- Levels for all 49 hours are worked out on the server and sent as one
  character per cell per hour, so moving the slider never calls the API.

**Caching**
- Forecasts are cached per 0.1° cell for an hour, routes for a day and
  place searches for a day. This keeps the app within the free tiers of the
  keyless services.
