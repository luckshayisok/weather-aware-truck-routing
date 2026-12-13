"""API tests with fake routing and weather providers (no network)."""

import time
from datetime import datetime, timedelta, timezone

import pytest
from rest_framework.test import APIClient

from planner import views
from planner.domain.forecast import HourlySeries
from planner.domain.sampling import RouteLine
from planner.providers import ProviderError
from planner.providers.geocoding import Place
from planner.providers.weather import snap

HOURS = 120


class FakeRouter:
    """Three east-west routes at different latitudes and speeds."""

    def routes(self, origin, destination):
        out = []
        for lat, hours in ((35.0, 6), (35.6, 5), (34.4, 7)):
            pts = [(-100 + i * 0.25, lat) for i in range(17)]  # ~4 degrees of longitude
            out.append(RouteLine.from_segments(pts, [hours * 3600 / 16] * 16))
        return out


class FakeWeather:
    """Calm everywhere except a windstorm north of 35.3 degrees latitude."""

    def __init__(self, storm_mph=50.0):
        self.storm_mph = storm_mph
        now = int(time.time())
        self.t0 = now - now % 3600 - 3600
        self.calls = 0

    def series_for(self, points):
        self.calls += 1
        out = {}
        for p in points:
            cell = snap(p)
            wind = self.storm_mph if cell[1] > 35.3 else 8.0
            out[cell] = HourlySeries(
                t0=self.t0,
                wind_mph=[wind] * HOURS,
                gust_mph=[wind * 1.3] * HOURS,
                rain_in=[0.0] * HOURS,
                snow_in=[0.0] * HOURS,
            )
        return out


class FakeGeocoder:
    def search(self, query, limit=6):
        return [Place(label=f"{query}, Somewhere", lon=-100.0, lat=35.0)]

    def first(self, query):
        if query == "nowhere":
            raise ProviderError("Place search", "could not find 'nowhere'")
        return self.search(query)[0]


@pytest.fixture
def fakes(monkeypatch):
    weather = FakeWeather()
    monkeypatch.setattr(views, "get_router", lambda: FakeRouter())
    monkeypatch.setattr(views, "get_weather", lambda: weather)
    monkeypatch.setattr(views, "get_geocoder", lambda: FakeGeocoder())
    return weather


@pytest.fixture
def client():
    return APIClient()


def body(**overrides):
    data = {
        "origin": {"label": "West", "lat": 35.0, "lon": -100.0},
        "destination": {"label": "East", "lat": 35.0, "lon": -96.0},
        "departure_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        "load_lb": 35_000,
        "interval_mi": 25,
    }
    data.update(overrides)
    return data


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


class TestPlan:
    def test_returns_three_ranked_routes(self, client, fakes):
        res = client.post("/api/plan", body(), format="json")
        assert res.status_code == 200
        data = res.json()
        assert [r["id"] for r in data["routes"]] == ["A", "B", "C"]
        assert sorted(r["rank"] for r in data["routes"]) == [1, 2, 3]
        assert sum(r["recommended"] for r in data["routes"]) == 1

    def test_avoids_the_storm_even_though_it_is_fastest(self, client, fakes):
        data = client.post("/api/plan", body(), format="json").json()
        fastest = min(data["routes"], key=lambda r: r["duration_s"])
        # The fastest route runs through 50 mph wind with a 35,000 lb load.
        assert fastest["summary"]["miles_by_level"]["No Travel"] > 0
        assert data["recommendation"]["route_id"] != fastest["id"]
        assert data["recommendation"]["reasons"]

    def test_light_load_makes_the_storm_severe_not_no_travel(self, client, fakes):
        data = client.post("/api/plan", body(load_lb=20_000), format="json").json()
        fastest = min(data["routes"], key=lambda r: r["duration_s"])
        assert fastest["summary"]["miles_by_level"]["No Travel"] == 0
        assert fastest["summary"]["miles_by_level"]["Severe"] > 0

    def test_checkpoints_have_etas_weather_and_levels(self, client, fakes):
        data = client.post("/api/plan", body(interval_mi=10), format="json").json()
        route = data["routes"][0]
        cps = route["checkpoints"]
        assert cps[0]["mile"] == 0
        assert cps[1]["mile"] == 10
        assert cps[-1]["mile"] == route["distance_mi"]
        assert all(cp["weather"] is not None for cp in cps)
        etas = [cp["eta"] for cp in cps]
        assert etas == sorted(etas)
        assert sum(cp["covers_mi"] for cp in cps) == pytest.approx(route["distance_mi"], abs=0.5)

    def test_segments_and_path_are_drawable(self, client, fakes):
        route = client.post("/api/plan", body(), format="json").json()["routes"][1]
        assert route["segments"] and all(len(s["path"]) >= 2 for s in route["segments"])
        assert route["path"][0][2] == 0  # mile 0
        assert route["path"][-1][3] == route["duration_s"]

    def test_text_places_are_geocoded(self, client, fakes):
        res = client.post("/api/plan", body(origin="Dallas", destination="Tulsa"), format="json")
        assert res.status_code == 200
        assert res.json()["plan"]["origin"]["label"] == "Dallas, Somewhere"

    def test_unknown_place_is_a_502_with_a_message(self, client, fakes):
        res = client.post("/api/plan", body(origin="nowhere"), format="json")
        assert res.status_code == 502
        assert res.json()["error"] == "Place search: could not find 'nowhere'"

    @pytest.mark.parametrize(
        "overrides, field",
        [
            ({"load_lb": -5}, "load_lb"),
            ({"interval_mi": 30}, "interval_mi"),
            ({"departure_at": "2020-01-01T00:00:00Z"}, "departure_at"),
            ({"departure_at": "2030-01-01T00:00:00"}, "departure_at"),
            ({"origin": {"lat": 200, "lon": 0}}, "origin"),
        ],
    )
    def test_validation_errors(self, client, fakes, overrides, field):
        res = client.post("/api/plan", body(**overrides), format="json")
        assert res.status_code == 400
        assert field in res.json()

    def test_same_origin_and_destination_is_rejected(self, client, fakes):
        same = {"label": "X", "lat": 35.0, "lon": -100.0}
        res = client.post("/api/plan", body(origin=same, destination=same), format="json")
        assert res.status_code == 400


class TestHeatmap:
    def test_returns_49_hours_of_levels_per_cell(self, client, fakes):
        plan = client.post("/api/plan", body(), format="json").json()
        res = client.get(f"/api/heatmap/{plan['corridor']['id']}")
        assert res.status_code == 200
        data = res.json()
        n = len(data["cells"])
        assert n == plan["corridor"]["cells"]
        assert len(data["hours"]) == 49
        for key in ("overall", "wind", "rain", "snow"):
            assert len(data["levels"][key]) == 49 * n
        # Storm cells (north of 35.3) are No Travel for a 35,000 lb load.
        first_hour = data["levels"]["overall"][:n]
        storm = [lvl for (lon, lat), lvl in zip(data["cells"], first_hour) if lat > 35.3]
        assert storm and set(storm) == {"4"}

    def test_unknown_corridor_is_404(self, client, fakes):
        assert client.get("/api/heatmap/doesnotexist").status_code == 404


class TestGeocode:
    def test_short_query_returns_nothing(self, client, fakes):
        assert client.get("/api/geocode?q=a").json() == {"results": []}

    def test_results_are_cached(self, client, fakes, monkeypatch):
        first = client.get("/api/geocode?q=Dallas").json()
        monkeypatch.setattr(views, "get_geocoder", lambda: pytest.fail("should use cache"))
        assert client.get("/api/geocode?q=dallas").json() == first
