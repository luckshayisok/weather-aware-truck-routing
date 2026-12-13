import pytest

from planner.domain.risk import Level, Weather, assess, rain_level, snow_level, wind_level

L, M, H, S, N = Level.LOW, Level.MODERATE, Level.HIGH, Level.SEVERE, Level.NO_TRAVEL


@pytest.mark.parametrize(
    "mph, expected",
    [
        (0, L), (24.9, L),
        (25, M), (34, M), (34.9, M),
        (35, H), (44, H), (44.9, H),
        (45, S), (54, S), (54.9, S),
        (55, N), (80, N),
    ],
)
def test_wind_bands_light_load(mph, expected):
    assert wind_level(mph, load_lb=10_000) == expected


@pytest.mark.parametrize(
    "rate, expected",
    [
        (0, L), (0.099, L),
        (0.10, M), (0.249, M),
        (0.25, H), (0.499, H),
        (0.50, S), (1.00, S),  # ">1.00" is strict, so 1.00 itself is Severe
        (1.001, N), (2.5, N),
    ],
)
def test_rain_bands(rate, expected):
    assert rain_level(rate) == expected


@pytest.mark.parametrize(
    "rate, expected",
    [
        (0, L), (0.49, L),
        (0.5, M), (0.99, M),
        (1.0, H), (1.99, H),
        (2.0, S), (3.0, S),  # ">3.0" is strict
        (3.01, N),
    ],
)
def test_snow_bands(rate, expected):
    assert snow_level(rate) == expected


class TestLoadRules:
    def test_55_mph_is_no_travel_for_any_load(self):
        assert wind_level(55, load_lb=0) == N
        assert wind_level(55, load_lb=80_000) == N

    def test_severe_wind_with_load_over_30k_is_no_travel(self):
        assert wind_level(45, load_lb=30_001) == N
        assert wind_level(54.9, load_lb=45_000) == N

    def test_severe_wind_at_exactly_30k_stays_severe(self):
        assert wind_level(50, load_lb=30_000) == S

    def test_high_wind_with_load_over_40k_is_severe(self):
        assert wind_level(35, load_lb=40_001) == S
        assert wind_level(44.9, load_lb=60_000) == S

    def test_high_wind_at_exactly_40k_stays_high(self):
        assert wind_level(40, load_lb=40_000) == H

    def test_high_wind_between_30k_and_40k_stays_high(self):
        assert wind_level(40, load_lb=35_000) == H

    def test_moderate_wind_is_not_affected_by_load(self):
        assert wind_level(30, load_lb=80_000) == M


class TestAssess:
    def test_overall_level_is_the_worst_condition(self):
        a = assess(Weather(wind_mph=30, gust_mph=40, rain_in_hr=0.3, snow_in_hr=0), load_lb=0)
        assert (a.wind, a.rain, a.snow) == (M, H, L)
        assert a.level == H
        assert a.drivers == ("rain",)

    def test_ties_list_every_driver(self):
        a = assess(Weather(wind_mph=36, gust_mph=36, rain_in_hr=0.3, snow_in_hr=1.5), load_lb=0)
        assert a.level == H
        assert a.drivers == ("wind", "rain", "snow")

    def test_calm_weather_has_no_drivers(self):
        a = assess(Weather(wind_mph=5, gust_mph=8, rain_in_hr=0, snow_in_hr=0), load_lb=80_000)
        assert a.level == L
        assert a.drivers == ()

    def test_load_override_flows_into_overall_level(self):
        weather = Weather(wind_mph=48, gust_mph=60, rain_in_hr=0, snow_in_hr=0)
        assert assess(weather, load_lb=20_000).level == S
        assert assess(weather, load_lb=35_000).level == N

    def test_gusts_are_reported_but_do_not_drive_the_level(self):
        # Classification uses sustained wind, as the brief's table does.
        a = assess(Weather(wind_mph=10, gust_mph=70, rain_in_hr=0, snow_in_hr=0), load_lb=0)
        assert a.level == L
