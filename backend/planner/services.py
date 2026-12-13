"""Use cases: plan a trip, and build the corridor heatmap for a plan.

Planning is split in two so forecasts can come from either side:

1. prepare_trip: routes, checkpoints with ETAs and the heatmap corridor.
   Needs only the router.
2. assess_trip: scores every checkpoint against forecasts and ranks the
   routes; corridor_levels does the same for the heatmap grid.

The web app runs step 1 on the server, fetches the forecasts in the browser
(each visitor has their own Open-Meteo quota, which a shared cloud IP does
not) and sends them back for step 2. plan_trip runs both steps on the server
with a WeatherSource, for API clients and tests.

Providers are passed in, so tests can use fakes.
"""

from __future__ import annotations

import bisect
import uuid
from dataclasses import dataclass
import math
from datetime import datetime, timezone

from django.core.cache import cache

from .domain.corridor import corridor_cells
from .domain.geo import METERS_PER_MILE, LonLat, simplify_indices
from .domain.recommend import Candidate, Segment, recommend, summarize
from .domain.risk import LEVEL_LABELS, Assessment, Level, assess
from .domain.forecast import HourlySeries
from .domain.sampling import Checkpoint, RouteLine, sample_checkpoints
from .providers.geocoding import Place
from .providers.routing import Router
from .providers.weather import FORECAST_REQUEST, WeatherSource, snap

ROUTE_IDS = "ABC"
DISPLAY_TOLERANCE_DEG = 0.0008  # ~90 m: invisible at trip zoom, ~10x fewer points
HEATMAP_HOURS = 48
HOUR_S = 3600
TRIP_TTL_S = 2 * 3600
TRIP_CACHE_PREFIX = "trip2"
MISSING = "-"
# Open-Meteo bills each location as one call (600 per minute per IP on the
# free tier), so the heatmap grid is kept to a few hundred points.
CORRIDOR_TARGET_CELLS = 300


@dataclass(frozen=True)
class PlanRequest:
    origin: Place
    destination: Place
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int


@dataclass
class Trip:
    """Everything about a planned trip except the weather."""

    id: str
    request: PlanRequest
    routes: list[RouteLine]  # fastest first; labelled A, B, C
    checkpoints: list[list[Checkpoint]]
    cells: list[LonLat]  # heatmap grid points
    step_deg: float
    display: list[list[int]]  # per route: indices of the points kept for drawing

    @property
    def departure_epoch(self) -> float:
        return self.request.departure.timestamp()

    def checkpoint_points(self) -> list[LonLat]:
        return [cp.point for cps in self.checkpoints for cp in cps]

    def weather_cells(self) -> list[LonLat]:
        """Every 0.1-degree cell that needs a forecast: checkpoints and grid."""
        return sorted({snap(p) for p in [*self.checkpoint_points(), *self.cells]})

    def forecast_window(self) -> tuple[float, float]:
        """First and last hour (epoch) the forecasts must cover: an hour
        before departure to an hour after the later of the slowest arrival
        and the end of the 48-hour heatmap."""
        start = math.floor(self.departure_epoch / HOUR_S) * HOUR_S - HOUR_S
        longest = max((r.duration_s for r in self.routes), default=0.0)
        end_s = self.departure_epoch + max(longest, HEATMAP_HOURS * HOUR_S)
        end = math.ceil(end_s / HOUR_S) * HOUR_S + HOUR_S
        return start, end


def iso(epoch: float) -> str:
    stamp = datetime.fromtimestamp(round(epoch), tz=timezone.utc)
    return stamp.isoformat().replace("+00:00", "Z")


def _miles(meters: float, digits: int = 1) -> float:
    return round(meters / METERS_PER_MILE, digits)


def _level_json(level: Level | None) -> dict:
    if level is None:
        return {"level": None, "level_label": "No forecast"}
    return {"level": int(level), "level_label": LEVEL_LABELS[level]}


def _checkpoint_json(cp: Checkpoint, eta: float, weather, assessment: Assessment | None) -> dict:
    data = {
        "index": cp.index,
        "mile": _miles(cp.distance_m),
        "lon": round(cp.point[0], 5),
        "lat": round(cp.point[1], 5),
        "eta": iso(eta),
        "elapsed_s": round(cp.elapsed_s),
        "covers_mi": _miles(cp.covers_m),
        "weather": None,
        "levels": None,
        "drivers": [],
    }
    if weather is not None and assessment is not None:
        data["weather"] = {
            "wind_mph": round(weather.wind_mph, 1),
            "gust_mph": round(weather.gust_mph, 1),
            "rain_in_hr": round(weather.rain_in_hr, 3),
            "snow_in_hr": round(weather.snow_in_hr, 3),
        }
        data["levels"] = {
            "wind": int(assessment.wind),
            "rain": int(assessment.rain),
            "snow": int(assessment.snow),
        }
        data["drivers"] = list(assessment.drivers)
    data.update(_level_json(assessment.level if assessment else None))
    return data


