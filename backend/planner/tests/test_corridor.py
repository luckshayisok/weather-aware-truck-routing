import pytest

from planner.domain.corridor import choose_step_deg, corridor_cells
from planner.domain.geo import haversine_m
from planner.domain.sampling import RouteLine


def line(points):
    return RouteLine.from_segments(points, [60.0] * (len(points) - 1))


def test_cells_stay_within_radius_of_the_route():
    route = line([(-100.0, 35.0), (-98.0, 35.0)])
    cells, step = corridor_cells([route], radius_km=30, target_cells=200)
    assert cells
    for cell in cells:
        nearest = min(haversine_m(cell, route.locate(d)[0]) for d in range(0, int(route.distance_m), 2000))
        assert nearest <= 30_000 + step * 111_000


def test_cells_align_to_the_weather_cache_grid():
    route = line([(-100.03, 35.07), (-97.91, 36.12)])
    cells, step = corridor_cells([route])
    assert round(step * 10) == pytest.approx(step * 10)
    for lon, lat in cells:
        assert round(lon / step) * step == pytest.approx(lon, abs=1e-6)
        assert round(lat / step) * step == pytest.approx(lat, abs=1e-6)


def test_overlapping_routes_do_not_duplicate_cells():
    a = line([(-100.0, 35.0), (-98.0, 35.0)])
    cells_one, _ = corridor_cells([a])
    cells_two, _ = corridor_cells([a, a])
    assert len(cells_one) == len(set(cells_one))
    assert len(cells_two) <= len(cells_one) * 1.2


def test_long_trips_use_a_coarser_grid():
    assert choose_step_deg(100, 40, 450) < choose_step_deg(3000, 40, 450)


def test_cell_count_stays_near_target_for_a_long_trip():
    route = line([(-118.0, 34.0), (-105.0, 39.7)])
    cells, _ = corridor_cells([route], target_cells=450)
    assert 100 < len(cells) < 900
