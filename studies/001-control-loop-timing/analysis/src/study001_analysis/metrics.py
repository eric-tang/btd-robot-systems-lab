"""Per-cycle metrics (protocol.md §1). Times are float64 ns; NaN marks missing data."""
import numpy as np


def start_intervals(start):
    """s[k] - s[k-1]."""
    return np.diff(np.asarray(start, dtype=float))


def count_misses(release, completion, period):
    """Deadline misses (f > r + T) and cycles whose miss status is unknown because data is missing."""
    release = np.asarray(release, dtype=float)
    completion = np.asarray(completion, dtype=float)
    unknown = np.isnan(release) | np.isnan(completion)
    late = completion[~unknown] > release[~unknown] + period
    return int(late.sum()), int(unknown.sum())


def dropped_from_grid(n):
    """Releases skipped by the overrun policy, from jumps in the reconstructed grid index."""
    return int(np.sum(np.diff(np.asarray(n)) - 1))


def dropped_estimate_from_starts(start, period):
    """Estimate of skipped releases from start intervals alone, without the kernel trace.

    An interval rounding to m periods counts as m - 1 skips. Start jitter can bias this,
    so it is always labeled an estimate.
    """
    periods = np.rint(start_intervals(start) / period)
    return int(np.sum(np.maximum(periods - 1, 0)))


def lag_decomposition(release, wakeup, start):
    """Release lag s - r, split into wakeup latency w - r and scheduling delay s - w."""
    r, w, s = (np.asarray(a, dtype=float) for a in (release, wakeup, start))
    return {"release_lag": s - r, "wakeup_latency": w - r, "scheduling_delay": s - w}


def stage_durations(read_enter, read_exit, write_enter, write_exit):
    """Read, update (including controller-manager bookkeeping), write and total execution time."""
    re, rx, we, wx = (np.asarray(a, dtype=float) for a in (read_enter, read_exit, write_enter, write_exit))
    return {"read": rx - re, "update": we - rx, "write": wx - we, "execution": wx - re}
