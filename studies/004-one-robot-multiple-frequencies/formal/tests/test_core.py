"""Formal core: frame enumeration, arrival-checked selection, estimator inputs, decomposition."""
import numpy as np
import pytest

import core
import obsbuf as ob
import scene


# ------------------------------------------------------------------ frames
def test_half_open_run_has_360_exposures_and_the_last_is_delivered_at_11987_ms():
    fr = core.enumerate_frames(0, ob.ms(12_000))
    assert len(fr.exposure) == 360
    assert fr.index[-1] == 359
    assert fr.exposure[-1] == 359 * ob.FRAME
    assert fr.delivery_tick[-1] == ob.ms(11_987)
    assert core.count_delivered(fr, ob.ms(12_000)) == 360


def test_an_exposure_exactly_at_the_end_is_excluded():
    fr = core.enumerate_frames(0, 3 * ob.FRAME)
    assert list(fr.index) == [0, 1, 2]


def test_a_frame_arriving_after_the_run_is_exposed_but_not_delivered():
    fr = core.enumerate_frames(0, ob.ms(12_000), delays_ms=(40,))
    assert len(fr.exposure) == 360
    # frame 359 arrives at 11966.67 + 40 ms > 12 s; frame 358 at 11973.3 ms
    assert core.count_delivered(fr, ob.ms(12_000)) == 359


def test_irregular_delays_cycle_by_frame_index():
    fr = core.enumerate_frames(0, ob.ms(200), delays_ms=(16, 20, 24))
    assert list(ob.to_ms(fr.delay)) == [16, 20, 24, 16, 20, 24]
    assert fr.arrival[1] == ob.FRAME + ob.ms(20)
    assert fr.delivery_tick[2] == ob.ms(91)       # 66.667 + 24 = 90.667 -> tick 91


def test_latest_frame_is_never_undelivered():
    fr = core.enumerate_frames(0, ob.ms(1000))
    assert core.latest_frame(fr, ob.ms(19)) == -1
    assert core.latest_frame(fr, ob.ms(20)) == 0
    assert core.latest_frame(fr, ob.ms(53)) == 0           # frame 1 arrives at 53.33 ms
    assert core.latest_frame(fr, ob.ms(54)) == 1


# ------------------------------------------------------------------ releases
def test_releases_cover_the_scored_span_half_open():
    r = core.release_ticks(0)
    assert len(r) == 110 and r[0] == ob.ms(1000) and r[-1] == ob.ms(11_900)
    r = core.release_ticks(18)
    assert len(r) == 110 and r[0] == ob.ms(1018) and r[-1] == ob.ms(11_918)


# ------------------------------------------------------------------ selection
def ramp_trace(n=400):
    t = np.arange(n, dtype=float)
    return np.stack([0.001 * t, 0.002 * t, -0.003 * t], 1)


def test_latest_takes_each_joints_newest_delivered_sample():
    H = core.Histories(ramp_trace(), (0, 5, 10))
    s = H.select("latest", ob.ms(200))
    assert list(ob.to_ms(s.rep)) == [200, 195, 190]
    assert np.allclose(s.q, [0.2, 0.39, -0.57])
    assert s.ok and np.all(s.used_arrival <= ob.ms(200))


def test_common_time_is_the_oldest_newest_sample_and_is_coherent():
    t = ob.ms(200)
    for ages in ((0, 5, 10), (10, 5, 0)):
        s = core.Histories(ramp_trace(), ages).select("common", t)
        assert list(ob.to_ms(s.rep)) == [190, 190, 190]
        assert np.allclose(s.q, [0.19, 0.38, -0.57])


def test_common_selection_is_bitwise_the_same_for_mixed_and_reversed():
    tr = ramp_trace()
    a = core.Histories(tr, (0, 5, 10)).select("common", ob.ms(250))
    b = core.Histories(tr, (10, 5, 0)).select("common", ob.ms(250))
    assert np.array_equal(a.q, b.q)


