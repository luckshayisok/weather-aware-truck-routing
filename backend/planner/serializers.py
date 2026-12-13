from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

INTERVAL_CHOICES = (10, 25, 50)
MAX_LOAD_LB = 200_000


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
