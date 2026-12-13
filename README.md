# Weather-Aware Truck Routing

Picks the safest truck route by comparing three route options against the
weather forecast **at the time the truck will actually reach each point**,
using wind, rain and snow thresholds plus load-weight rules.

React + Django. No API keys needed: routing uses OSRM, place search uses
Photon (OpenStreetMap) and weather uses Open-Meteo.

**Live app:** https://weather-aware-truck-routing-g8gf.onrender.com

It runs on Render's free plan, which sleeps after 15 minutes without
visitors, so the first page load or plan can take up to a minute.

## Run it locally

Needs Python 3.11+ and Node 20+.

```bash
# 1. API (terminal 1)
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python manage.py runserver    # http://localhost:8000

# 2. Web app with hot reload (terminal 2)
cd frontend
npm install
npm run dev                   # http://localhost:5173, proxies /api to :8000
```

To run it the way it is deployed, as one server: `npm run build` in
`frontend/`, then open http://localhost:8000. Django serves the built app at
`/` and the API under `/api/`.

Tests:

```bash
cd backend && python -m pytest     # 121 tests: risk rules, ranking, sampling, API
cd frontend && npm test            # 16 tests: truck position, timeline, heatmap, forecast fetching
```

## Using the app

1. Enter a start and destination (or pick an example trip), the departure
   time, the load weight and how often to check the weather.
2. **Plan routes** returns three routes, best first, with the reason the top
   one wins and the miles each route spends at each risk level.
3. The map colours every stretch of road by the risk at the time the truck
   gets there. Hover or tap a checkpoint dot for its forecast; click a route
   or its shield to select it. The table lists every checkpoint; clicking a
   row flies the map to it.
4. The timeline under the map scrubs from departure to 48 hours later. The
   heatmap shows the risk across the corridor at that hour (all weather, or
   wind, rain or snow alone), and the truck marker shows where the selected
   route's truck is at that moment. **Play** animates the whole 48 hours.
   The timeline's two strips show the worst weather anywhere in the corridor
   each hour, and the selected route's risk laid out by arrival time.

## Deploy

The repository builds into one Docker image: Node builds the React app, then
a Python image serves it and the API with Gunicorn and WhiteNoise (files
pre-compressed with Brotli and gzip, hashed assets cached for a year).

**Render (free tier):** in the Render dashboard choose **New > Blueprint**,
pick this repository and apply. `render.yaml` sets up the web service,
generates `DJANGO_SECRET_KEY` and uses `/api/health` as the health check.
Render's host name is added to the allowed hosts automatically.

**Any other Docker host** (Fly.io, Railway, a VM):

```bash
docker build -t truck-routing .
docker run -p 8000:8000 -e DJANGO_SECRET_KEY=<random> -e DJANGO_ALLOWED_HOSTS=<your host> truck-routing
```

The image runs with `DJANGO_DEBUG=false` and refuses to start without a
secret key. Other settings are listed in `backend/.env.example`.

Free Render services sleep after 15 minutes without traffic, so the first
request after a pause takes about a minute.

CI (GitHub Actions) runs both test suites, builds the image, starts it and
checks that it serves the app and the API.

