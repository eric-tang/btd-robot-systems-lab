"""Per-run and across-run summaries (protocol.md §5).

Timestamps and durations are float64 nanoseconds; NaN marks missing data.
Percentiles use the empirical inverse CDF, so every reported percentile is a value
that was actually observed, never an interpolation between samples.
"""
import numpy as np

_QUANTILES = {"p50": 0.50, "p99": 0.99, "p99_9": 0.999}


def summarize(values):
    """Summary of one run: count, missing count, mean, p50/p99/p99.9 and max."""
    values = np.asarray(values, dtype=float)
    valid = values[~np.isnan(values)]
    out = {"n": int(valid.size), "n_missing": int(values.size - valid.size)}
    if valid.size == 0:
        out.update({k: float("nan") for k in ("mean", *_QUANTILES, "max")})
        return out
    out["mean"] = float(valid.mean())
    for name, q in _QUANTILES.items():
        out[name] = float(np.quantile(valid, q, method="inverted_cdf"))
    out["max"] = float(valid.max())
    return out


def across_runs(runs, keys):
    """Median and min-max range of per-run statistics. Each run counts once; cycles are never pooled."""
    out = {}
    for key in keys:
        per_run = np.array([run[key] for run in runs], dtype=float)
        out[key] = {
            "median": float(np.median(per_run)),
            "min": float(per_run.min()),
            "max": float(per_run.max()),
        }
    return out


def ccdf(values):
    """Sorted values and the fraction of samples at or above each, for log-scale tail plots."""
    x = np.sort(np.asarray(values, dtype=float))
    x = x[~np.isnan(x)]
    p = (x.size - np.arange(x.size)) / x.size
    return x, p


def thin_ccdf(x, p, keep_tail=1000, points=2000):
    """Fewer points for drawing a tail plot, with the tail exact.

    The keep_tail largest values are all kept. Below them, points are kept at log-spaced
    ranks, so consecutive kept probabilities differ by well under 1 % on the log axis. Every
    returned point is one of the exact (x, p) points; nothing is interpolated.
    """
    n = x.size
    if n <= keep_tail + points:
        return x, p
    # rank = n - index; rank n is the smallest value, so the first point is always kept
    ranks = np.unique(np.rint(np.geomspace(keep_tail, n, points)).astype(int))
    idx = np.union1d(n - ranks, np.arange(n - keep_tail, n))
    return x[idx], p[idx]