def _display_path(route: RouteLine, keep: list[int]) -> list[list[float]]:
    """Simplified line for drawing: [lon, lat, mile, elapsed_s] per point.

    The frontend also uses mile/elapsed to place the truck at a given time."""
    return [
        [
            round(route.points[i][0], 5),
            round(route.points[i][1], 5),
            _miles(route.cum_dist_m[i], 2),
            round(route.cum_time_s[i]),
        ]
        for i in keep
    ]


def _colored_segments(
    route: RouteLine, keep: list[int], checkpoints: list[Checkpoint], levels: list[Level | None]
):
    """Route split into runs of equal risk level, for drawing colored lines.

    Each run is the simplified line between its exact start and end points."""
    runs: list[tuple[Level | None, float, float]] = []
    for cp, level in zip(checkpoints, levels):
        if runs and runs[-1][0] == level:
            runs[-1] = (level, runs[-1][1], cp.covers_to_m)
        else:
            runs.append((level, cp.covers_from_m, cp.covers_to_m))
    out = []
    for level, start, end in runs:
        (start_pt, _), (end_pt, _) = route.locate(start), route.locate(end)
        lo = bisect.bisect_right(keep, bisect.bisect_right(route.cum_dist_m, start) - 1)
        hi = bisect.bisect_left(keep, bisect.bisect_left(route.cum_dist_m, end))
        points = [start_pt, *(route.points[i] for i in keep[lo:hi]), end_pt]
        out.append(
            {
                "level": None if level is None else int(level),
                "from_mi": _miles(start),
                "to_mi": _miles(end),
                "path": [[round(lon, 5), round(lat, 5)] for lon, lat in points],
            }
        )
    return out


def prepare_trip(req: PlanRequest, router: Router) -> Trip:
    """Routes, checkpoints and heatmap grid; stored for the scoring step."""
    origin: LonLat = (req.origin.lon, req.origin.lat)
    destination: LonLat = (req.destination.lon, req.destination.lat)
    interval_m = req.interval_mi * METERS_PER_MILE
    routes = sorted(router.routes(origin, destination), key=lambda r: r.duration_s)
    cells, step = corridor_cells(routes, target_cells=CORRIDOR_TARGET_CELLS)
    trip = Trip(
        id=uuid.uuid4().hex,
        request=req,
        routes=routes,
        checkpoints=[sample_checkpoints(route, interval_m) for route in routes],
        cells=cells,
        step_deg=step,
        display=[simplify_indices(route.points, DISPLAY_TOLERANCE_DEG) for route in routes],
    )
    cache.set(f"{TRIP_CACHE_PREFIX}:{trip.id}", trip, timeout=TRIP_TTL_S)
    return trip


class TripNotFound(Exception):
    pass


def load_trip(trip_id: str) -> Trip:
    trip = cache.get(f"{TRIP_CACHE_PREFIX}:{trip_id}")
    if trip is None:
        raise TripNotFound(trip_id)
    return trip


def _wx_hour(epoch: float) -> str:
    """Open-Meteo's start_hour/end_hour format (GMT)."""
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")


def weather_request(trip: Trip) -> dict:
    """What the browser must fetch from Open-Meteo for this trip."""
    start, end = trip.forecast_window()
    return {
        "points": [[lon, lat] for lon, lat in trip.weather_cells()],
        "params": {**FORECAST_REQUEST, "start_hour": _wx_hour(start), "end_hour": _wx_hour(end)},
    }


Forecasts = dict[LonLat, HourlySeries]


