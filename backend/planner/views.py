from __future__ import annotations

import logging

from django.core.cache import cache
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import services
from .providers import ProviderError
from .providers.geocoding import PhotonGeocoder, Place
from .providers.routing import OsrmRouter
from .providers.weather import OpenMeteoWeather, parse_location, snap
from .serializers import ForecastsSerializer, PlanRequestSerializer

log = logging.getLogger(__name__)

GEOCODE_CACHE_S = 24 * 3600


# Factories are module-level so tests can swap in fakes.
def get_router():
    return OsrmRouter()


def get_weather():
    return OpenMeteoWeather()


def get_geocoder():
    return PhotonGeocoder()


def provider_error(exc: ProviderError) -> Response:
    # The underlying exception (e.g. ConnectError and the host) goes to the
    # logs; the user sees which service failed and what to do.
    log.warning("provider error: %s (cause: %r)", exc, exc.__cause__)
    return Response(
        {"error": str(exc), "service": exc.service}, status=status.HTTP_502_BAD_GATEWAY
    )


class PlanThrottle(AnonRateThrottle):
    scope = "plan"


class HealthView(APIView):
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class GeocodeView(APIView):
    def get(self, request: Request) -> Response:
        query = (request.query_params.get("q") or "").strip()
        if len(query) < 2:
            return Response({"results": []})
        key = f"geo1:{query.lower()[:100]}"
        results = cache.get(key)
        if results is None:
            try:
                places = get_geocoder().search(query)
            except ProviderError as exc:
                return provider_error(exc)
            results = [{"label": p.label, "lat": p.lat, "lon": p.lon} for p in places]
            cache.set(key, results, GEOCODE_CACHE_S)
        return Response({"results": results})


def _plan_request(request: Request) -> services.PlanRequest:
    """Validated trip input; text places are geocoded on the server."""
    serializer = PlanRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    return services.PlanRequest(
        origin=_place(data["origin"]),
        destination=_place(data["destination"]),
        departure=data["departure_at"],
        load_lb=data["load_lb"],
        interval_mi=int(data["interval_mi"]),
    )


def _place(value: dict) -> Place:
    if "query" in value:
        return get_geocoder().first(value["query"])
    return Place(label=value["label"], lon=value["lon"], lat=value["lat"])


TRIP_EXPIRED = {"error": "This plan has expired. Plan the trip again."}


class PlanView(APIView):
    """One-call planning: the server fetches the forecasts itself."""

    throttle_classes = [PlanThrottle]

    def post(self, request: Request) -> Response:
        try:
            req = _plan_request(request)
            result = services.plan_trip(req, router=get_router(), weather=get_weather())
        except ProviderError as exc:
            return provider_error(exc)
        return Response(result)


class TripView(APIView):
    """Step 1 of browser-side planning: routes, and which forecasts to fetch."""

    throttle_classes = [PlanThrottle]

    def post(self, request: Request) -> Response:
        try:
            trip = services.prepare_trip(_plan_request(request), router=get_router())
        except ProviderError as exc:
            return provider_error(exc)
        return Response({"trip_id": trip.id, "weather": services.weather_request(trip)})


class AssessView(APIView):
    """Step 2: score the trip with the forecasts the browser fetched.

    Returns the full plan plus the corridor heatmap in one response."""

    def post(self, request: Request, trip_id: str) -> Response:
        try:
            trip = services.load_trip(trip_id)
        except services.TripNotFound:
            return Response(TRIP_EXPIRED, status=status.HTTP_404_NOT_FOUND)
        serializer = ForecastsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        forecasts = {
            snap((float(item["lon"]), float(item["lat"]))): parse_location(item)
            for item in serializer.validated_data["forecasts"]
        }
        result = services.assess_trip(trip, forecasts)
        result["heatmap"] = services.corridor_levels(trip, forecasts)
        return Response(result)


class HeatmapView(APIView):
    def get(self, request: Request, corridor_id: str) -> Response:
        try:
            data = services.corridor_heatmap(corridor_id, weather=get_weather())
        except services.TripNotFound:
            return Response(TRIP_EXPIRED, status=status.HTTP_404_NOT_FOUND)
        except ProviderError as exc:
            return provider_error(exc)
        response = Response(data)
        response["Cache-Control"] = "private, max-age=600"
        return response
