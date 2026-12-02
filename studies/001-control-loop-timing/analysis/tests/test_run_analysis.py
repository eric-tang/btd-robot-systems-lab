"""Per-run analysis (protocol.md §5) against a synthetic run with known answers ("E00 synthetic").

Every input is synthetic (tests/synthrun.py); nothing here is a measurement.
"""
import json

import numpy as np
import pytest

from study001_analysis import run as ra
from synthrun import LOST_RECORD, NO_READ, T, make_run


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory):
    d, truth = make_run(tmp_path_factory.mktemp("runs"))
    result, arrays = ra.analyze_run(d)
    return d, truth, result, arrays


def obs(values, q):
    return float(np.quantile(np.asarray(values, float), q, method="inverted_cdf"))


# ---------- whole-run answers ----------

def test_synthetic_run_is_usable(synthetic):
    _, _, res, _ = synthetic
    assert res["problems"] == [] and res["usable"]


def test_counts_cycles_in_the_window_only(synthetic):
    _, truth, res, _ = synthetic
    c = res["counts"]
    assert c["v1_cycles"] == truth["ns"].size - 1          # one probe record lost
    assert c["probe_records_missing"] == 1
    assert c["no_read"] == 1
    assert c["v2_sleeps"] == truth["ns"].size
    assert c["v2_joined"] == truth["ns"].size - 2          # lost record and no-read cycle stay unknown
    assert c["displaced"] == 0 and c["grid_ok"] is True


def test_dropped_releases_and_misses(synthetic):
    _, _, res, _ = synthetic
    c = res["counts"]
    assert c["dropped_releases"] == 2
    assert c["dropped_releases_estimate_v1"] == 2          # the lost record is not taken for a drop
    assert c["misses"] == 1
    assert c["miss_unknown"] == 2


def test_release_lag_and_its_split_reproduce_the_construction(synthetic):
    # Kernel-only measures: the cycle whose probe record was lost still has them.
    _, truth, res, arrays = synthetic
    wl, sd = truth["wakeup_latency"], truth["scheduling_delay"]
    for name, values in (("wakeup_latency", wl), ("scheduling_delay", sd), ("release_lag", wl + sd)):
        for q, key in ((0.5, "p50"), (0.99, "p99"), (0.999, "p99_9")):
            assert res["v2"][name][key] == obs(values, q), (name, key)
        assert res["v2"][name]["max"] == values.max()
    assert np.nansum(arrays["release_lag"]) == (wl + sd).sum()


def test_response_time_is_completion_minus_release(synthetic):
    _, truth, res, _ = synthetic
    known = ~truth["lost"] & ~truth["no_read"]
    resp = (truth["completion"] - truth["release"])[known]
    assert res["v2"]["response"]["max"] == resp.max()
    assert res["v2"]["response"]["p50"] == obs(resp, 0.5)


def test_conversion_gap_and_timer_slack(synthetic):
    _, _, res, _ = synthetic
    assert res["v2"]["conversion_gap"]["max"] == 0
    assert res["v2"]["timer_slack"]["p50"] == 50_000


def test_v1_measures(synthetic):
    _, truth, res, _ = synthetic
    known = ~truth["lost"]
    assert res["v1"]["execution"]["max"] == truth["execution"][known].max()
    assert res["v1"]["execution"]["n_missing"] == 1        # the no-read cycle has no start
    assert res["v1"]["read"]["p50"] == 1_000
    assert res["v1"]["update"]["p50"] == 5_000
    # start intervals: consecutive records only, never across the lost record
    starts, ns = truth["start"][known].astype(float), truth["ns"][known]
    starts[ns == NO_READ] = np.nan
    # excluded: the interval spanning the lost record, and the two touching the no-read cycle
    assert res["v1"]["start_interval"]["n"] == ns.size - 1 - 1 - 2
    # Intervals across a dropped release are real (about 2T) and count; only the one spanning
    # the lost record is excluded.
    spans_lost = (ns[:-1] < LOST_RECORD) & (ns[1:] > LOST_RECORD)
    assert res["v1"]["interval_deviation"]["max"] == np.nanmax(abs(np.diff(starts)[~spans_lost] - T))
    assert res["v1"]["interval_deviation"]["max"] >= T  # a dropped release is visible in V1


def test_v1_and_v2_agree_on_start_and_cpu(synthetic):
    _, _, res, _ = synthetic
    assert res["agreement"]["start_proxy_minus_kernel"]["p50"] == 3_000
    assert res["agreement"]["start_proxy_minus_kernel"]["max"] == 3_000
    assert res["agreement"]["cpu_agreement"] == 1.0


