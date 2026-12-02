"""Reconstruct the controller manager's release grid from kernel timer expiries (protocol.md §1).

The controller manager's wake targets lie on r0 + n*T with integer n, because overrun handling
skips whole periods. The C++ library issues each sleep as a relative clock_nanosleep, so the
kernel's timer expiry e[k] is the target plus a conversion gap g[k] >= 0. That gap is the time
between the library reading the clock and the kernel arming the timer.

The origin is estimated as a low quantile of e - n*T, which assumes the smallest gaps are close to
zero. If every gap carried the same constant offset, it could not be separated from r0. The
reported gap distribution makes that assumption checkable.
"""
from dataclasses import dataclass

import numpy as np

ORIGIN_QUANTILE = 0.001
DISPLACED_FRACTION_OF_PERIOD = 0.25


@dataclass
class GridResult:
    release: np.ndarray    # r[k] in ns; NaN where the expiry is displaced
    n: np.ndarray          # grid index of each expiry
    gap: np.ndarray        # e[k] - r[k] in ns; NaN where displaced
    displaced: np.ndarray  # expiry more than T/4 away from its grid point
    deviation: np.ndarray  # e[k] - n[k]*T - r0, ns
    ok: bool               # False if two expiries map to the same grid point


def reconstruct_release_grid(expiry, period):
    e = np.asarray(expiry, dtype=float)
    n = np.rint((e - e[0]) / period).astype(np.int64)
    offsets = e - n * period

    # Two passes: a median is robust to displaced expiries; the low quantile is then taken only
    # over expiries close to the grid, so displaced ones cannot pull the origin.
    limit = DISPLACED_FRACTION_OF_PERIOD * period
    rough = np.median(offsets)
    near = offsets[np.abs(offsets - rough) <= limit]
    r0 = np.quantile(near, ORIGIN_QUANTILE, method="inverted_cdf")

    deviation = offsets - r0
    displaced = np.abs(deviation) > limit
    release = np.where(displaced, np.nan, r0 + n * period)
    ok = bool(np.all(np.diff(n) > 0))
    return GridResult(release=release, n=n, gap=e - release, displaced=displaced,
                      deviation=deviation, ok=ok)
