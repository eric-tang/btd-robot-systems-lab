"""Runner helpers: the frozen trace file and its hash gate."""
import numpy as np
import pytest

import run_formal as rf


def fake_trace(n=50, seed=1):
    rng = np.random.default_rng(seed)
    r = {k: rng.normal(size=(n, 6)) for k in ("q", "qd", "ctrl", "force")}
    r["ncon"] = np.zeros(n, np.int32)
    r["n"] = n
    return r


def test_trace_file_is_byte_deterministic(tmp_path):
    r = fake_trace()
    rf.save_trace(tmp_path / "a.npy.gz", r)
    rf.save_trace(tmp_path / "b.npy.gz", r)
    assert (tmp_path / "a.npy.gz").read_bytes() == (tmp_path / "b.npy.gz").read_bytes()


def test_trace_round_trips_bitwise_and_the_hash_is_checked(tmp_path):
    r = fake_trace()
    rf.save_trace(tmp_path / "t.npy.gz", r)
    back = rf.load_trace(tmp_path / "t.npy.gz", rf.trace_hash(r))
    for k in ("q", "qd", "ctrl", "force", "ncon"):
        assert np.array_equal(back[k], r[k])
    with pytest.raises(RuntimeError):
        rf.load_trace(tmp_path / "t.npy.gz", "0" * 64)


def test_flatten_rows_gives_one_csv_row_per_summary_cell():
    S = {"sync": {"latest": {"rest": {"releases": 5, "scored": 5, "missing": 0, "image_age_ms": [33.3, 33.3],
                                      "joint_age_ms_mean": [0, 0, 0], "skew_ms_max": 0.0,
                                      "A_pos_mm": {"n": 5, "rms": 1.0, "p95": 1.0, "peak": 1.0},
                                      "A_ori_mrad": {"n": 5, "rms": 2.0, "p95": 2.0, "peak": 2.0},
                                      "B_mm": {"n": 5, "rms": 3.0, "p95": 3.0, "peak": 3.0},
                                      "B_bias_mm": 0.1, "B_bias_xy_mm": [0.1, 0], "B_motion_rms_mm": 0.2}}}}
    rows = rf.flatten(S, view="primary", phase_ms=0, camera="20")
    assert len(rows) == 1 and rows[0]["B_rms_mm"] == 3.0 and rows[0]["segment"] == "rest"
