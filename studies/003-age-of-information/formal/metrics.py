"""Study 003 formal metrics (PROTOCOL.md v1.0 section 6)."""
import math

import numpy as np

import core

EPS = np.finfo(float).eps
PLAN_PHASES = {"P1": (100, 311), "P2": (311, 600), "P3": (600, 889), "P4": (889, 1100)}  # ms


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def amax(x):
    return float(np.max(np.abs(x)))


def signed(x):
    return {"mean": float(np.mean(x)), "rms": rms(x), "max_abs": amax(x)}


def age_stats(age_ms):
    s = np.sort(np.asarray(age_ms, float))
    return {"mean": float(s.mean()), "sd": float(s.std()), "max": float(s[-1]),
            "p95": float(s[math.ceil(0.95 * len(s)) - 1])}


def continuous_mean_ms(run, lo, hi):
    """Exact time average over [lo, hi) of the right-continuous age t - c(t) (deliveries take
    effect at their instant, whatever the receiver order)."""
    d = run.obs["arrival"] >= 0
    arr = run.obs["arrival"][d]
    cap = run.obs["capture"][d]
    order = np.argsort(arr, kind="stable")
    arr, cap = arr[order], cap[order]
    i = np.arange(lo, hi)
    idx = np.searchsorted(arr, i, side="right") - 1
    if np.any(idx < 0):
        raise ValueError("no observation delivered at the start of the interval")
    return (float(np.mean(i - cap[idx])) + 0.5) * core.TICK * 1e3


def flow(run, lo, hi):
    o = run.obs
    c, a, s, x = o["capture"], o["arrival"], o["start"], o["discard_tick"]

    def in_sys(b):
        live = (c < b) & ((a < 0) | (a >= b)) & ((x < 0) | (x >= b))
        fl = live & (s >= 0) & (s < b) if isinstance(run.source, core.Stage) else live
        return int(live.sum()), int(fl.sum())

    s0, f0 = in_sys(lo)
    s1, f1 = in_sys(hi)
    within = lambda v: int(np.sum((v >= lo) & (v < hi)))
    return {"captured": within(c), "delivered": within(a), "discarded": within(x),
            "in_system_start": s0, "in_flight_start": f0, "waiting_start": s0 - f0,
            "in_system_end": s1, "in_flight_end": f1, "waiting_end": s1 - f1,
            "incomplete_at_horizon": int(np.sum((a < 0) & (x < 0)))}


def window_sel(run, lo, hi):
    t = run.rx["tick"]
    return (t >= lo) & (t < hi)


def age_block(run, lo, hi):
    sel = window_sel(run, lo, hi)
    age = run.rx_age()[sel]
    if np.any(age < 0):
        raise ValueError("receiver holds no observation inside the window")
    o = run.obs
    held = run.rx["held"][sel]
    dl = (o["arrival"] >= lo) & (o["arrival"] < hi)
    stage = isinstance(run.source, core.Stage)
    out = {"age_ms": age_stats(age * core.TICK * 1e3),
           "age_ms_continuous_mean": continuous_mean_ms(run, lo, hi),
           "flow": flow(run, lo, hi),
           "distinct_consumed": int(len(np.unique(held))),
           "delivered_never_consumed": int(np.sum(dl & (o["first_consumed"] < 0))),
           "waiting": {"mean": float(run.rx["waiting"][sel].mean()), "max": int(run.rx["waiting"][sel].max())},
           "in_flight": {"mean": float(run.rx["in_flight"][sel].mean()), "max": int(run.rx["in_flight"][sel].max())},
           "arrival_to_use_ms": _ms_stats((o["first_consumed"] - o["arrival"])[dl & (o["first_consumed"] >= 0)])}
    if stage:
        out["queue_wait_ms"] = _ms_stats((o["start"] - o["capture"])[dl])
        out["service_ms"] = _ms_stats((o["arrival"] - o["start"])[dl])
    else:
        out["transport_delay_ms"] = _ms_stats((o["arrival"] - o["capture"])[dl])
    return out


def _ms_stats(ticks):
    if len(ticks) == 0:
        return None
    v = np.asarray(ticks, float) * core.TICK * 1e3
    return {"mean": float(v.mean()), "max": float(v.max()), "min": float(v.min())}


def inner_product(eP, eD):
    cross = float(np.mean(eP * eD))
    den = rms(eP) * rms(eD)
    return {"cross": cross, "normalized": cross / den if den > 0 else None}


