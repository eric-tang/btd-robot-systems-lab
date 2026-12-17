"""Plan-model predictions for the formal run (PROTOCOL.md v1.0 section 7). Reads no trace.

    python formal/derive_predictions.py        # writes formal/predictions.json

Plan model: the arm is exactly at q_ref (the reference motion), locked joints exactly at their
nominal values; between ticks q_ref is interpolated linearly. Schedules are computed here with
closed-form integer arithmetic (not with core's buffers): the newest sample of a joint with age
a at release t (integer ms) is t - a; the latest common time is t - max(a); the selected frame
is the largest n with n * 100/3 ms + delay(n) <= t. The scoring functions (tool pose, ray-plane
estimate, decomposition, statistics) are shared with the run; the inputs are not.
"""
import hashlib
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import core  # noqa: E402
import evaluate as ev  # noqa: E402
import motion  # noqa: E402
import obsbuf as ob  # noqa: E402
import scene  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())


class Plan:
    def __init__(self, qref):
        self.qref = qref

    def q6(self, u):
        k, rem = divmod(int(u), ob.TICK)
        qa = self.qref[k] if rem == 0 else self.qref[k] + rem / ob.TICK * (self.qref[k + 1] - self.qref[k])
        return scene.full_q(qa)


def frame_at(t, delays_ms):
    """Exposure and arrival (units) of the newest frame delivered by t: closed form, then a
    short downward search (delays are bounded by 24 ms < one frame period + 20 ms)."""
    dl = [d * ob.U_PER_MS for d in delays_ms]
    n = t // ob.FRAME
    while n >= 0 and n * ob.FRAME + dl[n % len(dl)] > t:
        n -= 1
    if n < 0:
        raise LookupError("no frame delivered")
    return n * ob.FRAME, n * ob.FRAME + dl[n % len(dl)]


def plan_select(plan, ages_ms, method, t, exposure):
    ages = np.array(ages_ms) * ob.U_PER_MS
    if method == "latest":
        rep = t - ages
        qa = np.array([plan.q6(r)[scene.ACTIVE_IDX][j] for j, r in enumerate(rep)])
    elif method == "common":
        rep = np.full(3, t - ages.max())
        qa = plan.q6(rep[0])[scene.ACTIVE_IDX]
    else:
        rep = np.full(3, exposure)
        qa = plan.q6(exposure)[scene.ACTIVE_IDX]
    return core.Selection(qa, rep.astype(np.int64), rep.astype(np.int64), np.zeros(3, bool), True)


def run_releases(kin, plan, table, phase_ms, delays_ms, deliveries=None):
    deliveries = deliveries or CFG["deliveries_ms"]
    cache = {}

    def frame_fn(t):
        if t not in cache:
            e, a = frame_at(t, delays_ms)
            q6 = plan.q6(e)
            p, R = kin.camera(q6)
            cache[t] = (e, scene.bearing(p, R, scene.MARK_POS), q6, a)
        return cache[t]

    rows = core.evaluate_releases(
        kin, core.release_ticks(phase_ms), table, CFG["scored_segments"], list(deliveries), CFG["selections"],
        lambda dl, m, t, e: plan_select(plan, deliveries[dl], m, t, e), frame_fn, plan.q6,
        CFG["mechanism"]["segments"], CFG["mechanism"]["pairs"])
    return core.summarise(rows, CFG["scored_segments"], list(deliveries), CFG["selections"])


def a_1khz(kin, plan, table):
    """A diagnostic at every tick of each scored segment, the five joint-age cases."""
    out = {}
    for case, ages in CFG["A_cases_ms"].items():
        out[case] = {}
        for nm, s, e in table:
            if nm not in CFG["scored_segments"]:
                continue
            pos, ori = [], []
            for k in range(s, e):
                qa = np.array([plan.qref[k - a, j] for j, a in enumerate(ages)])
                p, R = kin.tool(scene.full_q(qa))
                pt, Rt = kin.tool(scene.full_q(plan.qref[k]))
                pos.append(np.linalg.norm(p - pt) * 1e3)
                ori.append(core.rot_angle(R, Rt) * 1e3)
            out[case][nm] = {"pos_mm": core.stats(pos), "ori_mrad": core.stats(ori)}
            if case in ("mixed", "reversed"):
                pts = np.array([[plan.qref[k - a, j] for j, a in enumerate(ages)] for k in range(s, e)])
                d, _ = ev.min_distance_to_path(pts, plan.qref)
                out[case][nm]["min_joint_distance_mrad"] = {"rms": float(np.sqrt((d * d).mean()) * 1e3),
                                                            "max": float(d.max() * 1e3)}
    return out


def camera_paths(kin, qref, table):
    """Reference camera-centre paths of matched-A and matched-B, compared tick by tick."""
    seg = {nm: (s, e) for nm, s, e in table}
    (sa, ea), (sb, eb) = seg["matched-A"], seg["matched-B"]
    pa = np.array([kin.camera(scene.full_q(qref[k]))[0] for k in range(sa, ea)])
    pb = np.array([kin.camera(scene.full_q(qref[k]))[0] for k in range(sb, eb)])
    return {"max_centre_difference_mm": float(np.abs(pa - pb).max() * 1e3),
            "centre_travel_mm": float(np.ptp(pa[:, 0]) * 1e3)}


def main():
    kin = scene.Kinematics(scene.build_model())
    qref, table = motion.build_reference(kin)
    plan = Plan(qref)
    cam = CFG["camera"]["delay_ms"]
    irr = CFG["sensitivity"]["irregular"]
    out = {"label": "analytical plan model (q_ref only); approximations, not acceptance criteria",
           "config_sha256": hashlib.sha256((HERE / "config.json").read_bytes()).hexdigest(),
           "reference_sha256": hashlib.sha256(np.ascontiguousarray(qref).tobytes()).hexdigest(),
           "segments": table,
           "camera_paths_reference": camera_paths(kin, qref, table),
           "A_1khz": a_1khz(kin, plan, table),
           "primary_phase0": run_releases(kin, plan, table, 0, (cam,)),
           "sensitivity_phase50": run_releases(kin, plan, table, 50, (cam,)),
           "sensitivity_irregular": {
               str(ph): {"constant": run_releases(kin, plan, table, ph, (irr["compare_with_constant_ms"],)),
                         "irregular": run_releases(kin, plan, table, ph, tuple(irr["camera_delays_ms"]))}
               for ph in irr["phases_ms"]}}
    (HERE / "predictions.json").write_text(json.dumps(out, indent=1) + "\n")
    print("wrote predictions.json")


if __name__ == "__main__":
    main()
