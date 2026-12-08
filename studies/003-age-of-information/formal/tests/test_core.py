"""Formal core tests on analytical fixtures (no recording). PROTOCOL.md section 8."""
import itertools

import numpy as np
import pytest

import core
import derive_predictions as dp
import metrics
from core import CONFIGS, ORDERS, Stage, Transport, simulate

H = 20000
W = core.W
ALL_OFFSETS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 20, 25)


def ages_ms(run, lo=W[0], hi=W[1]):
    sel = (run.rx["tick"] >= lo) & (run.rx["tick"] < hi)
    return run.rx_age()[sel] / 10


def all_runs():
    for cid, offs, order in itertools.chain(
            ((c, o, "spec") for c in CONFIGS for o in ALL_OFFSETS),
            ((c, 0, od) for c in CONFIGS for od in ("rx_first", "start_first"))):
        yield cid, offs, order, simulate(CONFIGS[cid].source, offs, H, order)


@pytest.fixture(scope="module")
def runs():
    return list(all_runs())


# ------------------------------------------------------------------ known schedules

def test_zero_delay_aligned_is_fresh():
    r = simulate(Transport(10, (0,)), 0, H)
    assert np.all(r.rx_age() == 0)


@pytest.mark.parametrize("k", range(1, 10))
def test_zero_delay_age_is_one_minus_phase(k):
    r = simulate(Transport(10, (0,)), k, H)
    assert np.all(ages_ms(r) * 10 == 10 - k)


def test_zero_delay_receiver_first_costs_one_ms():
    r = simulate(Transport(10, (0,)), 0, H, "rx_first")
    assert np.all(ages_ms(r) == 1.0)


def test_offsets_apply_modulo_period():
    a = simulate(Transport(10, (40,)), 25, H)
    b = simulate(Transport(10, (40,)), 5, H)
    assert np.array_equal(a.obs["capture"], b.obs["capture"])
    assert a.obs["capture"][0] == 5


def test_fixed_4ms():
    r = simulate(Transport(10, (40,)), 0, H)
    assert np.all(ages_ms(r) == 4.0)


def test_alternating_holds_16_and_4_ms_and_matches_fixed_mean():
    alt = simulate(Transport(100, (50, 110)), 0, H)
    d8 = simulate(Transport(100, (80,)), 0, H)
    caps = alt.obs["capture"][alt.rx["held"]]
    sel = (alt.rx["tick"] >= 1050) & (alt.rx["tick"] < 1250)
    assert np.sum(caps[sel] == 1000) == 16 and np.sum(caps[sel] == 1100) == 4
    assert ages_ms(alt).mean() == ages_ms(d8).mean() == 12.5
    assert ages_ms(alt).max() == 20 and ages_ms(d8).max() == 17


def test_fifo_100_s80_and_s79():
    a = simulate(Stage(100, 80, "fifo"), 0, H)
    b = simulate(Stage(100, 79, "fifo"), 1, H)
    assert ages_ms(a).mean() == 12.5 and ages_ms(a).max() == 17
    assert abs(ages_ms(b).mean() - 12.4) < 1e-12


def test_fifo_200_increments_3ms_per_completion():
    r = simulate(Stage(50, 80, "fifo"), 0, H)
    d = r.obs["arrival"] >= 0
    lag = (r.obs["arrival"] - r.obs["capture"])[d]
    assert np.all(lag == 80 + 30 * np.arange(d.sum()))


