"""Provider clients against mocked HTTP (respx)."""

import httpx
import pytest
import respx

from planner.providers import ProviderError
from planner.providers.geocoding import PhotonGeocoder
from planner.providers.routing import OsrmRouter, overlap_share
from planner.providers.weather import OpenMeteoWeather
from planner.domain.sampling import RouteLine

OM = "https://om.test"


@pytest.fixture
def no_retry_delay(monkeypatch):
    monkeypatch.setattr("planner.providers.http.RETRY_DELAY_S", 0)
OSRM = "https://osrm.test"
PHOTON = "https://photon.test"


def om_location(wind=10.0, rain=0.1, showers=0.05, snow=0.0):
    t0 = 1_800_000_000 - (1_800_000_000 % 3600)
    return {
        "hourly": {
            "time": [t0, t0 + 3600],
            "wind_speed_10m": [wind, wind],
            "wind_gusts_10m": [wind + 5, wind + 5],
            "rain": [rain, rain],
            "showers": [showers, None],
            "snowfall": [snow, snow],
        }
    }


class TestOpenMeteo:
    @respx.mock
    def test_batches_snaps_and_adds_showers_to_rain(self):
        route = respx.get(f"{OM}/v1/forecast").mock(
            return_value=httpx.Response(200, json=[om_location(), om_location(wind=40)])
        )
        result = OpenMeteoWeather(base_url=OM, api_key="").series_for(
            [(-97.71, 30.26), (-96.83, 32.77), (-97.74, 30.28)]  # first and third share a cell
        )
        assert route.call_count == 1
        params = route.calls[0].request.url.params
        assert params["wind_speed_unit"] == "mph"
        assert params["precipitation_unit"] == "inch"
        assert set(result) == {(-97.7, 30.3), (-96.8, 32.8)}
        series = result[(-97.7, 30.3)]
        assert series.rain_in == [pytest.approx(0.15), pytest.approx(0.1)]
        assert result[(-96.8, 32.8)].wind_mph[0] == 40

    @respx.mock
    def test_second_call_is_served_from_cache(self):
        route = respx.get(f"{OM}/v1/forecast").mock(
            return_value=httpx.Response(200, json=om_location())
        )
        weather = OpenMeteoWeather(base_url=OM, api_key="")
        weather.series_for([(-97.7, 30.3)])
        weather.series_for([(-97.7, 30.3)])
        assert route.call_count == 1

    @respx.mock
    def test_connection_failure_is_retried_once(self, no_retry_delay):
        route = respx.get(f"{OM}/v1/forecast").mock(
            side_effect=[httpx.ConnectError("boom"), httpx.Response(200, json=om_location())]
        )
        result = OpenMeteoWeather(base_url=OM, api_key="").series_for([(-97.7, 30.3)])
        assert route.call_count == 2
        assert (-97.7, 30.3) in result

    @respx.mock
    def test_repeated_connection_failure_names_the_service(self, no_retry_delay):
        respx.get(f"{OM}/v1/forecast").mock(side_effect=httpx.ConnectError("boom"))
        with pytest.raises(ProviderError, match="could not be reached") as info:
            OpenMeteoWeather(base_url=OM, api_key="").series_for([(-97.7, 30.3)])
        assert "Open-Meteo" in str(info.value)

    @respx.mock
    def test_gateway_error_is_retried(self, no_retry_delay):
        route = respx.get(f"{OM}/v1/forecast").mock(
            side_effect=[httpx.Response(503), httpx.Response(200, json=om_location())]
        )
        OpenMeteoWeather(base_url=OM, api_key="").series_for([(-97.7, 30.3)])
        assert route.call_count == 2

    @respx.mock
    def test_rate_limit_becomes_provider_error(self):
        respx.get(f"{OM}/v1/forecast").mock(return_value=httpx.Response(429))
        with pytest.raises(ProviderError, match="rate limit"):
            OpenMeteoWeather(base_url=OM, api_key="").series_for([(-97.7, 30.3)])


def osrm_route(points, seconds_per_segment=60.0):
    return {
        "distance": 0,
        "duration": seconds_per_segment * (len(points) - 1),
        "geometry": {"coordinates": [list(p) for p in points]},
        "legs": [{"annotation": {"duration": [seconds_per_segment] * (len(points) - 1)}}],
    }


def corridor(lat, n=30):
    return [(-100 + i * 0.1, lat) for i in range(n)]


class TestOsrm:
    @respx.mock
    def test_keeps_distinct_alternatives(self):
        respx.get(url__startswith=f"{OSRM}/route/v1/driving/").mock(
            return_value=httpx.Response(
                200,
                json={
                    "code": "Ok",
                    "routes": [
                        osrm_route(corridor(35.0)),
                        osrm_route(corridor(35.0)),  # duplicate: dropped
                        osrm_route(corridor(35.5)),
                        osrm_route(corridor(34.5)),
                    ],
                },
            )
        )
        routes = OsrmRouter(base_url=OSRM, max_speed_mph=0).routes((-100, 35), (-97.1, 35))
        assert len(routes) == 3

    @respx.mock
    def test_falls_back_to_via_points_when_short_of_alternatives(self):
        calls = respx.get(url__startswith=f"{OSRM}/route/v1/driving/")
        calls.side_effect = [
            httpx.Response(200, json={"code": "Ok", "routes": [osrm_route(corridor(35.0))]}),
            httpx.Response(200, json={"code": "Ok", "routes": [osrm_route(corridor(35.4))]}),
            httpx.Response(200, json={"code": "Ok", "routes": [osrm_route(corridor(34.6))]}),
        ]
        routes = OsrmRouter(base_url=OSRM, max_speed_mph=0).routes((-100, 35), (-97.1, 35))
        assert len(routes) == 3
        assert calls.call_count == 3

    @respx.mock
    def test_no_route_is_a_clear_error(self):
        respx.get(url__startswith=f"{OSRM}/route/v1/driving/").mock(
            return_value=httpx.Response(200, json={"code": "NoRoute", "routes": []})
        )
        with pytest.raises(ProviderError, match="no drivable route"):
            OsrmRouter(base_url=OSRM).routes((-100, 35), (10, 50))


def test_overlap_share():
    a = RouteLine.from_segments(corridor(35.0), [60.0] * 29)
    b = RouteLine.from_segments(corridor(36.0), [60.0] * 29)
    assert overlap_share(a, a) == 1.0
    assert overlap_share(a, b) == 0.0


@respx.mock
def test_photon_labels_and_dedupes():
    feature = {
        "geometry": {"coordinates": [-96.8, 32.78]},
        "properties": {"name": "Dallas", "state": "Texas", "country": "United States"},
    }
    respx.get(f"{PHOTON}/api/").mock(
        return_value=httpx.Response(200, json={"features": [feature, feature]})
    )
    places = PhotonGeocoder(base_url=PHOTON).search("Dallas")
    assert len(places) == 1
    assert places[0].label == "Dallas, Texas, United States"
    assert (places[0].lon, places[0].lat) == (-96.8, 32.78)