def test_exposure_selection_interpolates_between_arrived_brackets():
    H = core.Histories(ramp_trace(), (0, 5, 10))
    tau = ob.FRAME * 4                            # 133.333 ms
    s = H.select("exposure", ob.ms(160), tau)
    assert s.ok
    assert np.allclose(s.q, np.array([0.001, 0.002, -0.003]) * 400 / 3)
    assert np.all(s.used_arrival <= ob.ms(160))


def test_a_missing_bracket_is_reported_not_guessed():
    H = core.Histories(ramp_trace(), (0, 5, 10))
    s = H.select("exposure", ob.ms(140), ob.FRAME * 4)    # wrist bracket 134 ms arrives at 144 ms
    assert not s.ok
    assert list(s.missing) == [False, False, True]
    assert np.isnan(s.q[2])


def test_selection_refuses_a_consumer_time_before_anything_arrived():
    H = core.Histories(ramp_trace(), (0, 5, 10))
    s = H.select("latest", ob.ms(5))
    assert not s.ok and s.missing[2]


# ------------------------------------------------------------------ estimator and decomposition
@pytest.fixture(scope="module")
def kin():
    return scene.Kinematics(scene.build_model())


def test_the_estimator_never_reads_the_mark(kin, monkeypatch):
    import motion
    qh = motion.home(kin)
    p, R = kin.camera(scene.full_q(qh))
    b = scene.bearing(p, R, scene.MARK_POS)
    before = core.mark_estimate(kin, qh, b)
    monkeypatch.setattr(scene, "MARK_POS", np.array([np.nan, np.nan, np.nan]))
    after = core.mark_estimate(kin, qh, b)
    assert np.array_equal(before, after)
    assert np.allclose(before, [0.30, 0.0, 0.0], atol=1e-9)


def test_decomposition_residual_closes_and_vanishes_for_the_true_pose(kin):
    import motion
    qh = motion.home(kin)
    q6 = scene.full_q(qh)
    p, R = kin.camera(q6)
    b = scene.bearing(p, R, np.array([0.30, 0.0, 0.0]))
    d = core.decompose(kin, qh + np.array([0.01, -0.004, 0.02]), q6, b)
    assert np.allclose(d["combined"], d["position"] + d["orientation"] + d["residual"], atol=1e-15)
    z = core.decompose(kin, qh, q6, b)
    assert np.allclose([z[k] for k in ("combined", "position", "orientation", "residual")], 0, atol=1e-12)


# ------------------------------------------------------------------ statistics
def test_p95_is_nearest_rank():
    x = np.arange(1, 21, dtype=float)              # 20 values: rank ceil(19) = 19
    assert core.stats(x)["p95"] == 19.0
    assert core.stats(np.arange(1, 16, dtype=float))["p95"] == 15.0    # n = 15: the maximum
    s = core.stats([3.0, 4.0])
    assert s["rms"] == pytest.approx(np.sqrt(12.5)) and s["peak"] == 4.0 and s["n"] == 2


# ------------------------------------------------------------------ exposure truth and frame validity
def test_hermite_truth_matches_the_pilot_definition():
    import evaluate as ev
    rng = np.random.default_rng(4)
    q, qd = rng.normal(size=(10, 6)), rng.normal(size=(10, 6))
    T = core.Truth(q, qd)
    u = 3 * ob.FRAME                        # 100 ms -> on a tick
    assert np.array_equal(T.at(ob.ms(4)), q[4])
    t_ms = 4 * ob.FRAME / ob.U_PER_MS - 130  # 3.333 ms
    assert np.allclose(T.at(4 * ob.FRAME - ob.ms(130)), ev.state_at(np.arange(10.0), q, qd, t_ms), atol=1e-15)
    assert u == ob.ms(100)


def test_frame_truth_at_a_static_home_pose_is_valid_and_centred(kin):
    import motion
    q6 = scene.full_q(motion.home(kin))
    n = 300
    q, qd = np.tile(q6, (n, 1)), np.zeros((n, 6))
    fr = core.enumerate_frames(0, ob.ms(n))
    ft = core.frame_truth(kin.m, kin, core.Truth(q, qd), fr, np.zeros(n, int))
    assert ft["valid"].all() and len(ft["valid"]) == 9
    est = core.mark_estimate(kin, q6[scene.ACTIVE_IDX], ft["bearing"][0])
    assert np.allclose(est, scene.MARK_POS, atol=1e-12)