def test_fifo_200_backlog_formula():
    r = simulate(Stage(50, 80, "fifo"), 0, H)
    t_ms = r.rx["tick"] // 10
    assert np.all(r.rx["waiting"] == t_ms // 5 - t_ms // 8)


def test_latest_s80_cycle_and_start_first_variant():
    def cycle(order):
        r = simulate(Stage(50, 80, "latest"), 0, H, order)
        d = r.obs["arrival"] >= 0
        a = r.obs["arrival"][d]
        lag = (r.obs["arrival"] - r.obs["capture"])[d][(a >= 480) & (a < 880)] // 10
        return list(lag)
    assert cycle("spec") == [8, 11, 9, 12, 10]
    assert cycle("start_first") == [13, 11, 9, 12, 10]


def test_latest_s79_waits_cover_0_to_49_ticks_once_per_cycle():
    r = simulate(Stage(50, 79, "latest"), 0, H)
    s = r.obs["start"] >= 0
    waits = (r.obs["start"] - r.obs["capture"])[s]
    starts = r.obs["start"][s]
    one = waits[(starts >= 0) & (starts < 3950)]
    assert sorted(one) == list(range(50))


def test_idle_server_starts_capture_at_capture_tick_in_every_order():
    for order in ORDERS:
        r = simulate(Stage(100, 80, "fifo"), 0, H, order)
        s = r.obs["start"] >= 0
        assert np.array_equal(r.obs["start"][s], r.obs["capture"][s])


def test_startup_and_incomplete():
    r = simulate(Transport(10, (40,)), 0, 100)
    assert np.all(r.rx["held"][r.rx["tick"] < 40] == -1)
    late = r.obs["capture"] >= 60
    assert np.all(r.obs["arrival"][late] == -1)
    assert metrics.flow(r, 0, 100)["in_system_end"] == late.sum()


def test_unknown_order_or_policy_rejected():
    with pytest.raises(ValueError):
        simulate(Transport(10, (0,)), 0, 100, "nope")
    with pytest.raises(ValueError):
        simulate(Stage(50, 80, "lifo"), 0, 100)


# ------------------------------------------------------------------ invariants over the whole matrix

def test_causal_order_and_no_future_samples(runs):
    for cid, off, order, r in runs:
        o = r.obs
        d = o["arrival"] >= 0
        assert np.all(o["arrival"][d] >= o["capture"][d]), cid
        st = o["start"] >= 0
        assert np.all(o["start"][st] >= o["capture"][st]), cid
        assert np.all(o["arrival"][st & d] >= o["start"][st & d]), cid
        u = o["first_consumed"] >= 0
        assert np.all(o["first_consumed"][u] >= o["arrival"][u]), cid
        h = r.rx["held"] >= 0
        assert np.all(o["capture"][r.rx["held"][h]] <= r.rx["tick"][h]), cid


def test_in_order_delivery_and_no_reorder(runs):
    for cid, off, order, r in runs:
        d = r.obs["arrival"] >= 0
        assert np.all(np.diff(r.obs["arrival"][d]) >= 0), cid
        assert np.all(np.diff(r.obs["capture"][d]) > 0), cid


def test_latest_waiting_bounded_and_no_preemption(runs):
    for cid, off, order, r in runs:
        src = CONFIGS[cid].source
        if isinstance(src, Stage):
            d = r.obs["arrival"] >= 0
            assert np.all(r.obs["arrival"][d] - r.obs["start"][d] == src.service), cid
            assert not np.any((r.obs["start"] >= 0) & (r.obs["discard_tick"] >= 0)), cid
            if src.policy == "latest":
                assert r.rx["waiting"].max() <= 1, cid


def test_conservation_on_every_window(runs):
    for cid, off, order, r in runs:
        for lo, hi in ((W[0], W[1]), (0, H), (3110, 6000), (1234, 5678)):
            f = metrics.flow(r, lo, hi)
            assert (f["in_system_start"] + f["captured"]
                    == f["delivered"] + f["discarded"] + f["in_system_end"]), (cid, lo, hi)


def test_receiver_holds_an_observation_throughout_window(runs):
    for cid, off, order, r in runs:
        sel = (r.rx["tick"] >= W[0]) & (r.rx["tick"] < W[1])
        assert np.all(r.rx["held"][sel] >= 0), cid


def test_core_schedules_equal_independent_derivation(runs):
    for cid, off, order, r in runs:
        caps, arrs = dp.schedule(dp.CONFIGS[cid], off, order)
        d = r.obs["arrival"] >= 0
        assert np.array_equal(r.obs["capture"][d], caps), (cid, off, order)
        assert np.array_equal(r.obs["arrival"][d], arrs), (cid, off, order)


def test_receiver_ages_equal_independent_derivation(runs):
    for cid, off, order, r in runs:
        caps, arrs = dp.schedule(dp.CONFIGS[cid], off, order)
        _, age, _ = dp.receiver_ages(caps, arrs, order)
        assert np.array_equal(ages_ms(r) * 10, age), (cid, off, order)


def test_continuous_mean_equals_derivation(runs):
    for cid, off, order, r in runs:
        caps, arrs = dp.schedule(dp.CONFIGS[cid], off, order)
        assert abs(metrics.continuous_mean_ms(r, *W) - dp.continuous_mean_ms(caps, arrs)) < 1e-9


def test_reversed_pattern_matches_derivation():
    for off in ALL_OFFSETS:
        r = simulate(core.ALT_REVERSED.source, off, H)
        caps, arrs = dp.schedule(dp.SENS_ALT_REVERSED, off)
        d = r.obs["arrival"] >= 0
        assert np.array_equal(r.obs["arrival"][d], arrs)


# ------------------------------------------------------------------ estimators and decomposition

def ramp(v=2.0):
    t = np.arange(H) * core.TICK
    return {"q": v * t, "qd": np.full(H, v)}


def test_timestamp_exact_on_constant_velocity():
    rec = ramp()
    r = simulate(Transport(100, (50, 110)), 0, H)
    e = core.estimate(r, rec, "timestamp")
    ok = r.rx["held"] >= 0
    assert np.allclose(e["q"][ok], rec["q"][r.rx["tick"][ok]], rtol=0, atol=1e-12)


def test_nominal_horizon_error_is_mismatch():
    rec = ramp()
    for delays, expect in (((80,), {0}), ((110,), {-30}), ((50, 110), {30, -30})):
        r = simulate(Transport(100, delays), 0, H)
        e = core.estimate(r, rec, "nominal")
        ok = r.rx["held"] >= 0
        assert set(np.unique(e["horizon"][ok] - r.rx_age()[ok])) == expect


def test_nominal_equals_timestamp_bitwise_at_zero_mismatch():
    rng = np.random.default_rng(3)
    rec = {"q": rng.normal(size=H), "qd": rng.normal(size=H)}
    r = simulate(Transport(100, (80,)), 0, H)
    a, b = core.estimate(r, rec, "nominal"), core.estimate(r, rec, "timestamp")
    assert np.array_equal(a["q"], b["q"], equal_nan=True)


def test_velocity_held_in_every_estimator():
    rng = np.random.default_rng(4)
    rec = {"q": rng.normal(size=H), "qd": rng.normal(size=H)}
    r = simulate(Transport(100, (50, 110)), 0, H)
    ok = r.rx["held"] >= 0
    held = rec["qd"][r.obs["capture"][r.rx["held"][ok]]]
    for m in core.METHODS:
        assert np.array_equal(core.estimate(r, rec, m)["qd"][ok], held)


def test_pd_identity_within_rounding_bound():
    rng = np.random.default_rng(5)
    n = 5000
    q, qd, qref = rng.normal(size=n) * 20, rng.normal(size=n) * 20, rng.normal(size=n) * 20
    qh, qdh = q + rng.normal(size=n), qd + rng.normal(size=n)
    s = core.shadow_terms(qref, qh, qdh, q, qd, 9.0, 0.4)
    chk = metrics.identity_checks(s, qref, qh, qdh, q, qd, 9.0, 0.4)
    assert chk["per_sample_ok"] and chk["squared_ok"]


def test_inner_product_is_not_pearson():
    eP = np.array([1.0, 2.0, 3.0])
    eD = np.array([1.0, 1.0, 1.0])
    m = metrics.inner_product(eP, eD)
    assert m["cross"] == 2.0
    assert abs(m["normalized"] - 2.0 / (np.sqrt(14 / 3) * 1.0)) < 1e-15


# ------------------------------------------------------------------ metrics on known inputs

def test_age_stats_p95_nearest_rank():
    s = metrics.age_stats(np.arange(1, 21, dtype=float))
    assert s["p95"] == 19.0 and s["max"] == 20.0 and s["mean"] == 10.5


def test_continuous_mean_aligned_100hz():
    r = simulate(Transport(100, (80,)), 0, H)
    assert abs(metrics.continuous_mean_ms(r, *W) - 13.0) < 1e-12


def test_flow_fifo_200_window():
    r = simulate(Stage(50, 80, "fifo"), 0, H)
    f = metrics.flow(r, *W)
    assert (f["captured"], f["delivered"], f["discarded"]) == (200, 125, 0)
    # boundary state is *before* the events at 100 ms: 20 captures (0..95 ms), 13 starts (0..96 ms)
    assert f["waiting_start"] == 20 - 13 and f["in_flight_start"] == 1


def test_joint_phase_method_on_synthetic_profile():
    # v peaks at 500 ms; a = dv/dt extrema at 400 and 600 ms (Gaussian bump, sigma 100 ms)
    t = np.arange(H) * core.TICK
    v = np.exp(-0.5 * ((t - 0.5) / 0.1) ** 2)
    b = metrics.joint_boundaries({"qd": v})
    assert (b["accel_max"], b["vel_peak"], b["accel_min"]) == (400, 500, 600)


def test_overload_slopes_fifo_200():
    r = simulate(Stage(50, 80, "fifo"), 0, H)
    o = metrics.overload(r)
    assert o["delivery_age_increments_ms"] == [3.0]
    assert abs(o["age_slope_ms_per_ms"] - 0.375) < 0.01
    assert abs(o["backlog_slope_per_s"] - 75) < 1
