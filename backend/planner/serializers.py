from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

INTERVAL_CHOICES = (10, 25, 50)
MAX_LOAD_LB = 200_000
MAX_FORECAST_LOCATIONS = 5_000
MAX_FORECAST_HOURS = 24 * 16
FORECAST_VARS = ("wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall")


class PlaceField(serializers.Field):
    """A place as {"label", "lat", "lon"} (from autocomplete) or a plain text
    query that the backend geocodes."""

    default_error_messages = {
        "invalid": "Give a place name or an object with lat and lon.",
        "range": "Coordinates are out of range.",
    }

    def to_internal_value(self, data):
        if isinstance(data, str):
            text = data.strip()
            if len(text) < 2:
                self.fail("invalid")
            return {"query": text}
        if isinstance(data, dict):
            try:
                lat = float(data["lat"])
                lon = float(data["lon"])
            except (KeyError, TypeError, ValueError):
                self.fail("invalid")
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                self.fail("range")
            label = str(data.get("label") or f"{lat:.4f}, {lon:.4f}")[:200]
            return {"label": label, "lat": lat, "lon": lon}
        self.fail("invalid")

    def to_representation(self, value):
        return value


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceField()
    destination = PlaceField()
    departure_at = serializers.DateTimeField(
        help_text="ISO 8601 with a UTC offset, e.g. 2026-12-14T08:00:00-06:00"
    )
    load_lb = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LB)
    interval_mi = serializers.ChoiceField(choices=INTERVAL_CHOICES, default=25)

    def validate_departure_at(self, value):
        if timezone.is_naive(value):
            raise serializers.ValidationError("Include a UTC offset or Z.")
        now = timezone.now()
        if value < now - timedelta(hours=1):
            raise serializers.ValidationError("Departure time is in the past.")
        max_days = settings.MAX_DEPARTURE_DAYS_AHEAD
        if value > now + timedelta(days=max_days):
            raise serializers.ValidationError(
                f"Departure must be within {max_days} days; forecasts are not reliable beyond that."
            )
        return value

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if "lat" in o and "lat" in d and abs(o["lat"] - d["lat"]) < 1e-4 and abs(o["lon"] - d["lon"]) < 1e-4:
            raise serializers.ValidationError("Origin and destination are the same place.")
        return attrs


def _is_number_list(values, length: int) -> bool:
    return (
        isinstance(values, list)
        and len(values) == length
        and all(v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)) for v in values)
    )


class ForecastsSerializer(serializers.Serializer):
    """Forecasts the browser fetched from Open-Meteo for a trip's cells.

    Each item is {"lon", "lat", "hourly"} where hourly is Open-Meteo's own
    hourly block (unixtime, mph, inch) passed through unchanged, so the server
    reads it with the same parser it uses for its own requests."""

    forecasts = serializers.ListField(
        child=serializers.DictField(), max_length=MAX_FORECAST_LOCATIONS
    )

    def validate_forecasts(self, items):
        for i, item in enumerate(items):
            try:
                lon, lat = float(item["lon"]), float(item["lat"])
                hourly = item["hourly"]
                times = hourly["time"]
            except (KeyError, TypeError, ValueError):
                raise serializers.ValidationError(f"Item {i}: needs lon, lat and hourly.time.")
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise serializers.ValidationError(f"Item {i}: coordinates out of range.")
            n = len(times) if isinstance(times, list) else 0
            if not 1 <= n <= MAX_FORECAST_HOURS or not _is_number_list(times, n):
                raise serializers.ValidationError(f"Item {i}: hourly.time must list 1 to {MAX_FORECAST_HOURS} hours.")
            for var in FORECAST_VARS:
                if not _is_number_list(hourly.get(var), n):
                    raise serializers.ValidationError(f"Item {i}: hourly.{var} must have {n} numbers.")
        return items
