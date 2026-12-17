"""Frozen verdict rules: ranking with near ties, and prediction-deviation flags."""
import verdicts as vd


def test_decided_pairs_skip_near_ties():
    plan = {"a": 1.00, "b": 1.015, "c": 2.0}
    assert vd.decided_pairs(plan, near_tie=0.02) == [("a", "c"), ("b", "c")]


def test_ranking_verdict_holds_or_fails_on_decided_pairs_only():
    plan = {"a": 1.00, "b": 1.015, "c": 2.0}
    assert vd.ranking_verdict(plan, {"a": 1.1, "b": 1.0, "c": 3.0})["holds"]      # a/b near tie: untested
    v = vd.ranking_verdict(plan, {"a": 2.5, "b": 1.0, "c": 2.0})
    assert not v["holds"] and v["failed"] == [("a", "c")]


def test_deviation_flag_uses_relative_error_above_an_absolute_floor():
    d = vd.deviation(1.0, 1.05)
    assert abs(d["relative"] - 0.05) < 1e-12 and not d["flag"]
    assert vd.deviation(1.0, 1.2)["flag"]
    d = vd.deviation(1e-6, 3e-6, floor=1e-3)          # both below the floor: not compared
    assert d["relative"] is None and not d["flag"]