# ------------------------------------------------------------------ paired evaluation
def _static_setup(kin, ages=(0, 5, 10)):
    import motion
    qh = motion.home(kin)
    n = 2000
    q6 = scene.full_q(qh)
    H = core.Histories(np.tile(qh, (n, 1)), ages)
    fr = core.enumerate_frames(0, ob.ms(n))
    p, R = kin.camera(q6)
    b = scene.bearing(p, R, scene.MARK_POS)
    frame_fn = lambda t: (fr.exposure[core.latest_frame(fr, t)], b, q6, fr.arrival[core.latest_frame(fr, t)])
    table = [("warmup", 0, 1000), ("rest", 1000, 2000)]
    return H, frame_fn, q6, table


def test_paired_evaluation_at_rest_is_zero_for_every_selection(kin):
    H, frame_fn, q6, table = _static_setup(kin)
    rows = core.evaluate_releases(kin, core.release_ticks(0, end=ob.ms(2000)), table, ["rest"], ["d"],
                                  ["latest", "common", "exposure"], lambda d, m, t, e: H.select(m, t, e),
                                  frame_fn, lambda t: q6, ["rest"], [["d", "latest"]])
    assert len(rows) == 30
    assert max(r["A_pos_mm"] for r in rows) < 1e-9 and max(r["B_mm"] for r in rows) < 1e-9
    assert all(("mech_mm" in r) == (r["method"] == "latest") for r in rows)
    s = core.summarise(rows, ["rest"], ["d"], ["latest", "common", "exposure"])
    assert s["d"]["common"]["rest"]["scored"] == 10 and s["d"]["latest"]["rest"]["skew_ms_max"] == 10.0


def test_a_selection_with_a_missing_bracket_is_counted_not_scored(kin):
    H, frame_fn, q6, table = _static_setup(kin)
    late = lambda t: (t - ob.ms(3), *frame_fn(t)[1:3], t)      # an exposure 3 ms ago: wrist bracket missing
    rows = core.evaluate_releases(kin, core.release_ticks(0, end=ob.ms(2000)), table, ["rest"], ["d"],
                                  ["exposure"], lambda d, m, t, e: H.select(m, t, e), late, lambda t: q6)
    s = core.summarise(rows, ["rest"], ["d"], ["exposure"])["d"]["exposure"]["rest"]
    assert s["releases"] == 10 and s["scored"] == 0 and s["missing"] == 10


def test_rotation_angle_resolves_tiny_rotations():
    for th in (0.0, 1e-10, 1e-6, 0.3, 2.0):
        c, s = np.cos(th), np.sin(th)
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
        assert core.rot_angle(np.eye(3), R) == pytest.approx(th, rel=1e-9, abs=1e-15)


def test_inner_product_is_undefined_when_a_part_vanishes():
    mech = [{"combined": [1.0, 0], "position": [1.0, 0], "orientation": [1e-13, 0], "residual": [0.0, 0]}] * 3
    assert core.mechanism_summary(mech)["normalized_inner_product"] is None


def test_core_schedules_equal_the_independent_derivation():
    import derive_predictions as dp
    for delays in ((20,), (16, 20, 24)):
        fr = core.enumerate_frames(0, core.RUN_END, delays_ms=delays)
        for t in range(ob.ms(30), core.RUN_END, ob.TICK):
            i = core.latest_frame(fr, t)
            assert (fr.exposure[i], fr.arrival[i]) == dp.frame_at(t, delays)
    for ages in ((0, 0, 0), (0, 5, 10), (10, 5, 0)):
        H = core.Histories(ramp_trace(1000), ages)
        for t in range(ob.ms(20), ob.ms(1000), ob.ms(7)):
            assert list(H.select("latest", t).rep) == [t - ob.ms(a) for a in ages]
            assert list(H.select("common", t).rep) == [t - ob.ms(max(ages))] * 3