def test_wakeup_latency_split_by_preceding_idle_state(synthetic):
    _, truth, res, _ = synthetic
    split = res["idle_split"]
    assert split["deep"]["p50"] == 200_000
    assert split["shallow"]["p50"] == 50_000
    assert split["deep_share"] == pytest.approx(truth["deep"].mean())
    assert split["not_idle"]["n"] == 0


def test_core_type_shares(synthetic):
    _, truth, res, _ = synthetic
    known = ~truth["lost"]
    lp = (truth["cpu"][known] == 12).mean()
    assert res["core_types"]["low_power_efficiency"] == pytest.approx(lp)
    assert res["core_types"]["performance"] == pytest.approx(1 - lp)
    assert res["core_types"]["efficiency"] == 0


def test_migrations_count_cpu_changes_between_consecutive_records(synthetic):
    _, truth, res, _ = synthetic
    known = ~truth["lost"]
    cpu, ns = truth["cpu"][known], truth["ns"][known]
    spans_lost = (ns[:-1] < LOST_RECORD) & (ns[1:] > LOST_RECORD)
    assert res["counts"]["migrations"] == int(np.sum((np.diff(cpu) != 0) & ~spans_lost))


def test_v3_snapshot_and_diagnostics_in_the_window(synthetic):
    _, _, res, _ = synthetic
    assert res["v3"]["snapshot"]["OneJoint.stats/read_cycle/periodicity/average"] == 1000.01
    diag = res["v3"]["diagnostics"]
    assert diag["messages"] == 4
    assert diag["levels"]["controller_manager: Controller Manager Activity"] == {"0": 3, "1": 1}
    assert diag["cm_max_level"] == 1          # the other status's ERROR does not count
    assert diag["max_mean_error_hz"] == 3.25  # the warmup message's 500 Hz error does not count


def test_scheduling_policy_and_the_fifo_warning_are_reported(synthetic):
    _, _, res, _ = synthetic
    assert res["loop_policy"] == "SCHED_OTHER"
    assert res["fifo_warning_logged"] is True


def test_result_is_json_serialisable(synthetic):
    _, _, res, _ = synthetic
    json.dumps(res, allow_nan=True)


# ---------- refusals ----------

def test_a_probe_run_that_is_not_final_is_not_usable(tmp_path):
    d, _ = make_run(tmp_path)
    info = (d / "probe-info.txt").read_text().replace("status=final", "status=running")
    (d / "probe-info.txt").write_text(info)
    res, _ = ra.analyze_run(d)
    assert not res["usable"] and any("status" in p for p in res["problems"])


def test_a_traced_case_without_its_trace_is_not_usable(tmp_path):
    d, _ = make_run(tmp_path)
    (d / "trace-report.txt.gz").unlink()
    res, _ = ra.analyze_run(d)
    assert not res["usable"] and any("trace" in p for p in res["problems"])
    assert res["v1"]["execution"]["n"] > 0  # V1 is still reported


def test_a_run_that_did_not_complete_is_not_usable(tmp_path):
    d, _ = make_run(tmp_path)
    run = json.loads((d / "run.json").read_text())
    run["status"] = "refused"
    (d / "run.json").write_text(json.dumps(run))
    res, _ = ra.analyze_run(d)
    assert not res["usable"]


# ---------- pieces ----------

def test_core_type_map_separates_low_power_e_cores_by_maximum_frequency():
    topo = {"core_types": {"cpu_core": [0, 1], "cpu_atom": [2, 3, 4]},
            "max_freq_khz": {"2100000": [4], "3800000": [2, 3], "4900000": [0, 1]}}
    assert ra.core_type_map(topo) == {0: "performance", 1: "performance", 2: "efficiency",
                                      3: "efficiency", 4: "low_power_efficiency"}


def test_core_type_map_without_a_slower_atom_group_has_no_low_power_class():
    topo = {"core_types": {"cpu_core": [0], "cpu_atom": [1, 2]},
            "max_freq_khz": {"3800000": [1, 2], "4900000": [0]}}
    assert set(ra.core_type_map(topo).values()) == {"performance", "efficiency"}


def test_stats_snapshot_parses_name_value_pairs():
    text = "header:\n  frame_id: ''\nstatistics:\n- name: a/b\n  value: 1.5\n- name: c\n  value: 2.0e-07\n"
    assert ra.parse_stats_snapshot(text) == {"a/b": 1.5, "c": 2.0e-07}


def test_v2_coverage_is_the_share_of_the_window_the_trace_spans(synthetic):
    _, truth, res, _ = synthetic
    first, last = truth["release"][0], truth["release"][-1]
    window = truth["t1"] - 10_000_000_000  # synthrun.T0
    assert res["counts"]["v2_window_coverage"] == pytest.approx((last - first + T) / window)


def test_arrays_carry_absolute_release_times_for_the_timeline(synthetic):
    _, truth, _, arrays = synthetic
    assert np.array_equal(arrays["release"], truth["release"].astype(float))
