"""Study 002 experiment: plant known answers and execution semantics (protocol draft, "Acceptance")."""
import mujoco
import numpy as np
import pytest

from experiment import Gap, Params, executed, load_model, plan, simulate

P = Params()
GAP = Gap(first=600, count=4)


# ---------- The plant is what model.xml declares ----------

def test_model_has_no_limits_gravity_or_contacts():
    m = load_model(P)
    assert m.nu == 1 and m.nv == 1
    assert m.actuator_ctrllimited[0] == 0 and m.actuator_forcelimited[0] == 0
    assert np.all(m.opt.gravity == 0)
    assert m.opt.disableflags & mujoco.mjtDisableBit.mjDSBL_CONTACT
    assert m.opt.integrator == mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    assert m.opt.timestep == P.physics_dt


def _free_run(m, q0, v0, tau, n):
    d = mujoco.MjData(m)
    d.qpos[0], d.qvel[0] = q0, v0
    d.ctrl[0] = tau
    for _ in range(n):
        mujoco.mj_step(m, d)
    return d.qpos[0], d.qvel[0]


def test_known_answer_constant_torque_without_damping():
    """Semi-implicit step, constant torque from rest: q_n = (tau/I) dt^2 n(n+1)/2 exactly.
    Confirms the effective inertia about the hinge and that ctrl acts over the whole step."""
    m = load_model(P)
    m.dof_damping[0] = 0.0
    tau, n, dt, inertia = 0.01, 1000, P.physics_dt, 0.01
    q, v = _free_run(m, 0.0, 0.0, tau, n)
    assert v == pytest.approx(tau / inertia * dt * n, rel=1e-12)
    assert q == pytest.approx(tau / inertia * dt**2 * n * (n + 1) / 2, rel=1e-12)


def test_known_answer_damped_free_decay():
    """Implicit damping, no torque: v_n = v0 / (1 + dt b / I)^n exactly. Confirms damping units."""
    m = load_model(P)
    v0, n, dt, b, inertia = 2.0, 5000, P.physics_dt, 0.02, 0.01
    _, v = _free_run(m, 0.0, v0, 0.0, n)
    assert v == pytest.approx(v0 / (1 + dt * b / inertia) ** n, rel=1e-12)


# ---------- Trajectory and release schedule ----------

def test_plan_holds_then_moves_smoothly_then_holds():
    t0, t1 = P.t_start, P.t_start + P.t_move
    assert plan(0.0, P) == P.q0 and plan(t0, P) == P.q0
    assert plan(t1, P) == P.q1 and plan(t1 + 0.5, P) == P.q1
    assert plan(t0 + P.t_move / 2, P) == pytest.approx((P.q0 + P.q1) / 2, abs=1e-15)
    h = 1e-6  # zero velocity at both ends of the move
    assert abs(plan(t0 + h, P) - P.q0) / h < 1e-9
    assert abs(P.q1 - plan(t1 - h, P)) / h < 1e-9


def test_schedule_suppresses_exactly_the_gap_releases():
    k = np.arange(P.n_periods)
    ok = np.array([executed(i, GAP) for i in k])
    assert list(k[~ok]) == [600, 601, 602, 603]
    assert all(executed(i, None) for i in k)


# ---------- Execution semantics ----------

@pytest.fixture(scope="module")
def runs():
    return {(pol, g): simulate(pol, g, P) for pol in ("sample", "time") for g in (None, GAP)}


def test_no_gap_policies_are_bitwise_identical(runs):
    a, b = runs[("sample", None)], runs[("time", None)]
    for key in ("qref", "q", "qd", "tau", "clock"):
        assert np.array_equal(a[key], b[key]), key


def test_everything_before_the_gap_matches_the_baseline_bitwise(runs):
    first = GAP.first * P.steps_per_period
    base = runs[("time", None)]
    for pol in ("sample", "time"):
        r = runs[(pol, GAP)]
        for key in ("qref", "q", "qd", "tau"):
            assert np.array_equal(r[key][:first], base[key][:first]), (pol, key)


def test_torque_is_held_and_the_plant_keeps_moving_during_the_gap(runs):
    spp = P.steps_per_period
    lo, hi = (GAP.first - 1) * spp, (GAP.first + GAP.count) * spp  # last update a-1 .. first resumed a+N
    for pol in ("sample", "time"):
        r = runs[(pol, GAP)]
        assert np.all(r["tau"][lo:hi] == r["tau"][lo])
        assert np.all(np.diff(r["q"][lo:hi]) > 0)  # still moving forward through the gap
        assert not np.any(r["executed"][lo + 1:hi])


def test_resumption_clock_and_reference(runs):
    T, spp, a, n = P.period, P.steps_per_period, GAP.first, GAP.count
    r_tick = (a + n) * spp
    s, t = runs[("sample", GAP)], runs[("time", GAP)]
    assert s["clock"][r_tick] == a * T          # sample-driven resumes where it stopped
    assert t["clock"][r_tick] == (a + n) * T    # time-driven jumps to physical time
    assert s["lag"][r_tick] == pytest.approx(n * T, abs=1e-15)
    assert t["lag"][r_tick] == 0.0
    assert s["qref"][r_tick] == plan(a * T, P)
    assert t["qref"][r_tick] == plan((a + n) * T, P)


def test_executed_update_count_and_off_by_one(runs):
    spp = P.steps_per_period
    for pol in ("sample", "time"):
        r = runs[(pol, GAP)]
        ks = np.flatnonzero(r["executed"]) // spp
        assert len(ks) == P.n_periods - GAP.count
        before, after = ks[ks < GAP.first], ks[ks >= GAP.first]
        assert before[-1] == GAP.first - 1 and after[0] == GAP.first + GAP.count


def test_lag_is_reported_only_at_executed_updates(runs):
    s = runs[("sample", GAP)]
    assert np.all(np.isnan(s["lag"][~s["executed"]]))
    assert np.all(s["lag"][s["executed"]] >= 0)


def test_time_comes_from_integer_ticks_and_mujoco_time_is_logged_separately(runs):
    r = runs[("time", None)]
    i = np.arange(len(r["t"]))
    assert np.array_equal(r["t"], i * P.physics_dt)
    assert np.max(np.abs(r["mj_time"] - r["t"])) < 1e-9  # accumulated float sum, close but not used


def test_repeatable_bitwise():
    a, b = simulate("sample", GAP, P), simulate("sample", GAP, P)
    for key in ("q", "qd", "tau", "qref"):
        assert np.array_equal(a[key], b[key])


def test_gap_flag_covers_exactly_the_suppressed_release_ticks():
    """Integer-tick boundaries: ticks a*spp .. (a+N)*spp - 1. The 30 us case is not a study setting: it is
    one where comparing float times (i*dt against a*T) gets the boundary ticks wrong."""
    short = Params(physics_dt=3e-5, steps_per_period=10, horizon=0.3)
    for p in (P, Params(physics_dt=5e-5, steps_per_period=20), Params(physics_dt=2.5e-5, steps_per_period=40),
              short):
        r = simulate("time", GAP, p)
        spp = p.steps_per_period
        assert list(np.flatnonzero(r["in_gap"])) == list(range(GAP.first * spp, (GAP.first + GAP.count) * spp))
