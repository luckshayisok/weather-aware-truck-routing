import pytest

from planner.domain.geo import METERS_PER_MILE, haversine_m, simplify_indices
from planner.domain.sampling import RouteLine, checkpoint_distances, sample_checkpoints

MILE = METERS_PER_MILE


def straight_route(miles: float, hours: float, points: int = 50) -> RouteLine:
    """A route due east along the equator with constant speed."""
    deg = miles * MILE / 111_195  # metres per degree of longitude at the equator
    pts = [(deg * i / (points - 1), 0.0) for i in range(points)]
    seg = hours * 3600 / (points - 1)
    return RouteLine.from_segments(pts, [seg] * (points - 1))


class TestCheckpointDistances:
    def test_every_interval_plus_destination(self):
        assert checkpoint_distances(100, 25) == [0, 25, 50, 75, 100]

    def test_uneven_end_keeps_the_destination(self):
        assert checkpoint_distances(110, 25) == [0, 25, 50, 75, 100, 110]

    def test_sample_too_close_to_destination_is_dropped(self):
        assert checkpoint_distances(105, 25) == [0, 25, 50, 75, 105]

    def test_trip_shorter_than_interval(self):
        assert checkpoint_distances(8, 10) == [0, 8]

    def test_rejects_bad_interval(self):
        with pytest.raises(ValueError):
            checkpoint_distances(100, 0)


class TestSampleCheckpoints:
    @pytest.mark.parametrize("interval_mi", [10, 25, 50])
    def test_coverage_adds_up_to_the_route(self, interval_mi):
        r = straight_route(237, 4)
        cps = sample_checkpoints(r, interval_mi * MILE)
        assert sum(cp.covers_m for cp in cps) == pytest.approx(r.distance_m)
        assert cps[0].covers_from_m == 0
        assert cps[-1].covers_to_m == pytest.approx(r.distance_m)
        for a, b in zip(cps, cps[1:]):
            assert a.covers_to_m == pytest.approx(b.covers_from_m)

    def test_eta_follows_route_time(self):
        r = straight_route(100, 2)
        cps = sample_checkpoints(r, 25 * MILE)
        assert [round(cp.elapsed_s) for cp in cps] == [0, 1800, 3600, 5400, 7200]

    def test_checkpoint_is_on_the_line_at_the_right_distance(self):
        r = straight_route(100, 2)
        cp = sample_checkpoints(r, 25 * MILE)[1]
        assert haversine_m(r.points[0], cp.point) == pytest.approx(25 * MILE, rel=1e-3)


class TestRouteLine:
    def test_truck_speed_cap_slows_fast_segments(self):
        pts = [(0, 0), (1, 0)]  # ~69 miles
        fast = RouteLine.from_segments(pts, [3600 * 0.5])  # 138 mph as a car would claim
        capped = RouteLine.from_segments(pts, [3600 * 0.5], max_speed_mps=65 * MILE / 3600)
        assert fast.duration_s == pytest.approx(1800)
        assert capped.duration_s == pytest.approx(fast.distance_m / (65 * MILE / 3600))

    def test_speed_cap_leaves_slow_segments_alone(self):
        r = RouteLine.from_segments([(0, 0), (0.1, 0)], [3600], max_speed_mps=29)
        assert r.duration_s == 3600

    def test_uneven_speeds_shift_etas(self):
        # First half slow (city), second half fast (interstate).
        pts = [(0, 0), (0.5, 0), (1, 0)]
        r = RouteLine.from_segments(pts, [3000, 1000])
        _, elapsed = r.locate(r.distance_m / 2)
        assert elapsed == pytest.approx(3000)

    def test_slice_returns_exact_ends(self):
        r = straight_route(100, 2, points=11)
        part = r.slice(15 * MILE, 45 * MILE)
        assert haversine_m(r.points[0], part[0]) == pytest.approx(15 * MILE, rel=1e-3)
        assert haversine_m(r.points[0], part[-1]) == pytest.approx(45 * MILE, rel=1e-3)

    def test_needs_matching_lengths(self):
        with pytest.raises(ValueError):
            RouteLine.from_segments([(0, 0), (1, 0)], [1, 2])


def test_simplify_keeps_ends_and_corners():
    pts = [(0, 0), (1, 0.00001), (2, 0), (2, 1), (2, 2)]
    keep = simplify_indices(pts, 0.001)
    assert keep == [0, 2, 4]
