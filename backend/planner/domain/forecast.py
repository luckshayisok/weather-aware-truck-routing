"""An hourly forecast series for one location, and reading it at any moment."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .risk import Weather

HOUR_S = 3600


@dataclass(frozen=True)
class HourlySeries:
    """Hourly values starting at epoch second t0 (UTC, on the hour).

    Wind is an instantaneous value at each hour mark, so it is interpolated
    linearly between hours. Rain and snow are totals for the hour *ending*
    at each mark (Open-Meteo convention), which is already an in/hr rate; a
    moment in time takes the value of the hour bucket that contains it."""

    t0: int
    wind_mph: list[float | None]
    gust_mph: list[float | None]
    rain_in: list[float | None]
    snow_in: list[float | None]

    def to_dict(self) -> dict:
        return {
            "t0": self.t0,
            "wind": self.wind_mph,
            "gust": self.gust_mph,
            "rain": self.rain_in,
            "snow": self.snow_in,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "HourlySeries":
        return cls(
            t0=data["t0"],
            wind_mph=data["wind"],
            gust_mph=data["gust"],
            rain_in=data["rain"],
            snow_in=data["snow"],
        )

    @property
    def end(self) -> int:
        return self.t0 + (len(self.wind_mph) - 1) * HOUR_S

    def _interp(self, values: list[float | None], epoch: float) -> float | None:
        pos = (epoch - self.t0) / HOUR_S
        if pos < 0 or pos > len(values) - 1:
            return None
        lo = math.floor(pos)
        hi = min(lo + 1, len(values) - 1)
        a, b = values[lo], values[hi]
        if a is None or b is None:
            return a if b is None else b
        return a + (b - a) * (pos - lo)

    def _bucket(self, values: list[float | None], epoch: float) -> float | None:
        pos = (epoch - self.t0) / HOUR_S
        idx = math.ceil(pos)
        if idx < 0 or idx > len(values) - 1:
            return None
        return values[idx]

    def at(self, epoch: float) -> Weather | None:
        """Weather at a moment, or None outside the forecast window."""
        wind = self._interp(self.wind_mph, epoch)
        if wind is None:
            return None
        gust = self._interp(self.gust_mph, epoch)
        rain = self._bucket(self.rain_in, epoch)
        snow = self._bucket(self.snow_in, epoch)
        return Weather(
            wind_mph=wind,
            gust_mph=gust if gust is not None else wind,
            rain_in_hr=rain or 0.0,
            snow_in_hr=snow or 0.0,
        )
