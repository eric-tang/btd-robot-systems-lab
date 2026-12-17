"""Closed-loop simulation: the outer tracking loop at 1 kHz over the upstream position servos.

The loop tested. Menagerie's position actuators are the INNER servo: force = kp (ctrl - q)
- kv qdot with MuJoCo's true joint state, kp 998.22, kv 2.731, force range +-2.94 N m,
unchanged. The OUTER loop, defined here, consumes a SELECTED joint state and sets the
actuator command once per tick:

    ctrl = q_ref + KO * (q_ref - q_selected)          (active joints; clipped to ctrlrange)
    ctrl = LOCK value                                  (locked joints)

Velocity is sampled and delivered with every joint sample and recorded with the selection,
but the outer loop does not use it (the inner servo's damping uses the simulator's true
velocity). So a stale selection changes the applied command only through position.

Arrangements (the controller's selection; the visual consumer is evaluated from the trace):
  latest          latest delivered sample of each joint;
  image_aligned   each joint interpolated at the exposure time of the latest delivered frame,
                  recomputed when a new frame is delivered and held between frames;
  per_consumer    as latest (the visual consumer's own selection does not reach the loop).
All arrangements run the latest controller until switch_ms, so histories are identical up
to the switch.
"""
import mujoco
import numpy as np

import obsbuf as ob
import scene

KO = 0.3
BOUND_TRACK = 0.3          # rad, |q - q_ref| on any active joint
BOUND_LIMIT = 0.005        # rad, margin to a joint's range limit
FORCE_SAT = 2.94
PRE = 100                  # ms of pre-start history at the initial state


def simulate(model, qref, arrangement="latest", ages_ms=(0, 0, 0), switch_ms=1000,
             perturb=None, n=None):
    """Run the closed loop over len(qref) ticks. perturb = (tick, delta3) adds delta to the
    selected feedback at that tick only (the feedback-path check)."""
    if arrangement not in ("latest", "image_aligned", "per_consumer"):
        raise ValueError(arrangement)
    n = len(qref) if n is None else n
    d = mujoco.MjData(model)
    q0 = scene.full_q(qref[0])
    d.qpos[:] = q0
    d.ctrl[:] = q0
    mujoco.mj_forward(model, d)
    lo, hi = model.actuator_ctrlrange[:, 0], model.actuator_ctrlrange[:, 1]
    jlo, jhi = model.jnt_range[:, 0], model.jnt_range[:, 1]

    # Joint histories, written as samples are taken. PRE ms of pre-start history hold the
    # initial rest state, so every arrangement starts from the same, fully delivered past.
    cap = np.arange(-PRE, n, dtype=np.int64) * ob.TICK
    qa = np.full((PRE + n, 3), np.nan)
    qda = np.full((PRE + n, 3), np.nan)
    qa[:PRE] = qref[0]
    qda[:PRE] = 0.0
    hists = [ob.JointHistory(cap, qa[:, j], qda[:, j], cap + ob.ms(a)) for j, a in enumerate(ages_ms)]
    for j, h in enumerate(hists):          # share storage with qa, qda
        h.q, h.qd = qa[:, j], qda[:, j]
    exp, arr, _ = ob.frame_schedule(n // 33 + 2)

    out = {k: np.full((n, 6), np.nan) for k in ("q", "qd", "ctrl", "force")}
    out["fb"] = np.full((n, 3), np.nan)
    out["fb_qd"] = np.full((n, 3), np.nan)
    out["fb_time"] = np.full((n, 3), -1, np.int64)       # represented time of each joint's feedback
    out["fb_frame"] = np.full(n, -1, np.int64)
    out["ncon"] = np.zeros(n, np.int32)
    out["table_contact"] = np.zeros(n, bool)
    out["ctrl_clipped"] = np.zeros(n, bool)
    stop = None
    held = None
    table = model.geom("table").id
    for k in range(n):
        t = k * ob.TICK
        # (1) sample the state at t
        out["q"][k] = d.qpos
        out["qd"][k] = d.qvel
        out["force"][k] = d.actuator_force
        out["ncon"][k] = d.ncon
        out["table_contact"][k] = any(table in (c.geom1, c.geom2) for c in d.contact[:d.ncon])
        qa[PRE + k] = d.qpos[scene.ACTIVE_IDX]
        qda[PRE + k] = d.qvel[scene.ACTIVE_IDX]
        # (2) deliveries: implicit in the histories' arrival times; (3) the controller
        if arrangement == "image_aligned" and k >= switch_ms:
            f = ob.latest_frame(arr, t)
            if held is None or held[0] != f:
                fq, fqd, ok = ob.select_at(hists, exp[f], t)
                if ok.all():
                    held = (f, fq, fqd, np.full(3, exp[f]))
            _, fb, fbd, ft = held
            out["fb_frame"][k] = held[0]
        else:
            fb, fbd, ft = ob.select_latest(hists, t)
        fb = fb.copy()
        if perturb is not None and k == perturb[0]:
            fb += perturb[1]
        out["fb"][k], out["fb_qd"][k], out["fb_time"][k] = fb, fbd, ft
        u = scene.full_q(qref[k] + KO * (qref[k] - fb))
        uc = np.clip(u, lo, hi)
        out["ctrl_clipped"][k] = np.any(uc != u)
        d.ctrl[:] = uc
        out["ctrl"][k] = uc
        # stop rules, checked on the sampled state
        err = np.abs(d.qpos[scene.ACTIVE_IDX] - qref[k])
        if not np.all(np.isfinite(d.qpos)):
            stop = (k, "non-finite state")
        elif err.max() > BOUND_TRACK:
            stop = (k, f"tracking error {err.max():.3f} rad > {BOUND_TRACK}")
        elif np.any(d.qpos < jlo + BOUND_LIMIT) or np.any(d.qpos > jhi - BOUND_LIMIT):
            stop = (k, "joint within 5 mrad of its range limit")
        if stop:
            break                      # the unfilled tail stays NaN / -1
        # (5) apply over [t, t + 1 ms)
        mujoco.mj_step(model, d)
    out["n"] = n if stop is None else stop[0] + 1
    out["stop"] = stop
    out["force_saturated"] = np.abs(out["force"]) >= FORCE_SAT - 1e-9
    return out
