"""Verdict rules (protocol.md §2 and §5 "Verdict rules"). Every input is synthetic: per-run
results reduced to the fields each rule reads. Times in ns."""
import copy

import pytest

from study001_analysis import hypotheses as hy

US = 1_000
T = 1_000_000
CASES = ["e00", "e01", "e02", "e03a", "e03b", "e04d500", "e04d900", "e04d1500", "o1"]


def put(d, dotted, value):
    keys = dotted.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def run(case, i, **fields):
    r = {"run_id": f"{case}-r{i}", "config": {"case": case}, "usable": True, "problems": [], "notes": []}
    for k, v in fields.items():
        put(r, k.replace("__", "."), v)
    return r


def baseline():
    """Five runs per case whose values satisfy every prediction."""
    runs = []
    for i in range(1, 6):
        common = dict(loop_policy="SCHED_OTHER", fifo_warning_logged=True, agreement__cpu_agreement=1.0,
                      v1__start_interval__mean=T + 2, v1__interval_deviation__p99=10 * US,
                      v1__interval_deviation__p99_9=20 * US, v1__execution__p99=8 * US,
                      v1__execution__p99_9=12 * US, counts__misses=0, counts__dropped_releases=0,
                      counts__v2_sleeps=600_000, counts__miss_unknown=10,
                      v3__diagnostics__cm_max_level=0, v3__diagnostics__max_mean_error_hz=0.5)
        runs += [
            run("e00", i, **common, v1__read__p50=301 * US,
                v3__snapshot={"OneJoint.stats/read_cycle/execution_time/average": 302.0}),
            run("e01", i, **{**common, "counts__misses": 1}, v2__wakeup_latency__p50=58 * US,
                v2__scheduling_delay__p99_9=10 * US,
                idle_split__deep__p50=200 * US, idle_split__shallow__p50=55 * US,
                idle_split__deep_share=0.07, idle_split__shallow_share=0.93),
            run("e02", i, **{**common, "counts__misses": 3, "v3__diagnostics__max_mean_error_hz": 2.0},
                v2__wakeup_latency__p50=20 * US, v2__scheduling_delay__p99_9=150 * US),
            run("e03a", i, **{**common, "loop_policy": "SCHED_FIFO"}, v2__wakeup_latency__p50=18 * US,
                v2__release_lag__p99_9=40 * US,
                idle_split__deep__p50=160 * US, idle_split__shallow__p50=12 * US,
                idle_split__deep_share=0.05, idle_split__shallow_share=0.95),
            run("e03b", i, **{**common, "loop_policy": "SCHED_FIFO"}, v2__release_lag__p99_9=70 * US),
            run("e04d500", i, **{**common, "counts__misses": 1}),
            run("e04d900", i, **{**common, "counts__misses": 40, "counts__dropped_releases": 40}),
            run("e04d1500", i, **{**common, "counts__misses": 600_000 - 10,
                                  "counts__dropped_releases": 300_000, "counts__v2_sleeps": 300_000,
                                  "counts__miss_unknown": 0, "v1__start_interval__mean": 2 * T + 5,
                                  "v3__diagnostics__cm_max_level": 2}),
            run("o1", i, **{**common, "v1__interval_deviation__p99": 10.5 * US}),
        ]
    for r in runs:
        if r["config"]["case"] == "e04d1500":
            r["counts"]["misses"] = r["counts"]["v2_sleeps"] - r["counts"]["miss_unknown"]
    return runs


def edit(runs, case, dotted, value, which=None):
    runs = copy.deepcopy(runs)
    for r in runs:
        if r["config"]["case"] == case and (which is None or r["run_id"].endswith(f"-r{which}")):
            put(r, dotted, value)
    return runs


def verdicts(runs):
    return {k: v["verdict"] for k, v in hy.evaluate(runs).items()}


def test_baseline_supports_every_hypothesis_and_passes_every_check():
    v = verdicts(baseline())
    for h in ("H1a", "H1b", "H1c", "H2", "H3", "H4"):
        assert v[h] == "supported", h
    for c in ("E00_read_v1", "E00_read_v3", "cpu_agreement", "O1_overhead"):
        assert v[c] == "pass", c


def test_every_verdict_carries_its_values_and_rule():
    out = hy.evaluate(baseline())
    for name, entry in out.items():
        assert set(entry) >= {"verdict", "values", "rule"}, name
    assert out["H1b"]["values"]["difference_us"] == pytest.approx(40.0)


# ---------- H1 ----------

def test_h1a_any_other_policy_in_a_default_case_is_not_supported():
    assert verdicts(edit(baseline(), "e02", "loop_policy", "SCHED_FIFO", which=3))["H1a"] == "not supported"


def test_h1b_outside_20_to_60_us_is_not_supported():
    assert verdicts(edit(baseline(), "e03a", "v2.wakeup_latency.p50", 50 * US))["H1b"] == "not supported"
    assert verdicts(edit(baseline(), "e03a", "v2.wakeup_latency.p50", -10 * US))["H1b"] == "not supported"


def test_h1c_below_20_us_in_either_case_is_not_supported():
    assert verdicts(edit(baseline(), "e03a", "idle_split.deep.p50", 25 * US))["H1c"] == "not supported"


def test_h1c_between_20_and_50_us_is_inconclusive():
    assert verdicts(edit(baseline(), "e01", "idle_split.deep.p50", 90 * US))["H1c"] == "inconclusive"


