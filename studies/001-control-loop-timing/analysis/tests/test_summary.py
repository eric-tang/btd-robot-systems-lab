"""Per-run and across-run summaries (protocol.md §5). All inputs here are synthetic."""
import math

import numpy as np

from study001_analysis.summary import across_runs, ccdf, summarize, thin_ccdf


def test_percentiles_are_observed_values_not_interpolated():
    values = np.arange(1, 1001, dtype=float)  # 1..1000

    s = summarize(values)

    assert s["p50"] == 500
    assert s["p99"] == 990
    assert s["p99_9"] == 999
    assert s["max"] == 1000
    assert s["n"] == 1000


def test_percentile_never_falls_between_samples():
    s = summarize(np.array([10.0, 20.0, 30.0, 1000.0]))

    assert s["p50"] in (10.0, 20.0, 30.0, 1000.0)
    assert s["p99"] == 1000.0


def test_missing_values_are_counted_not_dropped_silently():
    s = summarize(np.array([1.0, np.nan, 2.0, np.nan]))

    assert s["n"] == 2
    assert s["n_missing"] == 2
    assert s["max"] == 2.0


def test_mean_is_reported_alongside_the_tail():
    s = summarize(np.array([1.0, 1.0, 1.0, 97.0]))

    assert s["mean"] == 25.0


def test_empty_input_gives_nan_statistics_and_zero_count():
    s = summarize(np.array([np.nan]))

    assert s["n"] == 0
    assert s["n_missing"] == 1
    assert math.isnan(s["p50"]) and math.isnan(s["max"])


def test_across_runs_reports_median_and_range_of_per_run_statistics():
    runs = [{"p99": 10.0}, {"p99": 30.0}, {"p99": 20.0}]

    agg = across_runs(runs, keys=["p99"])

    assert agg["p99"] == {"median": 20.0, "min": 10.0, "max": 30.0}


def test_across_runs_does_not_pool_cycles():
    # Pooling would weight the long run; across_runs must treat each run as one observation.
    runs = [{"max": 5.0}, {"max": 5.0}, {"max": 500.0}]

    agg = across_runs(runs, keys=["max"])

    assert agg["max"]["median"] == 5.0


def test_ccdf_gives_fraction_of_samples_at_or_above_each_value():
    x, p = ccdf(np.array([3.0, 1.0, np.nan, 2.0]))

    np.testing.assert_array_equal(x, [1.0, 2.0, 3.0])
    np.testing.assert_allclose(p, [1.0, 2 / 3, 1 / 3])


def test_thinning_leaves_a_small_tail_plot_unchanged():
    x, p = ccdf(np.arange(1.0, 501.0))
    tx, tp = thin_ccdf(x, p, keep_tail=1000, points=2000)
    assert np.array_equal(tx, x) and np.array_equal(tp, p)


def test_thinning_keeps_the_exact_tail_and_a_close_bulk():
    rng = np.random.default_rng(1)
    x, p = ccdf(rng.lognormal(4, 1, 600_000))
    tx, tp = thin_ccdf(x, p, keep_tail=1000, points=2000)
    assert tx.size <= 1000 + 2000 + 2
    assert np.array_equal(tx[-1000:], x[-1000:]) and np.array_equal(tp[-1000:], p[-1000:])
    assert tx[0] == x[0] and tp[0] == 1.0
    idx = np.searchsorted(x, tx)                      # every kept point is an exact point
    assert np.array_equal(p[idx], tp)
    assert np.all(np.diff(tx) >= 0) and np.all(np.diff(tp) < 0)
    bulk = tp[:-1000]                                 # below the exact tail
    assert np.max(bulk[:-1] / bulk[1:]) <= 1.01       # no visible step in log probability
