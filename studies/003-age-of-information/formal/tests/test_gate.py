"""Gate and frozen-input tests on the recording. Marked `recording`: run only after the freeze."""
from pathlib import Path

import numpy as np
import pytest

import core
from core import CONFIGS, simulate

pytestmark = pytest.mark.recording
REPO = Path(__file__).resolve().parents[4]


@pytest.fixture(scope="module")
def inputs():
    return core.load_recording(REPO), core.load_config(REPO)


def test_wrong_hashes_refused():
    with pytest.raises(ValueError):
        core.load_recording(REPO, blob="0" * 40)
    with pytest.raises(ValueError):
        core.load_config(REPO, sha256="0" * 64)


def test_gate_reference_bitwise(inputs):
    rec, cfg = inputs
    fr = core.fresh_replay(rec, cfg)
    assert np.array_equal(fr["qref"], rec["qref"][fr["tick"]])


def test_gate_torque_bitwise(inputs):
    rec, cfg = inputs
    fr = core.fresh_replay(rec, cfg)
    assert np.array_equal(fr["tau"], rec["tau"][fr["tick"]])


def test_gate_zero_delay_pipeline_equals_fresh(inputs):
    rec, cfg = inputs
    fr = core.fresh_replay(rec, cfg)
    r = simulate(CONFIGS["I-1k-d0"].source, 0, rec["n"])
    e = core.estimate(r, rec, "raw")
    s = core.shadow_terms(fr["qref"], e["q"], e["qd"], rec["q"][fr["tick"]], rec["qd"][fr["tick"]], cfg["kp"], cfg["kd"])
    assert np.array_equal(s["tau"], fr["tau"])
