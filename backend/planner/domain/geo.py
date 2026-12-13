"""Small geometry helpers. Coordinates are (lon, lat) tuples, as in GeoJSON."""

from __future__ import annotations

import math
from typing import Sequence

EARTH_RADIUS_M = 6_371_008.8
METERS_PER_MILE = 1609.344

LonLat = tuple[float, float]


def haversine_m(a: LonLat, b: LonLat) -> float:
    """Great-circle distance in meters between two (lon, lat) points."""
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def cumulative_distances_m(points: Sequence[LonLat]) -> list[float]:
    """Distance from the first point to each point, following the line."""
    out = [0.0]
    for prev, cur in zip(points, points[1:]):
        out.append(out[-1] + haversine_m(prev, cur))
    return out


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_point(a: LonLat, b: LonLat, t: float) -> LonLat:
    return (lerp(a[0], b[0], t), lerp(a[1], b[1], t))


def _perpendicular_distance_deg(p: LonLat, a: LonLat, b: LonLat) -> float:
    """Distance from p to segment ab in a locally scaled degree space."""
    scale = math.cos(math.radians((a[1] + b[1]) / 2))
    px, py = p[0] * scale, p[1]
    ax, ay = a[0] * scale, a[1]
    bx, by = b[0] * scale, b[1]
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def simplify_indices(points: Sequence[LonLat], tolerance_deg: float) -> list[int]:
    """Ramer-Douglas-Peucker; returns the indices of the points to keep.

    Iterative (no recursion limit problems on long routes). The inner loop is
    _perpendicular_distance_deg inlined, with the per-segment terms hoisted:
    this runs over every point of every route on each plan."""
    n = len(points)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    hypot = math.hypot
    while stack:
        start, end = stack.pop()
        if end - start < 2:
            continue
        a, b = points[start], points[end]
        scale = math.cos(math.radians((a[1] + b[1]) / 2))
        ax, ay = a[0] * scale, a[1]
        dx, dy = b[0] * scale - ax, b[1] - ay
        denom = dx * dx + dy * dy
        max_dist, index = 0.0, -1
        for i in range(start + 1, end):
            p = points[i]
            px, py = p[0] * scale - ax, p[1] - ay
            if denom == 0:
                d = hypot(px, py)
            else:
                t = (px * dx + py * dy) / denom
                t = 0.0 if t < 0 else 1.0 if t > 1 else t
                d = hypot(px - t * dx, py - t * dy)
            if d > max_dist:
                max_dist, index = d, i
        if index != -1 and max_dist > tolerance_deg:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [i for i, k in enumerate(keep) if k]


def offset_point(origin: LonLat, bearing_rad: float, distance_m: float) -> LonLat:
    """Point reached by travelling distance_m from origin along a bearing."""
    lon1, lat1 = map(math.radians, origin)
    d = distance_m / EARTH_RADIUS_M
    lat2 = math.asin(
        math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(bearing_rad)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing_rad) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    return (math.degrees(lon2), math.degrees(lat2))


def bearing_rad(a: LonLat, b: LonLat) -> float:
    """Initial bearing from a to b, radians clockwise from north."""
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlon = lon2 - lon1
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.atan2(x, y)
