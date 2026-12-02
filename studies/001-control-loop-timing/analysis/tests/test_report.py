"""Reader-facing per-run and per-case tables (data/README.md). Inputs are synthetic; nothing here is a result."""
import csv
import json

import numpy as np
import pytest

from study001_analysis import analyze, report
from synthrun import make_run

T = 1_000_000.0


def traced(run_id="e02-r1-x", case="e02", sleeps=10, unknown=1, misses=2, usable=True, sched=None,
           intervals=(T, T, 2 * T), core_p=0.75):
    sched = np.asarray(sched if sched is not None else [1e3] * sleeps, float)
    result = {
        "run_id": run_id, "usable": usable, "problems": [] if usable else ["release grid reconstruction failed"],
        "config": {"case": case, "repeat": 1, "policy": "default", "load": True, "delay_us": 0, "trace": True},
        "counts": {"v1_cycles": 12, "v2_sleeps": sleeps, "v2_joined": sleeps - 1, "displaced": 0,
                   "v2_window_coverage": 0.997, "dropped_releases": 3, "misses": misses, "miss_unknown": unknown},
        "v1": {"read": {"p50": 1500.0}, "execution": {"p99_9": 40e3, "max": 90e3}},
        "v2": {"wakeup_latency": {"p50": 52e3}, "scheduling_delay": {"p99_9": 2.6e6, "max": 9e6},
               "release_lag": {"p50": 54e3, "p99_9": 2.7e6, "max": 9.1e6},
               "response": {"p50": 76e3, "p99_9": 3.7e6, "max": 9.4e6}},
        "core_types": {"performance": core_p},
        "v3": {"snapshot": {"OneJoint.stats/read_cycle/periodicity/average": 1004.3},
               "diagnostics": {"cm_max_level": 2, "messages": 600}},
    }
    return result, {"start_interval": np.asarray(intervals, float), "scheduling_delay": sched}


def untraced(run_id="o1-r1-x"):
    result, arrays = traced(run_id, case="o1")
    result["config"]["trace"] = False
    del result["v2"]
    for k in ("v2_sleeps", "v2_joined", "displaced", "v2_window_coverage", "dropped_releases", "misses",
              "miss_unknown"):
        del result["counts"][k]
    del arrays["scheduling_delay"]
    return result, arrays


def test_miss_fraction_uses_known_outcomes_as_the_denominator():
    row = report.run_row(*traced(sleeps=10, unknown=2, misses=4))
    assert row["outcomes_known"] == 8 and row["misses"] == 4 and row["miss_unknown"] == 2
    assert row["miss_fraction_known"] == pytest.approx(0.5)


def test_cycles_per_second_is_one_over_the_mean_interval_not_the_mean_of_reciprocals():
    row = report.run_row(*traced(intervals=[0.5 * T, 1.5 * T]))
    assert row["cycles_per_second_hz"] == pytest.approx(1000.0)
    assert row["v3_read_periodicity_average_hz"] == 1004.3


def test_long_waits_are_counted_and_grouped_into_episodes():
    sched = np.full(100, 1e3)
    sched[[10, 11, 12, 60]] = 2e6  # three close together, one far away
    sched[30] = np.nan  # missing data is not a wait
    row = report.run_row(*traced(sleeps=100, sched=sched))
    assert row["waits_over_500us"] == 4 and row["wait_episodes"] == 2


def test_times_are_reported_in_microseconds():
    row = report.run_row(*traced())
    assert row["read_p50_us"] == 1.5 and row["scheduling_delay_max_us"] == 9000.0
    assert row["release_lag_p99_9_us"] == 2700.0 and row["response_max_us"] == 9400.0


def test_untraced_run_has_no_deadline_outcomes_rather_than_zero():
    row = report.run_row(*untraced())
    assert row["traced"] is False
    for k in ("misses", "outcomes_known", "miss_fraction_known", "waits_over_500us", "release_lag_p99_9_us"):
        assert row[k] is None, k
    assert row["v1_cycles"] == 12


def test_unusable_run_keeps_its_row_and_says_why():
    row = report.run_row(*traced(usable=False))
    assert row["usable"] is False and "grid" in row["problems"]


def test_case_summary_aggregates_usable_runs_and_lists_every_run_worst_case():
    rows = [report.run_row(*traced(f"e02-r{i}-x", sched=[1e3] * 9 + [s])) for i, s in ((1, 2e6), (2, 3e6), (3, 5e6))]
    rows[1]["scheduling_delay_max_us"] = 7000.0
    bad = report.run_row(*traced("e02-r4-x", usable=False))
    case, = report.case_rows(rows + [bad])
    assert case["case"] == "e02" and case["runs"] == 4 and case["usable_runs"] == 3
    assert case["unusable"] == ["e02-r4-x"]
    assert case["scheduling_delay_max_us_per_run"] == [9000.0, 7000.0, 9000.0]  # never a median of maxima
    assert case["misses_total"] == 6 and case["outcomes_known_total"] == 27


def test_case_summary_gives_the_median_and_range_across_runs():
    rows = [report.run_row(*traced(f"e02-r{i}-x")) for i in range(3)]
    for r, v in zip(rows, (10.0, 30.0, 20.0)):
        r["release_lag_p99_9_us"] = v
    case, = report.case_rows(rows)
    assert case["release_lag_p99_9_us"] == {"median": 20.0, "min": 10.0, "max": 30.0}


def test_markdown_table_shows_unknown_as_na():
    md = report.markdown(["run_id", "misses"], [{"run_id": "o1-r1-x", "misses": None}])
    assert md.splitlines()[2] == "| o1-r1-x | n/a |"


def test_command_line_writes_per_run_and_per_case_files_without_local_paths(tmp_path):
    runs = tmp_path / "runs"
    make_run(runs, "syn-e01-r1")
    out = tmp_path / "analysis"
    analyze.main([str(runs / "syn-e01-r1"), "--out", str(out)])
    data = tmp_path / "data"
    assert report.main([str(out), "--out", str(data)]) == 0
    with open(data / "runs.csv") as f:
        rows = list(csv.DictReader(f))
    assert [r["run_id"] for r in rows] == ["syn-e01-r1"]
    doc = json.loads((data / "runs.json").read_text())
    assert doc["label"] == "synthetic_or_development"
    assert str(tmp_path) not in (data / "runs.json").read_text()
    assert (data / "cases.json").exists() and "| Run |" in (data / "tables.md").read_text()


def test_numbers_round_the_same_way_on_both_sides_of_a_thousand():
    assert report._cell(999.96) == "1,000.0" and report._cell(1000.2) == "1,000.2"
    assert report._cell(2672.11) == "2,672.1" and report._cell(52.43) == "52.4" and report._cell(2.098) == "2.10"
    assert report._cell(1_754_696.0) == "1,754,696"
