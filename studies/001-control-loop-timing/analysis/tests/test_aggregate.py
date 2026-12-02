"""Across-run aggregation and the command line (protocol.md §5). Inputs are synthetic."""
import json

import numpy as np

from study001_analysis import analyze
from synthrun import make_run


def fake(run_id, case, usable=True, p99=1.0, misses=0, problems=()):
    return {"run_id": run_id, "config": {"case": case}, "usable": usable, "problems": list(problems),
            "notes": [], "counts": {"misses": misses, "grid_ok": True},
            "v1": {"execution": {"n": 10, "n_missing": 0, "p99": p99, "max": p99 * 2}}}


def test_flatten_names_each_statistic_by_view_metric_and_statistic():
    flat = analyze.flatten(fake("a", "e01", p99=3.0, misses=2))
    assert flat["v1.execution.p99"] == 3.0
    assert flat["counts.misses"] == 2
    assert "counts.grid_ok" not in flat  # flags are not numbers to aggregate


def test_aggregate_takes_median_and_range_of_per_run_statistics_per_configuration():
    runs = [fake("a", "e01", p99=1.0), fake("b", "e01", p99=5.0), fake("c", "e01", p99=2.0),
            fake("d", "e02", p99=9.0)]
    agg = analyze.aggregate(runs)
    assert agg["e01"]["runs"] == ["a", "b", "c"]
    assert agg["e01"]["stats"]["v1.execution.p99"] == {"median": 2.0, "min": 1.0, "max": 5.0}
    assert agg["e02"]["stats"]["v1.execution.p99"] == {"median": 9.0, "min": 9.0, "max": 9.0}


def test_unusable_runs_are_listed_with_reasons_and_left_out_of_the_statistics():
    runs = [fake("a", "e01", p99=1.0), fake("b", "e01", usable=False, p99=100.0, problems=["probe: x"])]
    agg = analyze.aggregate(runs)
    assert agg["e01"]["runs"] == ["a"]
    assert agg["e01"]["unusable"] == {"b": ["probe: x"]}
    assert agg["e01"]["stats"]["v1.execution.p99"]["max"] == 1.0


def test_a_statistic_missing_from_some_runs_is_aggregated_over_the_runs_that_have_it():
    a, b = fake("a", "e01", p99=1.0), fake("b", "e01", p99=3.0)
    del b["v1"]
    agg = analyze.aggregate([a, b])
    assert agg["e01"]["stats"]["v1.execution.p99"]["median"] == 1.0
    assert agg["e01"]["stats"]["v1.execution.p99"]["n_runs"] == 1


def test_nan_statistics_do_not_poison_the_median():
    a, b, c = fake("a", "e01", p99=1.0), fake("b", "e01", p99=float("nan")), fake("c", "e01", p99=3.0)
    s = analyze.aggregate([a, b, c])["e01"]["stats"]["v1.execution.p99"]
    assert s["median"] == 2.0 and s["n_runs"] == 2


def test_command_line_writes_per_run_results_arrays_and_summary(tmp_path):
    runs = tmp_path / "runs"
    make_run(runs, "syn-e01-r1")
    make_run(runs, "syn-e01-r2")
    out = tmp_path / "out"
    assert analyze.main([str(runs / "syn-e01-r1"), str(runs / "syn-e01-r2"), "--out", str(out)]) == 0
    per_run = json.loads((out / "runs" / "syn-e01-r1.json").read_text())
    assert per_run["usable"]
    arrays = np.load(out / "runs" / "syn-e01-r1.npz")
    assert "release_lag" in arrays.files
    summary = json.loads((out / "summary.json").read_text())
    assert summary["configurations"]["e01"]["runs"] == ["syn-e01-r1", "syn-e01-r2"]
    assert summary["synthetic_or_development"] is True
    assert summary["verdicts"]["H1b"]["verdict"] == "inconclusive"  # no E03a runs given


def test_command_line_finds_the_runs_of_a_session(tmp_path):
    data = tmp_path / "lab-data"
    make_run(data / "runs", "syn-e01-r1")
    sdir = data / "sessions" / "s1"
    sdir.mkdir(parents=True)
    (sdir / "results.jsonl").write_text(
        json.dumps({"index": 0, "run_id": "lost-attempt", "status": "error"}) + "\n" +
        json.dumps({"index": 0, "run_id": "syn-e01-r1", "status": "complete"}) + "\n")
    assert analyze.session_run_dirs(sdir) == [data / "runs" / "syn-e01-r1"]


def test_only_clean_non_development_runs_count_as_formal():
    assert analyze._formal({"revision": "abc123", "config": {"dev": False}})
    assert not analyze._formal({"revision": "abc123-dirty", "config": {"dev": False}})
    assert not analyze._formal({"revision": "abc123", "config": {"dev": True}})
    assert not analyze._formal({"revision": None, "config": {"dev": False}})
    assert not analyze._formal({"revision": "abc123", "config": {}})