def identity_checks(s, qref, qh, qdh, q, qd, kp, kd):
    resid = s["err"] - (s["eP"] + s["eD"])
    scale = kp * (np.abs(qref - qh) + np.abs(qref - q)) + kd * (np.abs(qdh) + np.abs(qd))
    e2, p2, d2 = np.mean(s["err"] ** 2), np.mean(s["eP"] ** 2), np.mean(s["eD"] ** 2)
    sq = float(e2 - p2 - d2 - 2 * np.mean(s["eP"] * s["eD"]))
    return {"per_sample_max_resid": float(np.max(np.abs(resid))) if len(resid) else 0.0,
            "per_sample_ok": bool(np.all(np.abs(resid) <= 4 * EPS * scale)),
            "squared_resid": sq, "squared_ok": bool(abs(sq) <= 1e-12 * (p2 + d2) + 1e-300)}


def state_block(run, est, terms, rec, qref, cfg, lo, hi):
    sel = window_sel(run, lo, hi)
    t = run.rx["tick"][sel]
    q, qd = rec["q"][t], rec["qd"][t]
    eq, eqd = est["q"][sel] - q, est["qd"][sel] - qd
    e, eP, eD = terms["err"][sel], terms["eP"][sel], terms["eD"][sel]
    i_max = int(np.argmax(np.abs(e)))
    out = {"pos_err_mrad": {k: 1e3 * v for k, v in signed(eq).items()},
           "vel_err_rad_s": signed(eqd),
           "tau_err": {**signed(e), "t_of_max_abs_ms": float(t[i_max] * core.TICK * 1e3)},
           "tau_fresh_rms": rms(terms["tau_fresh"][sel]),
           "eP": signed(eP), "eD": signed(eD), **inner_product(eP, eD),
           "identity": identity_checks({k: v[sel] for k, v in terms.items()}, qref[sel],
                                       est["q"][sel], est["qd"][sel], q, qd, cfg["kp"], cfg["kd"])}
    out["tau_err_rms_over_fresh_rms"] = out["tau_err"]["rms"] / out["tau_fresh_rms"]
    if est["horizon"] is not None:
        out["horizon_err_ms_mean"] = float(np.mean(est["horizon"][sel] - run.rx_age()[sel])) * core.TICK * 1e3
    return out


def joint_boundaries(rec):
    """Fixed method (PROTOCOL 6): receiver-rate velocity, 1 ms central-difference acceleration."""
    n = len(rec["qd"]) // core.RX
    v = rec["qd"][np.arange(n) * core.RX]
    a = np.full(n, np.nan)
    a[1:-1] = (v[2:] - v[:-2]) / (2 * core.RX * core.TICK)
    kv = int(np.argmax(v))
    k_amax = int(np.nanargmax(a[: kv + 1]))
    k_amin = kv + int(np.nanargmin(a[kv:]))
    return {"accel_max": k_amax, "vel_peak": kv, "accel_min": k_amin}


def joint_phases(b):
    return {"J1": (100, b["accel_max"]), "J2": (b["accel_max"], b["vel_peak"]),
            "J3": (b["vel_peak"], b["accel_min"]), "J4": (b["accel_min"], 1100),
            "PP1-before": (b["vel_peak"] - 300, b["vel_peak"]),
            "PP1-after": (b["vel_peak"], b["vel_peak"] + 300)}


def overload(run):
    o = run.obs
    d = o["arrival"] >= 0
    lag = (o["arrival"] - o["capture"])[d]
    sel = window_sel(run, *core.W)
    t_ms = run.rx["tick"][sel] * core.TICK * 1e3
    age = run.rx_age()[sel] * core.TICK * 1e3
    back = run.rx["waiting"][sel].astype(float)
    slope = lambda y: float(np.polyfit(t_ms, y, 1)[0])
    out = {"delivery_age_increments_ms": sorted(set((np.diff(lag) * core.TICK * 1e3).round(9).tolist())),
           "age_slope_ms_per_ms": slope(age), "backlog_slope_per_s": slope(back) * 1e3}
    if isinstance(run.source, core.Stage) and run.offset == 0:
        P, S = run.source.period, run.source.service
        tk = run.rx["tick"][sel]
        out["backlog_equals_analytic"] = bool(np.all(run.rx["waiting"][sel] == tk // P - tk // S))
    return out
