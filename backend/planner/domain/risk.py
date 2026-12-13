"""Weather risk classification, exactly as specified in the brief.

Boundary convention (the brief's ranges touch at their edges, e.g. rain
"0.10-0.25" and "0.25-0.50"): every band includes its lower bound and
excludes its upper bound, so 0.25 in/hr is High. The only exception is the
top band, which the brief writes as ">1.00" / ">3.0" (strictly greater), so
exactly 1.00 in/hr rain or 3.0 in/hr snow is still Severe. Wind's top band
is written "≥55", so 55 mph is No Travel.

A checkpoint's level is the worst of its wind, rain and snow levels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Level(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return LEVEL_LABELS[self]


LEVEL_LABELS = {
    Level.LOW: "Low",
    Level.MODERATE: "Moderate",
    Level.HIGH: "High",
    Level.SEVERE: "Severe",
    Level.NO_TRAVEL: "No Travel",
}

# Lower bounds of Moderate, High, Severe for each condition.
WIND_BANDS_MPH = (25.0, 35.0, 45.0)
WIND_NO_TRAVEL_MPH = 55.0  # inclusive
RAIN_BANDS_IN_HR = (0.10, 0.25, 0.50)
RAIN_NO_TRAVEL_IN_HR = 1.00  # exclusive
SNOW_BANDS_IN_HR = (0.5, 1.0, 2.0)
SNOW_NO_TRAVEL_IN_HR = 3.0  # exclusive

# Load rules.
HEAVY_LOAD_NO_TRAVEL_LB = 30_000  # with 45-54 mph wind, strictly greater
HEAVY_LOAD_SEVERE_LB = 40_000  # with 35-44 mph wind, strictly greater


def _band(value: float, bands: tuple[float, float, float]) -> Level:
    moderate, high, severe = bands
    if value < moderate:
        return Level.LOW
    if value < high:
        return Level.MODERATE
    if value < severe:
        return Level.HIGH
    return Level.SEVERE


def wind_level(wind_mph: float, load_lb: float = 0) -> Level:
    """Wind level including the load-weight overrides."""
    if wind_mph >= WIND_NO_TRAVEL_MPH:
        return Level.NO_TRAVEL
    level = _band(wind_mph, WIND_BANDS_MPH)
    if level == Level.SEVERE and load_lb > HEAVY_LOAD_NO_TRAVEL_LB:
        return Level.NO_TRAVEL
    if level == Level.HIGH and load_lb > HEAVY_LOAD_SEVERE_LB:
        return Level.SEVERE
    return level


def rain_level(rain_in_hr: float) -> Level:
    if rain_in_hr > RAIN_NO_TRAVEL_IN_HR:
        return Level.NO_TRAVEL
    return _band(rain_in_hr, RAIN_BANDS_IN_HR)


def snow_level(snow_in_hr: float) -> Level:
    if snow_in_hr > SNOW_NO_TRAVEL_IN_HR:
        return Level.NO_TRAVEL
    return _band(snow_in_hr, SNOW_BANDS_IN_HR)


@dataclass(frozen=True)
class Weather:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class Assessment:
    level: Level
    wind: Level
    rain: Level
    snow: Level
    drivers: tuple[str, ...] = field(default_factory=tuple)
    """Which conditions produced the overall level (empty when Low)."""


def assess(weather: Weather, load_lb: float) -> Assessment:
    wind = wind_level(weather.wind_mph, load_lb)
    rain = rain_level(weather.rain_in_hr)
    snow = snow_level(weather.snow_in_hr)
    level = max(wind, rain, snow)
    drivers: tuple[str, ...] = ()
    if level > Level.LOW:
        drivers = tuple(
            name for name, lvl in (("wind", wind), ("rain", rain), ("snow", snow)) if lvl == level
        )
    return Assessment(level=level, wind=wind, rain=rain, snow=snow, drivers=drivers)
