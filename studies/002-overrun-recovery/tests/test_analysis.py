"""Study 002 metrics on small synthetic logs with known answers."""
import numpy as np
import pytest

from analysis import metrics
from experiment import Gap, Params

# 100 ticks of 0.1 s, a release every 2 ticks. Gap releases 10, 11: last update at tick 18,
# resumption at tick 24. Recovery window 0.6 s = 6 ticks, so the gap+recovery window is ticks 20..29.
P = Params(physics_dt=0.1, steps_per_period=2, horizon=10.0, kp=10.0)
G = Gap(first=10, count=2)
N = P.n_ticks


def log(**over):
    base = {k: np.zeros(N) for k in ("plan", "qref", "q", "qd", "tau")}
    base.update(over)
    return base


def test_reference_step_its_kp_term_and_measured_torque_step_are_reported_separately():
    qref = np.where(np.arange(N) >= 24, 0.5, 0.2)           # held 0.2, resumes at 0.5
    tau = np.where(np.arange(N) >= 24, 1.25, 1.0)            # measured change 0.25, not kp*0.3
    base_qref = np.where(np.arange(N) >= 22, 0.25, 0.2)      # baseline one-period step 0.05 at tick 24-2
    base_qref = np.where(np.arange(N) >= 24, 0.3, base_qref)
    base_tau = np.where(np.arange(N) >= 24, 0.9, 1.0)        # baseline change over the same 3 periods
    m = metrics(log(qref=qref, tau=tau), log(qref=base_qref, tau=base_tau), P, G, recovery=0.6)
    assert m["ref_step"] == pytest.approx(0.3)
    assert m["kp_ref_step"] == pytest.approx(3.0)
    assert m["tau_step"] == pytest.approx(0.25)
    assert m["baseline_ref_step_one_period"] == pytest.approx(0.05)
    assert m["baseline_tau_change_same_interval"] == pytest.approx(-0.1)


def test_error_metrics_over_the_gap_recovery_window_and_whole_run():
    q = np.zeros(N)
    plan = np.zeros(N)
    plan[20:30] = 0.2         # plan error 0.2 throughout the window only
    qref = np.zeros(N)
    qref[25] = -0.4           # one local-error spike inside the window
    m = metrics(log(plan=plan, qref=qref, q=q), log(), P, G, recovery=0.6)
    w, a = m["window"], m["whole"]
    assert w["plan_rmse"] == pytest.approx(0.2) and w["plan_peak"] == pytest.approx(0.2)
    assert a["plan_rmse"] == pytest.approx(np.sqrt(10 * 0.04 / N))
    assert w["local_peak"] == pytest.approx(0.4) and w["local_rmse"] == pytest.approx(np.sqrt(0.16 / 10))
    assert m["window_ticks"] == [20, 30]


def test_state_deviation_from_baseline_and_peaks():
    q = np.zeros(N)
    q[24], q[60] = 1e-6, -3e-5
    qd = np.zeros(N)
    qd[40] = -2.0
    tau = np.zeros(N)
    tau[70] = 0.7
    m = metrics(log(q=q, qd=qd, tau=tau), log(), P, G, recovery=0.6)
    assert m["q_dev_at_resume"] == pytest.approx(1e-6)
    assert m["max_q_dev_after_resume"] == pytest.approx(3e-5)
    assert m["whole"]["peak_abs_qd"] == pytest.approx(2.0)
    assert m["whole"]["peak_abs_tau"] == pytest.approx(0.7)


def test_physical_time_fields_and_phase_lag_at_resumption():
    lag = np.full(N, np.nan)
    lag[24] = 0.4                       # sample-driven: two periods of 0.2 s behind at resumption
    m = metrics(log(lag=lag), log(), P, G, recovery=0.6)
    assert m["resume_time_s"] == pytest.approx(2.4)
    assert m["window_s"] == pytest.approx([2.0, 3.0])
    assert m["lag_at_resume_s"] == pytest.approx(0.4)


def test_shifted_baseline_check_compares_with_the_baseline_delayed_by_the_lag():
    """After the recovery window (tick 30 on), q is the baseline delayed by the lag (4 ticks), plus 1e-3."""
    lag = np.full(N, np.nan)
    lag[24] = 0.4
    base_q = np.arange(N) * 0.01
    q = np.r_[np.zeros(4), base_q[:-4]] + 1e-3
    m = metrics(log(q=q, lag=lag), log(q=base_q), P, G, recovery=0.6)
    assert m["shifted_baseline_dev_after_recovery"] == pytest.approx(1e-3)


# ---------- Step-sensitivity comparison ----------

from analysis import RTOL, TOL, compare, unit_of  # noqa: E402


def test_units_are_assigned_by_physical_quantity_and_tick_counts_are_not_compared():
    assert unit_of("q_dev_at_resume") == "rad" and unit_of("window.plan_rmse") == "rad"
    assert unit_of("tau_step") == "N*m" and unit_of("whole.peak_abs_tau") == "N*m"
    assert unit_of("whole.peak_abs_qd") == "rad/s" and unit_of("lag_at_resume_s") == "s"
    assert unit_of("resume_tick") is None and unit_of("window_ticks") is None


def test_combined_tolerance_uses_the_absolute_floor_near_zero_and_relative_far_from_it():
    a = {"q_dev_at_resume": 4.0e-7, "tau_step": -0.0689, "resume_tick": 6040}
    near_zero_ok = {"q_dev_at_resume": 4.0e-7 + 0.9 * TOL["rad"], "tau_step": -0.0689, "resume_tick": 12080}
    rows = {r["metric"]: r for r in compare(a, near_zero_ok)}
    assert "resume_tick" not in rows
    assert rows["q_dev_at_resume"]["pass"]           # 2% relative, but under the absolute floor
    big = -0.0689 * (1 + 2 * RTOL)
    rows = {r["metric"]: r for r in compare(a, {**a, "tau_step": big})}
    assert not rows["tau_step"]["pass"]              # 0.2% relative on a large torque fails
    assert rows["tau_step"]["allowed"] == pytest.approx(TOL["N*m"] + RTOL * abs(big))


def test_compare_flattens_nested_window_and_whole_stats_and_lists():
    a = {"window": {"plan_rmse": 0.08}, "window_s": [0.6, 0.804]}
    rows = {r["metric"]: r for r in compare(a, a)}
    assert set(rows) == {"window.plan_rmse", "window_s[0]", "window_s[1]"}
    assert all(r["pass"] and r["diff"] == 0 for r in rows.values())


# ---------- Per-tick logs on disk ----------

from analysis import read_log, write_log  # noqa: E402


def test_log_round_trip_is_exact_and_the_file_is_byte_reproducible(tmp_path):
    from experiment import simulate
    p = Params(horizon=0.05)
    run = simulate("sample", Gap(10, 4), p)
    write_log(run, tmp_path / "a.csv.gz")
    write_log(run, tmp_path / "b.csv.gz")
    assert (tmp_path / "a.csv.gz").read_bytes() == (tmp_path / "b.csv.gz").read_bytes()
    back = read_log(tmp_path / "a.csv.gz")
    for k, v in run.items():
        assert np.array_equal(back[k], v, equal_nan=v.dtype.kind == "f"), k
