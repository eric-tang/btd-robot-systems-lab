"""Study 003 formal: derivation of the pre-execution predictions (PROTOCOL.md section 7).

Independent of the formal core (core.py): schedules are built by closed-form recursions
(start = max(capture, previous finish); latest-only picks the newest eligible capture), not by the
tick-by-tick event loop, and receiver ages by binary search. Error predictions use the PLAN only:
the joint is modelled as the plan delayed by lag = (b + Kd)/Kp = 46.67 ms. The recording is not read.

    python derive_predictions.py  ->  predictions.json
"""
import json
import math
from pathlib import Path

import numpy as np

TICK_MS = 0.1
RX = 10
W = (1000, 11000)
HORIZON = 20000
KP, KD, J, B = 9.0, 0.4, 0.01, 0.02
LAG = (B + KD) / KP

CONFIGS = {
    "I-1k-d0":       dict(kind="transport", period=10, delays=(0,)),
    "I-1k-d4":       dict(kind="transport", period=10, delays=(40,)),
    "II-100-fifo-s80":   dict(kind="stage", period=100, service=80, policy="fifo"),
    "II-200-fifo-s80":   dict(kind="stage", period=50, service=80, policy="fifo"),
    "II-200-latest-s80": dict(kind="stage", period=50, service=80, policy="latest"),
    "II-100-fifo-s79":   dict(kind="stage", period=100, service=79, policy="fifo"),
    "II-200-latest-s79": dict(kind="stage", period=50, service=79, policy="latest"),
    "III-100-d8":        dict(kind="transport", period=100, delays=(80,)),
    "III-100-alt5-11":   dict(kind="transport", period=100, delays=(50, 110)),
    "III-100-d11":       dict(kind="transport", period=100, delays=(110,)),
}
SENS_ALT_REVERSED = dict(kind="transport", period=100, delays=(110, 50))
OFFSETS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 20, 25)


def schedule(cfg, offset, order="spec"):
    """Return capture and arrival ticks of delivered observations (arrival < HORIZON), in arrival
    order. Offsets are taken modulo the capture period."""
    o = offset % cfg["period"]
    caps = np.arange(o, HORIZON, cfg["period"])
    if cfg["kind"] == "transport":
        d = np.array([cfg["delays"][n % len(cfg["delays"])] for n in range(len(caps))])
        arr = caps + d
        keep = arr < HORIZON
        return caps[keep], arr[keep]
    S = cfg["service"]
    c_out, a_out = [], []
    if cfg["policy"] == "fifo":
        free = -1
        for c in caps:
            start = max(c, free)
            free = start + S
            if free < HORIZON:
                c_out.append(c)
                a_out.append(free)
        return np.array(c_out), np.array(a_out)
    # latest-only: at each moment the server becomes free, start the newest capture not yet
    # started; earlier ones were replaced. start_first: a capture at that same instant is not
    # yet visible, unless nothing else is waiting (then the idle server starts it).
    last, f = -1, None
    while True:
        nxt = last + 1
        if nxt >= len(caps):
            break
        if f is None or caps[nxt] > f:
            j = nxt
            f = caps[nxt]
        else:
            lim = f if order != "start_first" else f - 1
            js = np.flatnonzero((np.arange(len(caps)) > last) & (caps <= lim))
            j = js[-1] if len(js) else nxt
        finish = f + S
        if finish >= HORIZON:
            break
        c_out.append(caps[j])
        a_out.append(finish)
        last, f = j, finish
    return np.array(c_out), np.array(a_out)


def receiver_ages(caps, arrs, order="spec"):
    t = np.arange(W[0], W[1], RX)
    side = "right" if order != "rx_first" else "left"   # spec: an arrival at t is visible at t
    idx = np.searchsorted(arrs, t, side=side) - 1
    assert np.all(idx >= 0)
    return t, t - caps[idx], idx


def continuous_mean_ms(caps, arrs):
    i = np.arange(W[0], W[1])
    idx = np.searchsorted(arrs, i, side="right") - 1
    return float(np.mean(i - caps[idx]) + 0.5) * TICK_MS


def age_stats(age_ticks):
    a = age_ticks * TICK_MS
    s = np.sort(a)
    return {"mean": float(a.mean()), "sd": float(a.std()), "max": float(a.max()),
            "p95": float(s[math.ceil(0.95 * len(s)) - 1])}


# ------------------------------------------------------------------ plan-only error model

def plan_state(t):
    s = np.clip(t - 0.1, 0.0, 1.0)
    q = 10 * s**3 - 15 * s**4 + 6 * s**5
    v = np.where((s > 0) & (s < 1), 30 * s**2 * (1 - s)**2, 0.0)
    a = np.where((s > 0) & (s < 1), 60 * s * (1 - s) * (1 - 2 * s), 0.0)
    return q, v, a


