"""Summarising a route's risk and choosing the best route.

Ranking follows the brief's order of preference:
  1. fewest Severe miles, 2. fewest High miles, 3. lowest average risk,
  4. shortest travel time.
The brief does not mention No Travel miles. They are clearly worse than
Severe, so they are compared first of all. Average risk differences smaller
than AVG_RISK_TIE count as a tie, so that travel time can decide.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .geo import METERS_PER_MILE
from .risk import Level


@dataclass(frozen=True)
class Segment:
    """A stretch of route and the risk level assessed for it.

    level is None when no forecast was available (e.g. beyond the horizon)."""

    miles: float
    level: Level | None


@dataclass(frozen=True)
class RiskSummary:
    miles_by_level: dict[Level, float]
    unassessed_miles: float
    avg_risk: float
    """Mile-weighted mean level (0 = Low ... 4 = No Travel) of assessed miles."""
    max_level: Level | None

    @property
    def no_travel_miles(self) -> float:
        return self.miles_by_level[Level.NO_TRAVEL]

    @property
    def severe_miles(self) -> float:
        return self.miles_by_level[Level.SEVERE]

    @property
    def high_miles(self) -> float:
        return self.miles_by_level[Level.HIGH]


def summarize(segments: Iterable[Segment]) -> RiskSummary:
    miles = {level: 0.0 for level in Level}
    unassessed = 0.0
    weighted = 0.0
    max_level: Level | None = None
    for seg in segments:
        if seg.level is None:
            unassessed += seg.miles
            continue
        miles[seg.level] += seg.miles
        weighted += seg.level * seg.miles
        max_level = seg.level if max_level is None else max(max_level, seg.level)
    assessed = sum(miles.values())
    avg = weighted / assessed if assessed > 0 else 0.0
    return RiskSummary(
        miles_by_level=miles, unassessed_miles=unassessed, avg_risk=avg, max_level=max_level
    )


def meters_to_miles(meters: float) -> float:
    return meters / METERS_PER_MILE


@dataclass(frozen=True)
class Candidate:
    route_id: str
    summary: RiskSummary
    duration_s: float


AVG_RISK_TIE = 0.10
"""Average risks closer than this count as equal, so travel time decides.

0.10 is the same as 10% of the route being one level worse. Without it a
route 7 hours longer won on Los Angeles to Denver because its average risk
was 0.02 instead of 0.05 (25 fewer Moderate miles), which no driver would
call a real difference."""


def _pick_best(pool: list[Candidate]) -> Candidate:
    """Apply the preference order as successive filters.

    Miles at each level must match exactly to tie (they are already whole
    checkpoint stretches); average risk ties within AVG_RISK_TIE."""
    for metric in (
        lambda c: round(c.summary.no_travel_miles, 1),
        lambda c: round(c.summary.severe_miles, 1),
        lambda c: round(c.summary.high_miles, 1),
    ):
        lowest = min(metric(c) for c in pool)
        pool = [c for c in pool if metric(c) == lowest]
    lowest_avg = min(c.summary.avg_risk for c in pool)
    pool = [c for c in pool if c.summary.avg_risk - lowest_avg < AVG_RISK_TIE - 1e-9]
    return min(pool, key=lambda c: (c.duration_s, c.summary.avg_risk))


def rank(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Best first: pick the best, then the best of the rest, and so on."""
    remaining = list(candidates)
    ordered = []
    while remaining:
        best = _pick_best(remaining)
        ordered.append(best)
        remaining.remove(best)
    return ordered


@dataclass(frozen=True)
class Recommendation:
    route_id: str
    ranking: list[str]
    reasons: list[str] = field(default_factory=list)
    warning: str | None = None


def _fmt_minutes(seconds: float) -> str:
    minutes = round(abs(seconds) / 60)
    if minutes >= 60:
        return f"{minutes // 60} h {minutes % 60:02d} min"
    return f"{minutes} min"


def _compare(best: Candidate, other: Candidate) -> str:
    """One line saying why best beat other, naming the deciding criterion."""
    b, o = best.summary, other.summary
    time_note = ""
    delta = best.duration_s - other.duration_s
    if abs(delta) >= 60:
        time_note = f", {_fmt_minutes(delta)} {'longer' if delta > 0 else 'shorter'}"
    checks = (
        ("No Travel miles", b.no_travel_miles, o.no_travel_miles),
        ("Severe miles", b.severe_miles, o.severe_miles),
        ("High miles", b.high_miles, o.high_miles),
    )
    for label, bv, ov in checks:
        if round(bv, 1) != round(ov, 1):
            return (
                f"vs Route {other.route_id}: {bv:.0f} {label} instead of {ov:.0f}{time_note}"
            )
    if o.avg_risk - b.avg_risk >= AVG_RISK_TIE - 1e-9:
        return (
            f"vs Route {other.route_id}: lower average risk ({b.avg_risk:.2f} vs "
            f"{o.avg_risk:.2f}){time_note}"
        )
    if delta < 0:
        return f"vs Route {other.route_id}: similar weather risk, {_fmt_minutes(delta)} faster"
    return f"vs Route {other.route_id}: similar weather risk and travel time"


def recommend(candidates: Sequence[Candidate]) -> Recommendation:
    if not candidates:
        raise ValueError("no routes to choose from")
    ordered = rank(candidates)
    best = ordered[0]
    reasons = [_compare(best, other) for other in ordered[1:]]
    warning = None
    if all(c.summary.no_travel_miles > 0 for c in candidates):
        warning = (
            "Every route crosses No Travel conditions. The recommended route is "
            "the least bad option; consider changing the departure time."
        )
    elif best.summary.severe_miles > 0:
        warning = "The recommended route still has Severe weather. Drive with caution."
    if best.summary.unassessed_miles > 0:
        note = (
            f"{best.summary.unassessed_miles:.0f} miles have no forecast yet "
            "(beyond the forecast horizon) and were not scored."
        )
        warning = f"{warning} {note}" if warning else note
    return Recommendation(
        route_id=best.route_id,
        ranking=[c.route_id for c in ordered],
        reasons=reasons,
        warning=warning,
    )
