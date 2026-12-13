import pytest

from planner.domain.forecast import HourlySeries

T0 = 1_800_000_000 - (1_800_000_000 % 3600)


def series(**overrides):
    data = dict(
        t0=T0,
        wind_mph=[10.0, 20.0, 30.0],
        gust_mph=[15.0, 25.0, 35.0],
        rain_in=[0.0, 0.2, 0.6],
        snow_in=[0.0, 0.0, 1.0],
    )
    data.update(overrides)
    return HourlySeries(**data)


def test_wind_is_interpolated_between_hours():
    assert series().at(T0 + 1800).wind_mph == pytest.approx(15.0)
    assert series().at(T0 + 5400).gust_mph == pytest.approx(30.0)


def test_precipitation_uses_the_hour_that_contains_the_moment():
    # The value at hour 1 is the total for 00:00-01:00, so 00:30 reads it.
    s = series()
    assert s.at(T0 + 1800).rain_in_hr == 0.2
    assert s.at(T0 + 3600).rain_in_hr == 0.2
    assert s.at(T0 + 3601).rain_in_hr == 0.6
    assert s.at(T0 + 5400).snow_in_hr == 1.0


def test_outside_the_forecast_window_is_none():
    assert series().at(T0 - 1) is None
    assert series().at(T0 + 2 * 3600 + 1) is None


def test_missing_values_fall_back_safely():
    s = series(gust_mph=[None, None, None], rain_in=[None, None, None])
    w = s.at(T0 + 1800)
    assert w.gust_mph == w.wind_mph
    assert w.rain_in_hr == 0.0


def test_round_trips_through_cache_dict():
    s = series()
    assert HourlySeries.from_dict(s.to_dict()) == s
