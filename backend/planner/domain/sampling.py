"""Turning a route line into weather checkpoints with arrival times."""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import Sequence

from .geo import LonLat, cumulative_distances_m, lerp, lerp_point


@dataclass(frozen=True)
class RouteLine:
    """A drivable route: its points plus cumulative distance and time at each.

    cum_time_s comes from the router's per-segment durations, so ETAs follow
    real road speeds (slow in cities, fast on interstates) instead of being
    spread evenly over the distance."""

    points: list[LonLat]
    cum_dist_m: list[float]
    cum_time_s: list[float]

    def __post_init__(self) -> None:
        if not (len(self.points) == len(self.cum_dist_m) == len(self.cum_time_s)):
            raise ValueError("points, cum_dist_m and cum_time_s must be the same length")
        if len(self.points) < 2:
            raise ValueError("a route needs at least two points")

    @property
    def distance_m(self) -> float:
        return self.cum_dist_m[-1]

    @property
    def duration_s(self) -> float:
        return self.cum_time_s[-1]

    @classmethod
    def from_segments(
        cls,
        points: Sequence[LonLat],
        segment_durations_s: Sequence[float],
        max_speed_mps: float | None = None,
    ) -> "RouteLine":
        """Build from points and the duration of each segment between them.

        When max_speed_mps is given, no segment is driven faster than it.
        Car routers assume car speeds; capping models a governed truck."""
        if len(segment_durations_s) != len(points) - 1:
            raise ValueError("need one duration per segment")
        cum_dist = cumulative_distances_m(points)
        cum_time = [0.0]
        for i, duration in enumerate(segment_durations_s):
            seg_len = cum_dist[i + 1] - cum_dist[i]
            if max_speed_mps:
                duration = max(duration, seg_len / max_speed_mps)
            cum_time.append(cum_time[-1] + duration)
        return cls(points=list(points), cum_dist_m=cum_dist, cum_time_s=cum_time)

    def locate(self, distance_m: float) -> tuple[LonLat, float]:
        """Point and elapsed seconds at a distance along the route."""
        d = min(max(distance_m, 0.0), self.distance_m)
        i = bisect.bisect_right(self.cum_dist_m, d) - 1
        i = min(max(i, 0), len(self.points) - 2)
        seg = self.cum_dist_m[i + 1] - self.cum_dist_m[i]
        t = 0.0 if seg == 0 else (d - self.cum_dist_m[i]) / seg
        point = lerp_point(self.points[i], self.points[i + 1], t)
        elapsed = lerp(self.cum_time_s[i], self.cum_time_s[i + 1], t)
        return point, elapsed

    def slice(self, from_m: float, to_m: float) -> list[LonLat]:
        """The part of the line between two distances, with exact end points."""
        start, _ = self.locate(from_m)
        end, _ = self.locate(to_m)
        lo = bisect.bisect_right(self.cum_dist_m, from_m)
        hi = bisect.bisect_left(self.cum_dist_m, to_m)
        return [start, *self.points[lo:hi], end]


@dataclass(frozen=True)
class Checkpoint:
    index: int
    distance_m: float
    point: LonLat
    elapsed_s: float
    covers_from_m: float
    covers_to_m: float
    """Each checkpoint stands for the stretch of road around it: halfway back
    to the previous checkpoint and halfway on to the next one."""

    @property
    def covers_m(self) -> float:
        return self.covers_to_m - self.covers_from_m


def checkpoint_distances(total_m: float, interval_m: float) -> list[float]:
    """0, interval, 2*interval ... and always the destination itself."""
    if interval_m <= 0:
        raise ValueError("interval must be positive")
    distances = []
    d = 0.0
    while d < total_m:
        distances.append(d)
        d += interval_m
    # Drop a sample that would sit almost on top of the destination.
    if len(distances) > 1 and total_m - distances[-1] < interval_m * 0.25:
        distances.pop()
    distances.append(total_m)
    return distances


def sample_checkpoints(route: RouteLine, interval_m: float) -> list[Checkpoint]:
    distances = checkpoint_distances(route.distance_m, interval_m)
    checkpoints = []
    for i, d in enumerate(distances):
        point, elapsed = route.locate(d)
        covers_from = 0.0 if i == 0 else (distances[i - 1] + d) / 2
        covers_to = route.distance_m if i == len(distances) - 1 else (d + distances[i + 1]) / 2
        checkpoints.append(
            Checkpoint(
                index=i,
                distance_m=d,
                point=point,
                elapsed_s=elapsed,
                covers_from_m=covers_from,
                covers_to_m=covers_to,
            )
        )
    return checkpoints
