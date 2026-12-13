"""Route options from OSRM.

OSRM's own alternatives are often fewer than three (Los Angeles to Denver
returns one). When that happens we ask for routes forced through a via point
to the left and right of the main route, and keep any that are genuinely
different from the routes we already have and not absurd detours.
"""

from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from django.conf import settings
from django.core.cache import cache

from ..domain.geo import METERS_PER_MILE, LonLat, bearing_rad, haversine_m, offset_point
from ..domain.sampling import RouteLine
from . import ProviderError
from .http import get_json, make_client

log = logging.getLogger(__name__)

WANTED_ROUTES = 3
MAX_OVERLAP = 0.75
"""A new route must have at most this share of its length on existing routes."""
MAX_DETOUR = 1.45
"""A new route may be at most this many times longer than the fastest route."""
ROUTE_CACHE_S = 24 * 3600
VIA_OFFSETS = (0.12, 0.22, 0.35)
"""Via-point distance from the route midpoint, as a share of the trip's length."""


class Router(Protocol):
    def routes(self, origin: LonLat, destination: LonLat) -> list[RouteLine]: ...


def _cells(route: RouteLine, every_m: float = 1000.0, precision: int = 2) -> list[tuple]:
    out = []
    d = 0.0
    while d <= route.distance_m:
        (lon, lat), _ = route.locate(d)
        out.append((round(lon, precision), round(lat, precision)))
        d += every_m
    return out


def _with_neighbours(cells: list[tuple], precision: int = 2) -> set[tuple]:
    step = 10**-precision
    out = set()
    for lon, lat in cells:
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                out.add((round(lon + i * step, precision), round(lat + j * step, precision)))
    return out


def overlap_share(candidate: RouteLine, existing: RouteLine) -> float:
    """Share of candidate's length that runs along existing (about 1 km grain)."""
    cand = _cells(candidate)
    if not cand:
        return 1.0
    near = _with_neighbours(_cells(existing))
    return sum(1 for c in cand if c in near) / len(cand)


class OsrmRouter:
    service = "Routing (OSRM)"

    def __init__(self, base_url: str | None = None, max_speed_mph: float | None = None):
        self.base_url = (base_url or settings.OSRM_BASE_URL).rstrip("/")
        mph = max_speed_mph if max_speed_mph is not None else settings.TRUCK_MAX_SPEED_MPH
        self.max_speed_mps = mph * METERS_PER_MILE / 3600 if mph else None

    def _request(self, waypoints: list[LonLat], alternatives: bool) -> list[RouteLine]:
        coords = ";".join(f"{lon:.6f},{lat:.6f}" for lon, lat in waypoints)
        params = {
            "overview": "full",
            "geometries": "geojson",
            "annotations": "duration",
            "steps": "false",
        }
        if alternatives:
            params["alternatives"] = str(WANTED_ROUTES)
        with make_client(timeout=30.0) as client:
            data = get_json(client, self.service, f"{self.base_url}/route/v1/driving/{coords}", params)
        if data.get("code") != "Ok":
            if data.get("code") == "NoRoute":
                return []
            raise ProviderError(self.service, data.get("message") or data.get("code", "error"))
        lines = []
        for route in data.get("routes", []):
            points = [tuple(p) for p in route["geometry"]["coordinates"]]
            durations = [d for leg in route["legs"] for d in leg["annotation"]["duration"]]
            if len(durations) != len(points) - 1:
                # Should not happen with overview=full; fall back to even spread.
                total = route["duration"]
                durations = [total / (len(points) - 1)] * (len(points) - 1)
            lines.append(RouteLine.from_segments(points, durations, self.max_speed_mps))
        return lines

    @staticmethod
    def _via_rounds(main: RouteLine, origin: LonLat, destination: LonLat) -> list[list[list[LonLat]]]:
        """Waypoint lists in rounds: one via point left and right per offset."""
        trip_m = haversine_m(origin, destination)
        mid, _ = main.locate(main.distance_m / 2)
        heading = bearing_rad(origin, destination)
        rounds = []
        for share in VIA_OFFSETS:
            pair = []
            for side in (1, -1):
                via = offset_point(mid, heading + side * math.pi / 2, trip_m * share)
                pair.append([origin, via, destination])
            rounds.append(pair)
        return rounds

    def routes(self, origin: LonLat, destination: LonLat) -> list[RouteLine]:
        """Up to three distinct routes, fastest first. Cached for a day:
        road geometry does not change with the weather."""
        key = "route1:{:.4f},{:.4f}:{:.4f},{:.4f}:{}".format(
            *origin, *destination, self.max_speed_mps
        )
        cached = cache.get(key)
        if cached is not None:
            return cached
        result = self._find_routes(origin, destination)
        cache.set(key, result, ROUTE_CACHE_S)
        return result

    def _find_routes(self, origin: LonLat, destination: LonLat) -> list[RouteLine]:
        found = self._request([origin, destination], alternatives=True)
        if not found:
            raise ProviderError(self.service, "no drivable route between these places")
        fastest = min(found, key=lambda r: r.duration_s)
        kept: list[RouteLine] = []
        for route in sorted(found, key=lambda r: r.duration_s):
            self._keep_if_distinct(route, kept, fastest)
        if len(kept) >= WANTED_ROUTES:
            return kept[:WANTED_ROUTES]

        # Not enough alternatives: try via points left and right of the route,
        # nearest offset first, stopping as soon as we have three.
        with ThreadPoolExecutor(max_workers=2) as pool:
            for attempts in self._via_rounds(fastest, origin, destination):
                for lines in pool.map(self._safe_request, attempts):
                    for route in lines:
                        self._keep_if_distinct(route, kept, fastest)
                        if len(kept) >= WANTED_ROUTES:
                            return kept
        log.info("only %s distinct routes found", len(kept))
        return kept

    def _safe_request(self, waypoints: list[LonLat]) -> list[RouteLine]:
        try:
            return self._request(waypoints, alternatives=False)
        except ProviderError as exc:
            log.warning("via route failed: %s", exc)
            return []

    @staticmethod
    def _keep_if_distinct(route: RouteLine, kept: list[RouteLine], fastest: RouteLine) -> None:
        if kept and route.distance_m > fastest.distance_m * MAX_DETOUR:
            return
        if any(overlap_share(route, other) > MAX_OVERLAP for other in kept):
            return
        kept.append(route)
