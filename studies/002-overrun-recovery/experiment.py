"""Study 002 experiment: one hinge, fixed PD, two ways of advancing the reference, one gap.

PILOT code (protocol not frozen). Semantics follow protocol.md, "Deterministic semantics":
- Integer physics ticks i; a control release every `steps_per_period` ticks (release index k).
- At an executed release: read the current q, qdot (fresh state), evaluate the reference, compute
  torque, then step physics. Between releases the last torque is held. The plant never pauses.
- A gap suppresses releases k = a .. a+N-1. No catch-up calls.
- time-driven reference clock: k*T. sample-driven: j*T, j = number of previously executed updates.
- Every logged value is pre-step: the state before mj_step at tick i and the command applied
  during that step.
Time comes from the integer tick (i*dt); MuJoCo's accumulated data.time is logged separately.
"""
from dataclasses import dataclass
from pathlib import Path

import mujoco
import numpy as np

MODEL = Path(__file__).with_name("model.xml")


@dataclass(frozen=True)
class Params:
    physics_dt: float = 1e-4      # s
    steps_per_period: int = 10    # control period T = 1 ms
    kp: float = 9.0               # N m / rad
    kd: float = 0.4               # N m s / rad
    q0: float = 0.0               # rad
    q1: float = 1.0               # rad
    t_start: float = 0.1          # s, hold before the move
    t_move: float = 1.0           # s, quintic point-to-point
    horizon: float = 2.0          # s of physical time, same for every run

    @property
    def period(self):
        return self.physics_dt * self.steps_per_period

    @property
    def n_ticks(self):
        return round(self.horizon / self.physics_dt)

    @property
    def n_periods(self):
        return self.n_ticks // self.steps_per_period


@dataclass(frozen=True)
class Gap:
    first: int   # a: first suppressed release
    count: int   # N: suppressed releases


def load_model(p):
    m = mujoco.MjModel.from_xml_path(str(MODEL))
    m.opt.timestep = p.physics_dt
    return m


def plan(t, p):
    """Nominal plan q_d(t): hold q0, quintic to q1 over t_move (zero velocity and acceleration at
    both ends), hold q1. Clipping happens here, when sampling; callers keep the unclipped clock."""
    s = (t - p.t_start) / p.t_move
    if s <= 0:
        return p.q0
    if s >= 1:
        return p.q1
    return p.q0 + (p.q1 - p.q0) * s**3 * (10 - 15 * s + 6 * s**2)


def executed(k, gap):
    return gap is None or not (gap.first <= k < gap.first + gap.count)


def simulate(policy, gap, p):
    if policy not in ("sample", "time"):
        raise ValueError(policy)
    m = load_model(p)
    d = mujoco.MjData(m)
    d.qpos[0], d.qvel[0] = p.q0, 0.0
    n, spp, T = p.n_ticks, p.steps_per_period, p.period
    log = {key: np.full(n, np.nan) for key in
           ("t", "mj_time", "plan", "clock", "lag", "qref", "q", "qd", "tau", "tau_applied")}
    log["scheduled"] = np.zeros(n, bool)
    log["executed"] = np.zeros(n, bool)
    log["in_gap"] = np.zeros(n, bool)
    j, tau, qref, clock = 0, 0.0, np.nan, np.nan
    for i in range(n):
        t = i * p.physics_dt
        k, sched = divmod(i, spp)[0], i % spp == 0
        run = sched and executed(k, gap)
        q, qd = float(d.qpos[0]), float(d.qvel[0])
        if run:
            clock = k * T if policy == "time" else j * T
            qref = plan(clock, p)
            tau = p.kp * (qref - q) - p.kd * qd
            log["lag"][i] = k * T - clock
            j += 1
        log["t"][i], log["mj_time"][i], log["plan"][i] = t, d.time, plan(t, p)
        log["clock"][i], log["qref"][i], log["q"][i], log["qd"][i] = clock, qref, q, qd
        log["tau"][i] = tau
        log["scheduled"][i], log["executed"][i] = sched, run
        log["in_gap"][i] = gap is not None and gap.first * spp <= i < (gap.first + gap.count) * spp
        d.ctrl[0] = tau               # no limits declared in model.xml, so this is what acts
        log["tau_applied"][i] = d.ctrl[0]
        mujoco.mj_step(m, d)
    return log
