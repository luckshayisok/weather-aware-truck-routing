"""The grid of points along the trip corridor that feeds the weather heatmap."""

from __future__ import annotations

import math
from typing import Iterable

from .geo import LonLat, haversine_m
from .sampling import RouteLine

KM_PER_DEG_LAT = 111.32
GRID_QUANTUM_DEG = 0.1
"""Grid steps are multiples of 0.1 degrees so heatmap cells line up with the
0.1-degree weather cache keys used for route checkpoints (shared cache hits)."""


def choose_step_deg(total_route_km: float, radius_km: float, target_cells: int) -> float:
    """Grid spacing that keeps the corridor near target_cells points."""
    area_km2 = max(total_route_km, 1.0) * 2 * radius_km + math.pi * radius_km**2
    step_km = math.sqrt(area_km2 / max(target_cells, 1))
    step_deg = step_km / KM_PER_DEG_LAT
    step = max(GRID_QUANTUM_DEG, math.ceil(step_deg / GRID_QUANTUM_DEG) * GRID_QUANTUM_DEG)
    return round(step, 1)


def _snap(value: float, step: float) -> float:
    return round(round(value / step) * step, 4)


def corridor_cells(
    routes: Iterable[RouteLine],
    radius_km: float = 40.0,
    target_cells: int = 450,
) -> tuple[list[LonLat], float]:
    """Grid points within radius_km of any route, and the grid step used.

    Works by walking each route and marking the nearby grid cells, which is
    much faster than testing every cell of the bounding box against every
    route point."""
    routes = list(routes)
    total_km = sum(r.distance_m for r in routes) / 1000
    step = choose_step_deg(total_km, radius_km, target_cells)
    radius_m = radius_km * 1000
    sample_every_m = step * KM_PER_DEG_LAT * 1000 / 2

    cells: set[LonLat] = set()
    for route in routes:
        d = 0.0
        while True:
            (lon, lat), _ = route.locate(d)
            lat_reach = math.ceil(radius_km / (step * KM_PER_DEG_LAT))
            cos_lat = max(math.cos(math.radians(lat)), 0.05)
            lon_reach = math.ceil(radius_km / (step * KM_PER_DEG_LAT * cos_lat))
            base_lon, base_lat = _snap(lon, step), _snap(lat, step)
            for i in range(-lon_reach, lon_reach + 1):
                for j in range(-lat_reach, lat_reach + 1):
                    cell = (_snap(base_lon + i * step, step), _snap(base_lat + j * step, step))
                    if cell in cells:
                        continue
                    if haversine_m(cell, (lon, lat)) <= radius_m:
                        cells.add(cell)
            if d >= route.distance_m:
                break
            d = min(d + sample_every_m, route.distance_m)
    return sorted(cells, key=lambda c: (c[1], c[0])), step
