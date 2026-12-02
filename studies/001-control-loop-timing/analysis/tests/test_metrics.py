"""Per-cycle metrics (protocol.md §1). All inputs here are synthetic."""
import numpy as np

from study001_analysis.metrics import (
    count_misses,
    dropped_estimate_from_starts,
    dropped_from_grid,
    lag_decomposition,
    stage_durations,
    start_intervals,
)

T = 1_000_000.0


def test_start_interval_is_difference_of_consecutive_starts():
    np.testing.assert_array_equal(start_intervals(np.array([0.0, 1.0e6, 2.3e6])), [1.0e6, 1.3e6])


def test_late_start_that_finishes_in_time_is_not_a_miss():
    release = np.array([0.0])
    completion = np.array([0.9 * T])  # started late, but finished before r + T

    misses, unknown = count_misses(release, completion, T)

    assert (misses, unknown) == (0, 0)


def test_completion_after_deadline_is_a_miss_and_missing_data_is_unknown():
    release = np.array([0.0, T, 2 * T, np.nan])
    completion = np.array([0.5 * T, 2.1 * T, 3.0 * T, 4.5 * T])

    misses, unknown = count_misses(release, completion, T)

    assert misses == 1  # exactly at the deadline (3.0 T) is not late
    assert unknown == 1


def test_dropped_releases_counted_from_grid_jumps():
    assert dropped_from_grid(np.array([0, 1, 3, 4, 7])) == 3


def test_dropped_estimate_from_starts_counts_whole_skipped_periods():
    s = np.cumsum([0.0, T, 2 * T, 1.1 * T, 3.05 * T])

    assert dropped_estimate_from_starts(s, T) == 3


def test_dropped_estimate_ignores_jitter_below_one_and_a_half_periods():
    s = np.cumsum([0.0, 1.4 * T, 0.6 * T, T])

    assert dropped_estimate_from_starts(s, T) == 0


def test_release_lag_splits_into_wakeup_latency_and_scheduling_delay():
    r = np.array([0.0, T])
    w = np.array([50e3, T + 10e3])
    s = np.array([60e3, T + 400e3])

    d = lag_decomposition(r, w, s)

    np.testing.assert_array_equal(d["release_lag"], [60e3, 400e3])
    np.testing.assert_array_equal(d["wakeup_latency"], [50e3, 10e3])
    np.testing.assert_array_equal(d["scheduling_delay"], [10e3, 390e3])


def test_stage_durations_from_probe_timestamps():
    d = stage_durations(
        read_enter=np.array([0.0]),
        read_exit=np.array([300e3]),
        write_enter=np.array([340e3]),
        write_exit=np.array([345e3]),
    )

    assert d["read"][0] == 300e3
    assert d["update"][0] == 40e3  # includes controller-manager bookkeeping
    assert d["write"][0] == 5e3
    assert d["execution"][0] == 345e3