def test_h1c_with_too_few_deep_wakeups_is_inconclusive():
    assert verdicts(edit(baseline(), "e01", "idle_split.deep_share", 0.005))["H1c"] == "inconclusive"


# ---------- H2 ----------

def test_h2_median_not_lower_under_load_is_not_supported():
    assert verdicts(edit(baseline(), "e02", "v2.wakeup_latency.p50", 60 * US))["H2"] == "not supported"


def test_h2_tail_growing_less_than_tenfold_is_not_supported():
    assert verdicts(edit(baseline(), "e02", "v2.scheduling_delay.p99_9", 90 * US))["H2"] == "not supported"


def test_h2_diagnostics_warning_in_every_run_with_misses_is_not_supported():
    runs = edit(baseline(), "e02", "v3.diagnostics.cm_max_level", 2)
    assert verdicts(runs)["H2"] == "not supported"


def test_h2_one_unflagged_run_with_misses_keeps_the_falsifier_from_holding():
    runs = edit(baseline(), "e02", "v3.diagnostics.cm_max_level", 2)
    runs = edit(runs, "e02", "v3.diagnostics.cm_max_level", 0, which=4)
    assert verdicts(runs)["H2"] == "supported"


def test_h2_a_run_without_misses_makes_the_prediction_fail_but_not_the_falsifier():
    assert verdicts(edit(baseline(), "e02", "counts.misses", 0, which=2))["H2"] == "inconclusive"


def test_h2_mean_error_at_or_above_5_hz_in_two_runs_is_inconclusive():
    runs = edit(baseline(), "e02", "v3.diagnostics.max_mean_error_hz", 5.0, which=1)
    runs = edit(runs, "e02", "v3.diagnostics.max_mean_error_hz", 6.0, which=2)
    assert verdicts(runs)["H2"] == "inconclusive"
    one = edit(baseline(), "e02", "v3.diagnostics.max_mean_error_hz", 6.0, which=2)
    assert verdicts(one)["H2"] == "supported"  # all but at most one run


def test_h2_mean_start_interval_off_by_more_than_1_percent_is_inconclusive():
    runs = edit(baseline(), "e02", "v1.start_interval.mean", 1.02 * T, which=5)
    assert verdicts(runs)["H2"] == "inconclusive"


# ---------- H3 ----------

def test_h3_more_than_twice_the_idle_tail_is_not_supported():
    assert verdicts(edit(baseline(), "e03b", "v2.release_lag.p99_9", 81 * US))["H3"] == "not supported"


# ---------- H4 ----------

def test_h4_flagged_900_us_misses_are_not_supported():
    runs = edit(baseline(), "e04d900", "v3.diagnostics.cm_max_level", 1, which=2)
    assert verdicts(runs)["H4"] == "not supported"


def test_h4_1500_us_not_settling_at_500_hz_is_not_supported():
    runs = edit(baseline(), "e04d1500", "v1.start_interval.mean", 1.5 * T, which=1)
    assert verdicts(runs)["H4"] == "not supported"


def test_h4_900_us_without_drops_in_one_run_is_inconclusive():
    assert verdicts(edit(baseline(), "e04d900", "counts.dropped_releases", 0, which=3))["H4"] == "inconclusive"


def test_h4_900_us_misses_in_1_percent_of_cycles_are_not_occasional():
    assert verdicts(edit(baseline(), "e04d900", "counts.misses", 6_000))["H4"] == "inconclusive"


def test_h4_1500_us_without_an_error_report_is_inconclusive():
    runs = edit(baseline(), "e04d1500", "v3.diagnostics.cm_max_level", 1, which=1)
    assert verdicts(runs)["H4"] == "inconclusive"


def test_h4_500_us_misses_beyond_the_e01_baseline_are_inconclusive():
    assert verdicts(edit(baseline(), "e04d500", "counts.misses", 2, which=1))["H4"] == "inconclusive"


# ---------- instrument checks ----------

def test_e00_read_more_than_10_us_off_fails():
    assert verdicts(edit(baseline(), "e00", "v1.read.p50", 311 * US, which=2))["E00_read_v1"] == "fail"


def test_cpu_agreement_below_99_9_percent_fails():
    runs = edit(baseline(), "e02", "agreement.cpu_agreement", 0.998, which=1)
    assert verdicts(runs)["cpu_agreement"] == "fail"


def test_o1_overhead_above_10_percent_is_flagged():
    runs = edit(baseline(), "o1", "v1.execution.p99", 7 * US)  # E01 is 8 µs: +14%
    assert verdicts(runs)["O1_overhead"] == "flag"


def test_unusable_runs_do_not_enter_any_verdict():
    runs = baseline()
    for i in (1, 2, 3):  # a majority, so a median that included them would move
        runs = edit(runs, "e03a", "v2.wakeup_latency.p50", 500 * US, which=i)
        runs = edit(runs, "e03a", "usable", False, which=i)
    assert verdicts(runs)["H1b"] == "supported"


def test_a_case_without_usable_runs_makes_its_hypotheses_inconclusive():
    runs = [r for r in baseline() if r["config"]["case"] != "e03b"]
    assert verdicts(runs)["H3"] == "inconclusive"


def test_h4_1500_us_more_than_1_percent_from_2_ms_is_not_500_hz():
    runs = edit(baseline(), "e04d1500", "v1.start_interval.mean", 2.03 * T, which=4)
    assert verdicts(runs)["H4"] == "not supported"
    near = edit(baseline(), "e04d1500", "v1.start_interval.mean", 2.015 * T, which=4)
    assert verdicts(near)["H4"] == "supported"