## API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/trips` | Step 1: 3 routes, checkpoints with ETAs, heatmap grid; returns the forecast cells and hours to fetch |
| `POST` | `/api/trips/{id}/assess` | Step 2: scores the trip with the forecasts the client fetched; returns the plan and the heatmap |
| `POST` | `/api/plan` | Both steps in one call, with the server fetching the forecasts |
| `GET` | `/api/heatmap/{id}` | Heatmap for a trip from `/api/plan` (server fetches the grid's forecasts) |
| `GET` | `/api/geocode?q=dallas` | Place suggestions (server-side Photon) |
| `GET` | `/api/health` | Health check |

The web app uses `/api/trips` and `assess`; `/api/plan`, `/api/heatmap` and
`/api/geocode` do the same work entirely on the server, for API clients and
for hosts whose outbound requests are not rate limited.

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
The `assess` body is `{"forecasts": [{"lon", "lat", "hourly"}]}`, where
`hourly` is Open-Meteo's own hourly block, passed through unchanged.

## How it works

```
browser   place search for typed text           (Photon)
server    POST /api/trips
            -> 3 distinct routes                 (OSRM + via-point fallback)
            -> checkpoint every N miles, with ETA (from per-segment road speeds)
            -> heatmap grid around the routes
            <- forecast cells and hours needed
browser   forecasts for those cells and hours    (Open-Meteo, 100 per request)
server    POST /api/trips/{id}/assess
            -> weather at each checkpoint's ETA, risk level (brief's thresholds + load rules)
            -> miles per level, ranking, reasons
            -> heatmap levels for hours 0-48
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
  services.py    prepare_trip / assess_trip / corridor_levels use cases
  views.py       thin DRF views

frontend/src/
  lib/           pure helpers, unit-tested
    truck.ts       truck position at any time, checkpoint stretches, timeline ribbon
    heatmap.ts     decoding the heatmap level strings, cell squares
    api.ts         the three-step plan flow, readable error messages
    weather.ts     Open-Meteo requests: batching, caching, waiting out rate limits
    places.ts      Photon place search
  components/
    TripForm.tsx   form, place autocomplete, client-side validation
    RouteList.tsx  recommendation, reasons and route comparison
    MapView.tsx    MapLibre map: risk-coloured routes, checkpoints, heatmap, truck
    Timeline.tsx   0-48 h slider, playback, corridor and route strips
```

**Frontend.** React + TypeScript (Vite), MapLibre GL for the map and TanStack
Query for server state. The basemap is CARTO Positron, which needs no key.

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
  grid has around 300 points. Grid spacing is a multiple of 0.1°, matching the
  weather cache, so heatmap cells and checkpoints share forecasts.
- Levels for all 49 hours are worked out on the server and sent as one
  character per cell per hour, so moving the slider never calls the API.
- The map uploads the grid geometry once. Moving the slider only changes each
  cell's colour through MapLibre feature-state, and only when the whole hour
  changes, so scrubbing and playback stay smooth. The truck marker moves every
  frame by interpolating along the route's timed path.
- The plan and the heatmap arrive in the same response, so the map, the
  route cards and the timeline appear together.

**Interface**
- Times show in the viewer's own time zone; the departure field says which.
- The checkpoint table marks in bold the reading that set each checkpoint's
  level.
- Colours step from green to plum and darken at each level, so the order
  still reads for colour-blind users. Every colour also has a text label.

**Where forecasts are fetched**
- Open-Meteo's free tier allows 600 locations a minute per IP address. A
  free cloud host shares its outbound IP with many other apps, so its quota
  is often used up already (the first deploy got "rate limit reached" on
  every plan), and Photon refuses some cloud IPs outright.
- So the browser fetches place suggestions and forecasts itself, with each
  visitor's own quota, and the server does everything else: routes,
  checkpoints, ETAs, scoring, ranking and the heatmap. The server tells the
  browser exactly which cells and hours to fetch, and reads the replies with
  the same parser it uses for its own requests.
- A plan costs about 200-400 locations: the heatmap grid is kept near 300
  points and only the hours from departure to arrival (or 48 h) are
  requested. If the minute's quota does run out, the app says so, waits for
  the reset and carries on.

**Caching**
- Forecasts are cached per 0.1° cell for an hour, routes for a day and
  place searches for a day. This keeps the app within the free tiers of the
  keyless services.

## Limitations

- OSRM's public server routes for cars. Truck restrictions (low bridges,
  weight limits, hazmat) are not considered; a truck routing API such as
  HERE or TomTom would drop in behind the same `Router` interface.
- Hours-of-service rest breaks are not modelled, so ETAs on trips longer than
  about 11 hours of driving are optimistic.
- When OSRM returns fewer than three routes, the extra routes come from via
  points and can be detours a dispatcher would not pick.
- The public OSRM, Photon and Open-Meteo services are rate limited. Planning
  many new trips within a minute makes the app pause until Open-Meteo's
  quota resets.
