"""Release-grid reconstruction from kernel timer expiries (protocol.md §1).

The controller manager's targets lie on r0 + n*T. Each kernel expiry is the target plus a
non-negative conversion gap. All inputs here are synthetic.
"""
import numpy as np

from study001_analysis.grid import reconstruct_release_grid

T = 1_000_000.0  # 1 ms in ns
R0 = 5_000_123.0


def expiries(n, gaps):
    return R0 + np.asarray(n, dtype=float) * T + np.asarray(gaps, dtype=float)


def test_recovers_exact_targets_when_smallest_gap_is_zero():
    n = np.arange(6)
    gaps = [3000, 0, 2500, 4000, 3100, 2900]

    g = reconstruct_release_grid(expiries(n, gaps), T)

    assert g.ok
    np.testing.assert_array_equal(g.release, R0 + n * T)
    np.testing.assert_array_equal(g.gap, gaps)


def test_skipped_periods_appear_as_jumps_in_n():
    n = [0, 1, 3, 4, 7]

    g = reconstruct_release_grid(expiries(n, [0, 10, 20, 0, 5]), T)

    np.testing.assert_array_equal(g.n, n)


def test_displaced_expiry_gets_no_release_value():
    # Thread preempted between reading the clock and arming the timer: expiry 0.4 T late.
    n = np.arange(6)
    gaps = [0, 100, 0.4 * T, 50, 0, 20]

    g = reconstruct_release_grid(expiries(n, gaps), T)

    assert g.ok
    assert np.isnan(g.release[2])
    assert g.displaced.tolist() == [False, False, True, False, False, False]
    np.testing.assert_array_equal(np.delete(g.release, 2), R0 + np.delete(n, 2) * T)


def test_displacement_beyond_half_period_does_not_corrupt_the_origin():
    # 0.7 T late rounds to the next grid point and looks 0.3 T early; it must be flagged,
    # and must not drag the origin estimate down.
    n = np.arange(8)
    gaps = [0, 10, 20, 0.7 * T, 0, 15, 5, 0]

    g = reconstruct_release_grid(expiries(n, gaps), T)

    assert g.displaced[3]
    assert g.release[0] == R0


def test_not_ok_when_two_sleeps_map_to_the_same_grid_point():
    e = np.array([R0, R0 + T, R0 + T + 1000, R0 + 2 * T])

    g = reconstruct_release_grid(e, T)

    assert not g.ok


# Dropped releases from the grid (RESULTS.md, "Exclusions, unknowns and denominators"). These pin the behaviour of the frozen analysis at
# the edges, so its limits can be stated; they are not new features.
from study001_analysis.metrics import dropped_from_grid  # noqa: E402


def test_dropped_total_survives_a_mid_run_expiry_that_rounds_into_a_skipped_slot():
    # True slots 0 1 2 4 5 (slot 3 dropped). The expiry of slot 2 is 0.7 T late and rounds to 3:
    # the dropped slot is misplaced, but the total, n[last] - n[first] + 1 - sleeps, is unchanged.
    g = reconstruct_release_grid(expiries([0, 1, 2, 4, 5], [0, 10, 0.7 * T, 0, 5]), T)
    assert g.ok and g.displaced[2]
    assert dropped_from_grid(g.n) == 1


def test_a_last_expiry_more_than_half_a_period_late_adds_one_drop():
    # Nothing follows it to collide with, so the error is silent but bounded by one per run end.
    g = reconstruct_release_grid(expiries([0, 1, 2, 3], [0, 10, 5, 0.6 * T]), T)
    assert g.ok and g.displaced[3]
    assert dropped_from_grid(g.n) == 1  # truth: 0


def test_a_first_expiry_more_than_half_a_period_late_makes_the_grid_fail():
    g = reconstruct_release_grid(expiries([0, 1, 2, 3], [0.6 * T, 10, 5, 0]), T)
    assert not g.ok


def test_a_gap_of_about_one_period_aliases_silently():
    # Preempted for 1.1 T between reading the clock and arming the timer: the cycle of slot 1 runs
    # at about slot 2, and the controller then skips slot 2. The expiry lands 0.1 T after slot 2,
    # so it is taken as slot 2, on time, and nothing is flagged. The drop total is still right
    # (the dropped slot is misplaced), but one late start, and probably one miss, is lost.
    # Expiries alone cannot reveal this; only its rate can be bounded (RESULTS.md, "Silent aliasing").
    g = reconstruct_release_grid(expiries([0, 1, 3, 4], [0, 1.1 * T, 0, 10]), T)
    assert g.ok and not g.displaced.any()
    assert g.n.tolist() == [0, 2, 3, 4]
    assert dropped_from_grid(g.n) == 1  # it reports slot 1 dropped; the truth is slot 2