def model_errors(t_ticks, cap_ticks, arr_ticks, method, nominal=80):
    t, c = t_ticks * 1e-4, cap_ticks * 1e-4
    q, v, _ = plan_state(t - LAG)
    qc, vc, _ = plan_state(c - LAG)
    if method == "raw":
        h = 0 * t
    elif method == "nominal":
        h = (nominal + (t_ticks - arr_ticks)) * 1e-4
    else:
        h = t - c
    eq = qc + vc * h - q
    eqd = vc - v
    eP, eD = -KP * eq, -KD * eqd
    e = eP + eD
    _, vf, af = plan_state(t - LAG)
    tau = J * af + B * vf
    r = lambda x: float(np.sqrt(np.mean(x**2)))
    return {"pos_err_mrad_rms": 1e3 * r(eq), "pos_err_mrad_mean": 1e3 * float(eq.mean()),
            "tau_err_rms": r(e), "tau_err_mean": float(e.mean()), "eP_rms": r(eP), "eD_rms": r(eD),
            "tau_fresh_rms_model": r(tau)}


PLAN_PHASES = {"P1": (1000, 3110), "P2": (3110, 6000), "P3": (6000, 8890), "P4": (8890, 11000)}
# Joint phases predicted from the model: plan extrema + lag, at the nearest release (the protocol's
# method takes the arg-extremum over releases).
JOINT_PRED = {k: round((x + LAG) * 1000) for k, x in
              (("accel_max", 0.1 + 0.5 - math.sqrt(3) / 6), ("vel_peak", 0.6),
               ("accel_min", 0.1 + 0.5 + math.sqrt(3) / 6))}


def main():
    out = {"note": "Derived before execution from schedules and the plan only; recording not read.",
           "lag_ms": LAG * 1e3, "joint_phase_boundaries_ms_predicted": JOINT_PRED,
           "configs": {}, "alt_reversed": {}}
    J1 = (1000, JOINT_PRED["accel_max"] * 10)
    jp = {"J1": J1, "J2": (J1[1], JOINT_PRED["vel_peak"] * 10),
          "J3": (JOINT_PRED["vel_peak"] * 10, JOINT_PRED["accel_min"] * 10),
          "J4": (JOINT_PRED["accel_min"] * 10, 11000)}

    def one(cfg, off, order):
        caps, arrs = schedule(cfg, off, order)
        t, age, idx = receiver_ages(caps, arrs, order)
        rec = {"age_ms": age_stats(age), "age_ms_continuous_mean": continuous_mean_ms(caps, arrs)}
        methods = ("raw", "nominal", "timestamp") if cfg["kind"] == "transport" and cfg["period"] == 100 \
            else ("raw",)
        rec["errors_model"] = {}
        for m in methods:
            e = model_errors(t, caps[idx], arrs[idx], m)
            if off == 0 and order == "spec":
                e["phases"] = {}
                for name, (lo, hi) in {**PLAN_PHASES, **jp}.items():
                    s = (t >= lo) & (t < hi)
                    e["phases"][name] = model_errors(t[s], caps[idx][s], arrs[idx][s], m)
                if m == "nominal":
                    h_nom = 80 + (t - arrs[idx])
                    e["nominal_horizon_err_ms_mean"] = float(np.mean(h_nom - (t - caps[idx]))) * TICK_MS
            rec["errors_model"][m] = e
        all_caps = np.arange(off % cfg["period"], HORIZON, cfg["period"])
        rec["captured_in_W"] = int(np.sum((all_caps >= W[0]) & (all_caps < W[1])))
        rec["delivered_in_W"] = int(np.sum((arrs >= W[0]) & (arrs < W[1])))
        return rec

    for cid, cfg in CONFIGS.items():
        out["configs"][cid] = {"offsets": {}, "orders": {}}
        for off in OFFSETS:
            out["configs"][cid]["offsets"][str(off)] = one(cfg, off, "spec")
        for order in ("rx_first", "start_first"):
            out["configs"][cid]["orders"][order] = one(cfg, 0, order)
    for off in OFFSETS:
        out["alt_reversed"][str(off)] = one(SENS_ALT_REVERSED, off, "spec")

    # Cycle means (steady periodic schedules): one full joint cycle of capture, service and
    # receiver grids starting at 100 ms, at offset 0, spec order.
    cyc = {"I-1k-d0": 10, "I-1k-d4": 10, "II-100-fifo-s80": 100, "II-200-latest-s80": 400,
           "II-100-fifo-s79": 100, "II-200-latest-s79": 3950, "III-100-d8": 100,
           "III-100-alt5-11": 200, "III-100-d11": 100}
    out["cycle_means_ms"] = {}
    for cid, C in cyc.items():
        caps, arrs = schedule(CONFIGS[cid], 0)
        t = np.arange(W[0], W[0] + C, RX)
        idx = np.searchsorted(arrs, t, side="right") - 1
        out["cycle_means_ms"][cid] = {"cycle_ms": C * TICK_MS,
                                      "receiver_sampled": float(np.mean(t - caps[idx])) * TICK_MS}
    # FIFO overload: analytic slopes.
    out["fifo_200_s80_analytic"] = {"delivery_age_increment_ms_per_completion": 3.0,
                                    "age_growth_ms_per_ms": 30 / 80, "backlog_growth_per_s": 200 - 125,
                                    "completed_per_s": 125}
    Path(__file__).with_name("predictions.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main()
