"""Tests for the tf2 companion: chain, camera axes, stamps, interpolation, delivery and missing history.

Run in the ROS 2 environment from companion-tf2/:  python -m pytest -q
"""
import pathlib
import sys

import numpy as np
import pytest
import tf2_ros

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import tf2_replay as tr  # noqa: E402

CHAIN = tr.Chain()


def synthetic_q(n=40):
    k = np.arange(n)[:, None]
    return np.hstack([0.3 + 0.01 * k, -0.5 + 0.02 * k, 0.8 - 0.015 * k])


def buffer_with(samples):
    """samples: list of (ms, q_active) inserted on all three joint edges at that capture time."""
    b = tr.new_buffer(CHAIN)
    for ms, qa in samples:
        for j in range(3):
            b.set_transform(CHAIN.joint_msg(j, qa[j], tr.ns_from_ms(ms)), "test")
    return b


def test_numpy_chain_matches_mujoco_camera():
    for f in CHAIN.d["fixtures_mujoco_camera"]:
        p, R = CHAIN.fk(np.array(f["q_active"]))
        assert np.abs(p - f["cam_pos"]).max() < 1e-12
        assert np.abs(R - f["cam_R"]).max() < 1e-12


def test_tf2_chain_matches_mujoco_camera_and_direction():
    for i, f in enumerate(CHAIN.d["fixtures_mujoco_camera"]):
        b = buffer_with([(10 + i, np.array(f["q_active"]))])
        p, R, _ = tr.lookup(b, tr.ns_from_ms(10 + i))
        # lookup_transform("base", "wrist_cam") is the camera pose in base: translation = camera centre
        assert np.abs(p - f["cam_pos"]).max() < 1e-12
        assert np.abs(R - f["cam_R"]).max() < 1e-12


def test_camera_axes_are_the_formal_convention():
    f = CHAIN.d["fixtures_mujoco_camera"][0]
    p, R = CHAIN.fk(np.array(f["q_active"]))
    mark = np.array(CHAIN.d["mark_for_scoring_only"])
    b_cam = R.T @ (mark - p)
    b_cam /= np.linalg.norm(b_cam)
    assert b_cam[2] < 0                         # in front of the camera means negative z (MuJoCo), not +z (optical)
    est = tr.intersect_plane(p, R, b_cam, CHAIN.d["plane"]["point"], CHAIN.d["plane"]["normal"])
    assert np.abs(est - mark).max() < 1e-12


def test_epoch_is_nonzero_and_time_zero_means_latest():
    q = synthetic_q()
    b = buffer_with([(0, q[0]), (1, q[1]), (2, q[2])])
    assert tr.ns_from_ms(0) == tr.EPOCH_NS > 0
    _, _, st_latest = tr.lookup(b, None)
    assert st_latest == tr.ns_from_ms(2)
    p0, _, st0 = tr.lookup(b, tr.ns_from_ms(0))  # capture time 0 must address sample 0, not "latest"
    assert st0 == tr.ns_from_ms(0)
    assert np.abs(p0 - CHAIN.fk(q[0])[0]).max() < 1e-12


def test_exposure_time_conversion_to_nanoseconds():
    assert tr.ns_from_units(tr.exposure_units(1)) - tr.EPOCH_NS == 33_333_333       # 33 333 333.33
    assert tr.ns_from_units(tr.exposure_units(2)) - tr.EPOCH_NS == 66_666_667       # 66 666 666.67
    assert tr.ns_from_units(tr.exposure_units(3)) - tr.EPOCH_NS == 100_000_000      # exact
    assert tr.ns_from_units(tr.exposure_units(233)) - tr.EPOCH_NS == 7_766_666_667  # matched-A release at 7.8 s


def test_tf2_interpolation_equals_joint_interpolation_then_fk():
    q = synthetic_q()
    b = buffer_with([(5, q[5]), (6, q[6])])
    ns = tr.ns_from_ms(5) + 333_333
    w = 333_333 / 1e6
    p, R, st = tr.lookup(b, ns)
    pe, Re = CHAIN.fk(q[5] + w * (q[6] - q[5]))
    assert st == ns
    assert np.abs(p - pe).max() < 1e-12 and np.abs(R - Re).max() < 1e-12


def test_latest_under_mixed_delivery_is_the_common_time_and_no_future_sample_enters():
    q = synthetic_q()
    src = tr.DeliveredJoints(CHAIN, q, (0, 5, 10))
    src.advance(30)
    assert src.newest_capture_ms() == [30, 25, 20]
    p, R, st = tr.lookup(src.buf, None)
    assert st == tr.ns_from_ms(20)                     # tf2 "latest" across the chain = min of edge stamps
    pe, Re = CHAIN.fk(np.array([q[20, 0], q[20, 1], q[20, 2]]))
    assert np.abs(p - pe).max() < 1e-12
    with pytest.raises(tf2_ros.ExtrapolationException):
        tr.lookup(src.buf, tr.ns_from_ms(25))          # the wrist edge has nothing after 20 ms yet


def test_missing_history_before_the_first_sample():
    q = synthetic_q()
    src = tr.DeliveredJoints(CHAIN, q, (0, 0, 0))
    src.advance(10)
    with pytest.raises(tf2_ros.ExtrapolationException):
        tr.lookup(src.buf, tr.EPOCH_NS - 1)


def test_missing_joint_edge():
    b = tr.new_buffer(CHAIN)                           # static edges only, no joint samples
    with pytest.raises(tf2_ros.TransformException) as ex:
        tr.lookup(b, None)
    assert isinstance(ex.value, (tf2_ros.LookupException, tf2_ros.ConnectivityException))


def test_restamped_composite_hides_the_joint_times():
    q = synthetic_q()
    src = tr.Composite(CHAIN, q, (0, 5, 10), restamp=True)
    src.advance(30)
    p, _, st = tr.lookup(src.buf, None)
    assert st == tr.ns_from_ms(30)                     # stamped "now", although the wrist sample is 10 ms old
    assert np.abs(p - CHAIN.fk(np.array([q[30, 0], q[25, 1], q[20, 2]]))[0]).max() < 1e-12


def test_replay_matches_formal_run_a():
    res = tr.replay()
    assert res["passed"], [r for r in res["rows"] if r["thresholded"] and not r["agrees"]]
    assert all(r["lookup_failures"] == 0 for r in res["rows"])
