"""Closed loop: the feedback path, controls by design, and no future information."""
import numpy as np
import pytest

import motion
import obsbuf as ob
import scene
import sim

N = 1400          # warm-up plus 400 ms of the rest and single-elbow segments


@pytest.fixture(scope="module")
def setup():
    model = scene.build_model()
    qref, _ = motion.build_reference(scene.Kinematics(model))
    return model, qref[:N]


@pytest.fixture(scope="module")
def base(setup):
    return sim.simulate(*setup)


def test_selected_feedback_changes_the_applied_command(setup, base):
    model, qref = setup
    delta = np.array([1e-3, -2e-3, 0.5e-3])
    k = 1200
    p = sim.simulate(model, qref, perturb=(k, delta))
    assert np.array_equal(p["ctrl"][:k], base["ctrl"][:k])
    dctrl = p["ctrl"][k, scene.ACTIVE_IDX] - base["ctrl"][k, scene.ACTIVE_IDX]
    assert dctrl == pytest.approx(-sim.KO * delta, abs=1e-15)
    assert not np.array_equal(p["q"][k + 2], base["q"][k + 2])       # and it reaches the plant


def test_latest_and_per_consumer_are_identical_by_design(setup, base):
    pc = sim.simulate(*setup, arrangement="per_consumer")
    for key in ("q", "qd", "ctrl", "force"):
        assert np.array_equal(pc[key], base[key])


def test_histories_are_identical_until_the_switch(setup, base):
    ia = sim.simulate(*setup, arrangement="image_aligned")
    s = motion.WARMUP_MS
    assert np.array_equal(ia["q"][:s + 1], base["q"][:s + 1])
    assert np.array_equal(ia["ctrl"][:s], base["ctrl"][:s])


def test_image_aligned_feedback_is_at_the_exposure_and_never_from_the_future(setup):
    ia = sim.simulate(*setup, arrangement="image_aligned")
    exp, arr, _ = ob.frame_schedule(100)
    for k in range(motion.WARMUP_MS, N):
        t = k * ob.TICK
        f = ia["fb_frame"][k]
        assert arr[f] <= t and (f + 1 >= len(arr) or arr[f + 1] > t)
        assert np.all(ia["fb_time"][k] == exp[f]) and exp[f] <= t - ob.CAM_LATENCY


def test_latest_feedback_respects_joint_ages(setup):
    model, qref = setup
    r = sim.simulate(model, qref, ages_ms=(0, 5, 10), n=1100)
    k = 1050
    assert list(r["fb_time"][k]) == [ob.ms(k), ob.ms(k - 5), ob.ms(k - 10)]
    assert np.array_equal(r["fb"][k], r["q"][[k, k - 5, k - 10], scene.ACTIVE_IDX])


def test_rest_is_quiet_and_the_locked_joints_stay_put(base):
    q = base["q"][motion.WARMUP_MS:1500]
    locked = np.array(list(scene.LOCK.values()))
    assert np.abs(q[:, scene.LOCKED_IDX] - locked).max() < 1e-5
    assert base["stop"] is None
