from planner.domain.recommend import Candidate, Segment, recommend, summarize
from planner.domain.risk import Level

L, M, H, S, N = Level.LOW, Level.MODERATE, Level.HIGH, Level.SEVERE, Level.NO_TRAVEL


def route(route_id, hours, **miles):
    """Candidate with the given miles per level, e.g. route("A", 5, low=90, severe=10)."""
    names = {"low": L, "moderate": M, "high": H, "severe": S, "no_travel": N}
    segments = [Segment(miles=m, level=names[k]) for k, m in miles.items()]
    return Candidate(route_id=route_id, summary=summarize(segments), duration_s=hours * 3600)


class TestSummarize:
    def test_miles_per_level_and_weighted_average(self):
        s = summarize([Segment(50, L), Segment(30, M), Segment(20, S)])
        assert s.miles_by_level[L] == 50
        assert s.severe_miles == 20
        # (0*50 + 1*30 + 3*20) / 100
        assert s.avg_risk == 0.9
        assert s.max_level == S

    def test_unassessed_miles_are_kept_out_of_the_average(self):
        s = summarize([Segment(50, H), Segment(50, None)])
        assert s.unassessed_miles == 50
        assert s.avg_risk == 2.0

    def test_empty_route(self):
        s = summarize([])
        assert s.avg_risk == 0.0
        assert s.max_level is None


class TestRanking:
    def test_fewest_severe_miles_wins_even_if_slower(self):
        rec = recommend([
            route("A", 5, low=90, severe=10),
            route("B", 9, low=70, high=30),
        ])
        assert rec.route_id == "B"
        assert "Severe miles" in rec.reasons[0]

    def test_then_fewest_high_miles(self):
        rec = recommend([
            route("A", 5, low=80, high=20),
            route("B", 6, low=60, moderate=30, high=10),
        ])
        assert rec.route_id == "B"

    def test_then_lowest_average_risk(self):
        rec = recommend([
            route("A", 5, low=40, moderate=60),  # avg 0.6
            route("B", 7, low=90, moderate=10),  # avg 0.1
        ])
        assert rec.route_id == "B"
        assert "average risk" in rec.reasons[0]

    def test_tiny_average_risk_difference_lets_time_decide(self):
        rec = recommend([
            route("A", 18, low=966, moderate=50),  # avg 0.049
            route("B", 25, low=1211, moderate=25),  # avg 0.020
        ])
        assert rec.route_id == "A"
        assert "faster" in rec.reasons[0]

    def test_then_shortest_travel_time(self):
        rec = recommend([route("A", 8, low=100), route("B", 6, low=120), route("C", 7, low=90)])
        assert rec.ranking == ["B", "C", "A"]

    def test_no_travel_miles_are_worse_than_severe(self):
        rec = recommend([
            route("A", 5, low=95, no_travel=5),
            route("B", 9, low=50, severe=50),
        ])
        assert rec.route_id == "B"

    def test_ranking_lists_every_route_once(self):
        rec = recommend([route("A", 5, low=10), route("B", 4, low=10), route("C", 6, high=10)])
        assert sorted(rec.ranking) == ["A", "B", "C"]
        assert rec.ranking[0] == rec.route_id


class TestWarnings:
    def test_all_routes_blocked(self):
        rec = recommend([route("A", 5, no_travel=5, low=5), route("B", 6, no_travel=1, low=9)])
        assert rec.route_id == "B"
        assert "Every route" in rec.warning

    def test_best_route_still_severe(self):
        rec = recommend([route("A", 5, severe=5, low=5), route("B", 6, severe=8, low=2)])
        assert "Severe" in rec.warning

    def test_clear_weather_has_no_warning(self):
        assert recommend([route("A", 5, low=10)]).warning is None

    def test_unassessed_miles_are_mentioned(self):
        c = Candidate("A", summarize([Segment(80, L), Segment(20, None)]), 3600)
        assert "no forecast" in recommend([c]).warning
