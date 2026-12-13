"""Hourly forecasts from Open-Meteo, batched and cached.

Locations are snapped to a 0.1 degree grid (about 11 km, finer than the
forecast models themselves) so nearby checkpoints, overlapping routes and
heatmap cells share one cached forecast.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Protocol

from django.conf import settings
from django.core.cache import cache

from ..domain.forecast import HourlySeries
from ..domain.geo import LonLat
from . import ProviderError
from .http import get_json, make_client

log = logging.getLogger(__name__)

BATCH_SIZE = 100
FORECAST_DAYS = 10
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
CACHE_VERSION = "wx1"

# Query parameters shared by the server's requests and the browser's (the web
# app fetches forecasts itself; see services.weather_request).
FORECAST_REQUEST = {
    "hourly": HOURLY_VARS,
    "wind_speed_unit": "mph",
    "precipitation_unit": "inch",
    "timezone": "GMT",
    "timeformat": "unixtime",
}


def snap(point: LonLat) -> LonLat:
    return (round(point[0], 1), round(point[1], 1))


def _cache_key(cell: LonLat) -> str:
    return f"{CACHE_VERSION}:{cell[0]:.1f}:{cell[1]:.1f}"


class WeatherSource(Protocol):
    def series_for(self, points: Iterable[LonLat]) -> dict[LonLat, HourlySeries]: ...


def _sum(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    return (a or 0.0) + (b or 0.0)


def parse_location(payload: dict) -> HourlySeries:
    hourly = payload["hourly"]
    times = hourly["time"]
    rain = [_sum(r, s) for r, s in zip(hourly["rain"], hourly["showers"])]
    return HourlySeries(
        t0=int(times[0]),
        wind_mph=hourly["wind_speed_10m"],
        gust_mph=hourly["wind_gusts_10m"],
        rain_in=rain,
        snow_in=hourly["snowfall"],
    )


class OpenMeteoWeather:
    service = "Weather (Open-Meteo)"

    def __init__(self, base_url: str | None = None, api_key: str | None = None):
        self.api_key = api_key if api_key is not None else settings.OPEN_METEO_API_KEY
        default = settings.OPEN_METEO_BASE_URL
        if self.api_key and "customer-" not in default:
            default = "https://customer-api.open-meteo.com"
        self.base_url = (base_url or default).rstrip("/")

    def _fetch_batch(self, cells: list[LonLat]) -> dict[LonLat, HourlySeries]:
        params = {
            "latitude": ",".join(f"{lat:.1f}" for _, lat in cells),
            "longitude": ",".join(f"{lon:.1f}" for lon, _ in cells),
            **FORECAST_REQUEST,
            "forecast_days": FORECAST_DAYS,
        }
        if self.api_key:
            params["apikey"] = self.api_key
        with make_client(timeout=30.0) as client:
            data = get_json(client, self.service, f"{self.base_url}/v1/forecast", params)
        if isinstance(data, dict) and data.get("error"):
            raise ProviderError(self.service, data.get("reason", "error"))
        payloads = data if isinstance(data, list) else [data]
        if len(payloads) != len(cells):
            raise ProviderError(self.service, "unexpected number of locations in response")
        # Open-Meteo answers in request order; key by the requested cell, not
        # the model grid point it echoes back.
        return {cell: parse_location(p) for cell, p in zip(cells, payloads)}

    def series_for(self, points: Iterable[LonLat]) -> dict[LonLat, HourlySeries]:
        """Forecast for each point's 0.1 degree cell, keyed by snapped cell."""
        cells = sorted({snap(p) for p in points})
        keys = {cell: _cache_key(cell) for cell in cells}
        cached = cache.get_many(list(keys.values()))
        result: dict[LonLat, HourlySeries] = {}
        missing = []
        for cell, key in keys.items():
            if key in cached:
                result[cell] = HourlySeries.from_dict(cached[key])
            else:
                missing.append(cell)
        if missing:
            log.info("weather: %s cached, %s to fetch", len(result), len(missing))
            batches = [missing[i : i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
            with ThreadPoolExecutor(max_workers=4) as pool:
                fetched_batches = list(pool.map(self._fetch_batch, batches))
            to_cache = {}
            for fetched in fetched_batches:
                for cell, series in fetched.items():
                    result[cell] = series
                    to_cache[keys[cell]] = series.to_dict()
            cache.set_many(to_cache, timeout=settings.WEATHER_CACHE_SECONDS)
        return result
