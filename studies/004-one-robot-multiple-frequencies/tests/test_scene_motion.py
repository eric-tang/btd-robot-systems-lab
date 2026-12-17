"""Scene, reference motion and scoring geometry (known answers)."""
import numpy as np
import pytest

import evaluate as ev
import fetch_model
import motion
import scene


@pytest.fixture(scope="module")
def kin():
    return scene.Kinematics(scene.build_model())


@pytest.fixture(scope="module")
def ref(kin):
    return motion.build_reference(kin)


def test_upstream_model_is_intact():
    assert fetch_model.verify() == []


def test_local_scene_changes(kin):
    m = kin.m
    assert m.opt.timestep == 0.001
    assert m.geom("mark").contype == 0 and m.geom("mark").conaffinity == 0
    assert m.actuator_gainprm[1, 0] == pytest.approx(998.22)       # inner servo unchanged


def test_wrist_roll_lock_keeps_the_optical_axis_in_the_arm_plane(kin):
    for qa in ([-0.9, 0.7, 0.9], [-0.3, 0.2, 1.2]):
        _, R = kin.camera(scene.full_q(qa))
        assert abs(R[1, 2]) < 1e-7


def test_mark_is_recovered_exactly_from_the_true_pose(kin, ref):
    qref, _ = ref
    for k in (0, 2000, 6500, 10000):
        q6 = scene.full_q(qref[k])
        p, R = kin.camera(q6)
        b = scene.bearing(p, R, scene.MARK_POS)
        est = ev.mark_estimate(kin, q6, b)
        assert np.abs(est - scene.MARK_POS).max() < 1e-12


def test_reference_is_smooth_and_inside_limits(kin, ref):
    qref, table = ref
    lo, hi = kin.m.jnt_range[scene.ACTIVE_IDX].T
    assert np.all(qref > lo + 0.15) and np.all(qref < hi - 0.15)
    assert np.abs(np.diff(qref, axis=0)).max() < 2.5e-3            # < 2.5 rad/s everywhere
    names = [r[0] for r in table]
    assert set(motion.SCORED) <= set(names)
    assert table[0] == ("warmup", 0, motion.WARMUP_MS)


def test_matched_segments_share_the_camera_centre_path(kin, ref):
    qref, table = ref
    seg = {n: (s, e) for n, s, e in table}
    a0, a1 = seg["matched-A"]
    b0, b1 = seg["matched-B"]
    ca = np.array([motion.cam_coords(kin, q) for q in qref[a0:a1]])
    cb = np.array([motion.cam_coords(kin, q) for q in qref[b0:b1]])
    assert np.abs(ca[:, :2] - cb[:, :2]).max() < 1e-12
    assert np.allclose(cb[:, 2] - ca[:, 2], np.radians(10.0), atol=1e-12)


def test_target_centred_segment_keeps_the_mark_on_the_optical_axis(kin, ref):
    qref, table = ref
    s, e = {n: (s, e) for n, s, e in table}["target-centred"]
    for q in qref[s:e:50]:
        p, R = kin.camera(scene.full_q(q))
        b = scene.bearing(p, R, scene.MARK_POS)
        # the camera centre is offset sideways from the arm plane, so not exactly on axis
        assert np.degrees(np.arccos(-b[2])) < 2.0


def test_hermite_is_exact_for_a_cubic():
    f = lambda t: 2 * t**3 - t**2 + 0.5 * t + 1
    df = lambda t: 6 * t**2 - 2 * t + 0.5
    assert ev.hermite(0.4, 0.0, 1.0, f(0.0), f(1.0), df(0.0), df(1.0)) == pytest.approx(f(0.4), abs=1e-14)


def test_min_distance_to_path():
    path = np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0]])
    d, w = ev.min_distance_to_path(np.array([[0.5, 0.2, 0], [1, 1, 0], [2, 0.5, 0]]), path)
    assert d == pytest.approx([0.2, 0.0, 1.0])
    assert w == pytest.approx([0.5, 2.0, 1.5])


def test_bias_and_apparent_motion_are_separated():
    e = np.array([[1.0, 0.0]] * 10)
    r = ev.bias_and_motion(e)
    assert r["bias"] == pytest.approx(1.0) and r["motion_rms"] == pytest.approx(0.0)
    r = ev.bias_and_motion(np.array([[1.0, 0.0], [-1.0, 0.0]]))
    assert r["bias"] == pytest.approx(0.0) and r["motion_rms"] == pytest.approx(1.0) and r["extent"] == 2.0