def assess_trip(trip: Trip, forecasts: Forecasts) -> dict:
    """Score every checkpoint at its ETA, summarise and rank the routes.

    A checkpoint whose cell has no forecast counts as unassessed miles."""
    req = trip.request
    departure_epoch = trip.departure_epoch

    routes_json = []
    candidates = []
    for route_id, route, checkpoints, keep in zip(ROUTE_IDS, trip.routes, trip.checkpoints, trip.display):
        cp_json, levels, segments = [], [], []
        for cp in checkpoints:
            eta = departure_epoch + cp.elapsed_s
            series = forecasts.get(snap(cp.point))
            wx = series.at(eta) if series else None
            assessment = assess(wx, req.load_lb) if wx else None
            level = assessment.level if assessment else None
            levels.append(level)
            segments.append(Segment(miles=cp.covers_m / METERS_PER_MILE, level=level))
            cp_json.append(_checkpoint_json(cp, eta, wx, assessment))
        summary = summarize(segments)
        candidates.append(Candidate(route_id=route_id, summary=summary, duration_s=route.duration_s))
        routes_json.append(
            {
                "id": route_id,
                "distance_mi": _miles(route.distance_m),
                "duration_s": round(route.duration_s),
                "arrival": iso(departure_epoch + route.duration_s),
                "summary": {
                    "miles_by_level": {
                        LEVEL_LABELS[lvl]: round(m, 1) for lvl, m in summary.miles_by_level.items()
                    },
                    "unassessed_miles": round(summary.unassessed_miles, 1),
                    "avg_risk": round(summary.avg_risk, 2),
                    **{
                        f"max_{k}": v for k, v in _level_json(summary.max_level).items()
                    },
                },
                "checkpoints": cp_json,
                "segments": _colored_segments(route, keep, checkpoints, levels),
                "path": _display_path(route, keep),
            }
        )

    rec = recommend(candidates)
    rank = {route_id: i + 1 for i, route_id in enumerate(rec.ranking)}
    for r in routes_json:
        r["rank"] = rank[r["id"]]
        r["recommended"] = r["id"] == rec.route_id

    return {
        "plan": {
            "origin": {"label": req.origin.label, "lon": req.origin.lon, "lat": req.origin.lat},
            "destination": {
                "label": req.destination.label,
                "lon": req.destination.lon,
                "lat": req.destination.lat,
            },
            "departure_at": iso(departure_epoch),
            "load_lb": req.load_lb,
            "interval_mi": req.interval_mi,
        },
        "routes": routes_json,
        "recommendation": {
            "route_id": rec.route_id,
            "ranking": rec.ranking,
            "reasons": rec.reasons,
            "warning": rec.warning,
        },
        "corridor": {"id": trip.id, "cells": len(trip.cells), "step_deg": trip.step_deg},
        "levels": [{"level": int(lvl), "label": LEVEL_LABELS[lvl]} for lvl in Level],
    }


def corridor_levels(trip: Trip, forecasts: Forecasts) -> dict:
    """Risk level of every corridor cell for each hour 0..48 after departure.

    Levels are sent as one character per cell per hour ('0'-'4', '-' when no
    forecast) in hour-major order, so the slider only re-indexes a string."""
    departure_epoch = trip.departure_epoch
    hours = list(range(HEATMAP_HOURS + 1))
    overall, wind, rain, snow = [], [], [], []
    for h in hours:
        t = departure_epoch + h * HOUR_S
        for cell in trip.cells:
            series = forecasts.get(snap(cell))
            wx = series.at(t) if series else None
            if wx is None:
                for arr in (overall, wind, rain, snow):
                    arr.append(MISSING)
                continue
            a = assess(wx, trip.request.load_lb)
            overall.append(str(int(a.level)))
            wind.append(str(int(a.wind)))
            rain.append(str(int(a.rain)))
            snow.append(str(int(a.snow)))

    return {
        "corridor_id": trip.id,
        "step_deg": trip.step_deg,
        "departure_at": iso(departure_epoch),
        "hours": [iso(departure_epoch + h * HOUR_S) for h in hours],
        "cells": [[c[0], c[1]] for c in trip.cells],
        "levels": {
            "overall": "".join(overall),
            "wind": "".join(wind),
            "rain": "".join(rain),
            "snow": "".join(snow),
        },
    }


def plan_trip(req: PlanRequest, router: Router, weather: WeatherSource) -> dict:
    """Both steps on the server (server fetches the checkpoint forecasts)."""
    trip = prepare_trip(req, router)
    return assess_trip(trip, weather.series_for(trip.checkpoint_points()))


def corridor_heatmap(trip_id: str, weather: WeatherSource) -> dict:
    """Heatmap for a trip planned with plan_trip (server fetches the grid)."""
    trip = load_trip(trip_id)
    return corridor_levels(trip, weather.series_for(trip.cells))
