"""Use cases: plan a trip, and build the corridor heatmap for a plan.

This module wires the pure domain logic to the providers and shapes the JSON
the frontend reads. Providers are passed in, so tests can use fakes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from django.core.cache import cache

from .domain.corridor import corridor_cells
from .domain.geo import METERS_PER_MILE, LonLat, simplify_indices
from .domain.recommend import Candidate, Segment, recommend, summarize
from .domain.risk import LEVEL_LABELS, Assessment, Level, assess
from .domain.sampling import Checkpoint, RouteLine, sample_checkpoints
from .providers.geocoding import Place
from .providers.routing import Router
from .providers.weather import WeatherSource, snap

ROUTE_IDS = "ABC"
DISPLAY_TOLERANCE_DEG = 0.0008  # ~90 m: invisible at trip zoom, ~10x fewer points
HEATMAP_HOURS = 48
CORRIDOR_TTL_S = 2 * 3600
CORRIDOR_CACHE_PREFIX = "corridor1"
MISSING = "-"


@dataclass(frozen=True)
class PlanRequest:
    origin: Place
    destination: Place
    departure: datetime  # timezone-aware
    load_lb: float
    interval_mi: int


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


def _display_path(route: RouteLine) -> list[list[float]]:
    """Simplified line for drawing: [lon, lat, mile, elapsed_s] per point.

    The frontend also uses mile/elapsed to place the truck at a given time."""
    keep = simplify_indices(route.points, DISPLAY_TOLERANCE_DEG)
    return [
        [
            round(route.points[i][0], 5),
            round(route.points[i][1], 5),
            _miles(route.cum_dist_m[i], 2),
            round(route.cum_time_s[i]),
        ]
        for i in keep
    ]


def _colored_segments(route: RouteLine, checkpoints: list[Checkpoint], levels: list[Level | None]):
    """Route split into runs of equal risk level, for drawing colored lines."""
    runs: list[tuple[Level | None, float, float]] = []
    for cp, level in zip(checkpoints, levels):
        if runs and runs[-1][0] == level:
            runs[-1] = (level, runs[-1][1], cp.covers_to_m)
        else:
            runs.append((level, cp.covers_from_m, cp.covers_to_m))
    out = []
    for level, start, end in runs:
        points = route.slice(start, end)
        keep = simplify_indices(points, DISPLAY_TOLERANCE_DEG)
        out.append(
            {
                "level": None if level is None else int(level),
                "from_mi": _miles(start),
                "to_mi": _miles(end),
                "path": [[round(points[i][0], 5), round(points[i][1], 5)] for i in keep],
            }
        )
    return out


def plan_trip(req: PlanRequest, router: Router, weather: WeatherSource) -> dict:
    origin: LonLat = (req.origin.lon, req.origin.lat)
    destination: LonLat = (req.destination.lon, req.destination.lat)
    departure_epoch = req.departure.timestamp()
    interval_m = req.interval_mi * METERS_PER_MILE

    routes = sorted(router.routes(origin, destination), key=lambda r: r.duration_s)
    sampled = [(route, sample_checkpoints(route, interval_m)) for route in routes]
    forecasts = weather.series_for(cp.point for _, cps in sampled for cp in cps)

    routes_json = []
    candidates = []
    for route_id, (route, checkpoints) in zip(ROUTE_IDS, sampled):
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
                "segments": _colored_segments(route, checkpoints, levels),
                "path": _display_path(route),
            }
        )

    rec = recommend(candidates)
    rank = {route_id: i + 1 for i, route_id in enumerate(rec.ranking)}
    for r in routes_json:
        r["rank"] = rank[r["id"]]
        r["recommended"] = r["id"] == rec.route_id

    cells, step = corridor_cells(routes)
    corridor_id = uuid.uuid4().hex
    cache.set(
        f"{CORRIDOR_CACHE_PREFIX}:{corridor_id}",
        {
            "cells": cells,
            "step": step,
            "departure_epoch": departure_epoch,
            "load_lb": req.load_lb,
        },
        timeout=CORRIDOR_TTL_S,
    )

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
        "corridor": {"id": corridor_id, "cells": len(cells), "step_deg": step},
        "levels": [{"level": int(lvl), "label": LEVEL_LABELS[lvl]} for lvl in Level],
    }


class CorridorNotFound(Exception):
    pass


def corridor_heatmap(corridor_id: str, weather: WeatherSource) -> dict:
    """Risk level of every corridor cell for each hour 0..48 after departure.

    Levels are sent as one character per cell per hour ('0'-'4', '-' when no
    forecast) in hour-major order, so the slider only re-indexes a string."""
    stored = cache.get(f"{CORRIDOR_CACHE_PREFIX}:{corridor_id}")
    if stored is None:
        raise CorridorNotFound(corridor_id)
    cells: list[LonLat] = [tuple(c) for c in stored["cells"]]
    departure_epoch: float = stored["departure_epoch"]
    load_lb: float = stored["load_lb"]
    forecasts = weather.series_for(cells)

    hours = list(range(HEATMAP_HOURS + 1))
    overall, wind, rain, snow = [], [], [], []
    for h in hours:
        t = departure_epoch + h * 3600
        for cell in cells:
            series = forecasts.get(snap(cell))
            wx = series.at(t) if series else None
            if wx is None:
                for arr in (overall, wind, rain, snow):
                    arr.append(MISSING)
                continue
            a = assess(wx, load_lb)
            overall.append(str(int(a.level)))
            wind.append(str(int(a.wind)))
            rain.append(str(int(a.rain)))
            snow.append(str(int(a.snow)))

    return {
        "corridor_id": corridor_id,
        "step_deg": stored["step"],
        "departure_at": iso(departure_epoch),
        "hours": [iso(departure_epoch + h * 3600) for h in hours],
        "cells": [[c[0], c[1]] for c in cells],
        "levels": {
            "overall": "".join(overall),
            "wind": "".join(wind),
            "rain": "".join(rain),
            "snow": "".join(snow),
        },
    }
