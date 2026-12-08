"""End-to-end runner test on an analytical fixture: a synthetic recording built from the plan
(joint = plan delayed 46.7 ms), not the frozen recording. Exercises gate, matrix, sensitivity,
checks, tables, repeat verification and figures before the freeze."""
import json

import numpy as np
import pytest

import core
import figures_formal
import run_formal
import verify_repeat

CFG = {"physics_dt": 1e-4, "steps_per_period": 10, "kp": 9.0, "kd": 0.4, "q0": 0.0, "q1": 1.0,
       "t_start": 0.1, "t_move": 1.0, "horizon": 2.0}


def fixture_recording():
    n = 20000
    t = np.arange(n) * 1e-4
    s = np.clip(t - 0.1 - (0.42 / 9), 0, 1)
    q = 10 * s**3 - 15 * s**4 + 6 * s**5
    qd = np.where((s > 0) & (s < 1), 30 * s**2 * (1 - s)**2, 0.0)
    k = np.arange(n) // 10
    qref_rel = core.reference(np.arange(n // 10), CFG)
    qref = qref_rel[k]
    i_rel = k * 10
    tau = (CFG["kp"] * (qref_rel - q[np.arange(n // 10) * 10]) - CFG["kd"] * qd[np.arange(n // 10) * 10])[k]
    del i_rel
    return {"tick": np.arange(n, dtype=float), "q": q, "qd": qd, "qref": qref, "tau": tau, "n": n}


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory):
    base = tmp_path_factory.mktemp("fixture")
    rec = fixture_recording()
    ra = run_formal.main(base / "run-A", rec, CFG, require_clean=False, compare_pilot=False)
    rb = run_formal.main(base / "run-B", rec, CFG, require_clean=False, compare_pilot=False)
    return base, ra, rb


def test_fixture_gate_and_checks_pass(two_runs):
    base, ra, _ = two_runs
    assert ra["gate"]["passed"]
    assert ra["checks_all_passed"], ra["failed"]


def test_repeat_is_byte_identical(two_runs):
    base, _, _ = two_runs
    rep = verify_repeat.verify(base / "run-A", base / "run-B")
    assert rep["passed"], rep


def test_outputs_present_and_joint_boundaries(two_runs):
    base, _, _ = two_runs
    d = base / "run-A"
    for p in ("gate.json", "checks.json", "SHA256SUMS", "provenance.json", "summary/primary.json",
              "summary/sensitivity_offsets.json", "summary/sensitivity_orders.json", "summary/rankings.json",
              "summary/predictions_comparison.json", "tables/primary_window.csv", "tables/primary_phases.csv",
              "tables/sensitivity.csv", "tables/rankings_act3.csv", "tables/rankings_act2.csv",
              "logs/III-100-alt5-11-timestamp-rx.csv.gz", "logs/II-200-latest-s79-obs.csv.gz"):
        assert (d / p).is_file(), p
    S = json.loads((d / "summary" / "primary.json").read_text())
    assert S["joint_boundaries_ms"] == {"accel_max": 358, "vel_peak": 647, "accel_min": 935}


def test_sensitivity_covers_protocol_grid(two_runs):
    base, _, _ = two_runs
    O = json.loads((base / "run-A" / "summary" / "sensitivity_offsets.json").read_text())
    assert len(O) == 11 and all(len(v) == 12 for v in O.values())
    R = json.loads((base / "run-A" / "summary" / "sensitivity_orders.json").read_text())
    assert len(R) == 10 and all(set(v) == {"rx_first", "start_first"} for v in R.values())


def test_refuses_nonempty_output(two_runs):
    base, _, _ = two_runs
    with pytest.raises(SystemExit):
        run_formal.main(base / "run-A", fixture_recording(), CFG, require_clean=False, compare_pilot=False)


def test_figures_render(two_runs):
    base, _, _ = two_runs
    out = figures_formal.main(base / "run-A")
    assert len(list(out.glob("*.png"))) == 3
