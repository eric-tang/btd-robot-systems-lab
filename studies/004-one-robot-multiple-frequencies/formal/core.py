"""Study 004 formal core: frame enumeration, arrival-checked selection, estimator, decomposition.

Reuses the pilot's time base (obsbuf: integer units of 1/3 us), scene, kinematics and scoring
helpers. What is new here (PROTOCOL.md v1.0, section 3):
  * frames are enumerated on the half-open run [0, 12 s): 360 exposures, index 0..359;
  * camera delay may vary by frame index (a repeating sequence), delivery stays in order;
  * every selection returns the arrival of each sample it used and asserts it is <= the
    consumption time; a missing bracket is reported (NaN, missing flag), never guessed;
  * the mark estimate takes the bearing, the camera calibration and the plane, never the mark;
  * the mark error is decomposed into camera-position and camera-orientation contributions.
"""
from dataclasses import dataclass

import numpy as np

import obsbuf as ob
import scene

RUN_END = ob.ms(12_000)
MECH_PART_FLOOR_MM = 1e-6        # below this RMS a decomposition part is numerical noise
SCORED_START = ob.ms(1_000)


# ------------------------------------------------------------------ frames
@dataclass
class Frames:
    index: np.ndarray
    exposure: np.ndarray        # units
    delay: np.ndarray           # units
    arrival: np.ndarray         # units
    delivery_tick: np.ndarray   # first tick at or after arrival (units)


def enumerate_frames(start, end, period=ob.FRAME, delays_ms=(20,), phase=0):
    """Frames exposed in the half-open interval [start, end). Delay of frame n is
    delays_ms[n mod len(delays_ms)]."""
    n0 = -(-(start - phase) // period)
    n1 = -(-(end - phase) // period)               # first index with exposure >= end
    idx = np.arange(n0, n1, dtype=np.int64)
    exp = phase + idx * period
    dl = np.array([ob.ms(d) for d in delays_ms], np.int64)[idx % len(delays_ms)]
    arr = exp + dl
    if np.any(np.diff(arr) <= 0):
        raise ValueError("delivery out of order is not modelled")
    return Frames(idx, exp, dl, arr, ob.tick_at_or_after(arr))


def count_delivered(fr, end):
    """Frames whose arrival tick falls inside the run [0, end)."""
    return int((fr.delivery_tick < end).sum())


def latest_frame(fr, t):
    """Position (in fr) of the newest frame delivered by consumption time t, or -1."""
    i = int(np.searchsorted(fr.arrival, t, side="right")) - 1
    assert i < 0 or fr.arrival[i] <= t
    return i


def release_ticks(phase_ms, start=SCORED_START, end=RUN_END, period=ob.VIS_PERIOD):
    """10 Hz consumer releases phase + k * 100 ms inside [start, end)."""
    return ob.releases(start, end, period=period, phase=ob.ms(phase_ms) % period)


# ------------------------------------------------------------------ selection
@dataclass
class Selection:
    q: np.ndarray              # active joint values (NaN where missing)
    rep: np.ndarray            # represented time per joint (units)
    used_arrival: np.ndarray   # latest arrival among the samples each joint used (units)
    missing: np.ndarray        # per joint: a needed sample had not arrived
    ok: bool


class Histories:
    """The recorded 1 kHz active-joint trace as three delivered histories.

    Sample k of joint j is captured at k ms and arrives ages_ms[j] later. No pre-start
    history: the run starts at t = 0 and the scored span starts at 1 s."""

    def __init__(self, q_active, ages_ms):
        q_active = np.asarray(q_active, float)
        self.cap = np.arange(len(q_active), dtype=np.int64) * ob.TICK
        self.q = q_active
        self.age = np.array([ob.ms(a) for a in ages_ms], np.int64)
        self.arr = self.cap[None, :] + self.age[:, None]          # (3, n)

    def _delivered(self, j, t):
        return int(np.searchsorted(self.arr[j], t, side="right"))

    def latest(self, t):
        q, rep, used, miss = (np.full(3, np.nan), np.full(3, -1, np.int64),
                              np.full(3, -1, np.int64), np.zeros(3, bool))
        for j in range(3):
            n = self._delivered(j, t)
            if n == 0:
                miss[j] = True
                continue
            q[j], rep[j], used[j] = self.q[n - 1, j], self.cap[n - 1], self.arr[j, n - 1]
        return Selection(q, rep, used, miss, not miss.any())

    def at(self, tau, t):
        """Each joint at represented time tau: the exact sample, or linear interpolation
        between the two bracketing samples; both must have arrived by t."""
        q, used, miss = np.full(3, np.nan), np.full(3, -1, np.int64), np.zeros(3, bool)
        i1 = int(np.searchsorted(self.cap, tau, side="left"))
        exact = i1 < len(self.cap) and self.cap[i1] == tau
        for j in range(3):
            if exact:
                need = [i1]
            elif 0 < i1 < len(self.cap):
                need = [i1 - 1, i1]
            else:
                miss[j] = True
                continue
            if self.arr[j, need[-1]] > t:
                miss[j] = True
                continue
            used[j] = self.arr[j, need[-1]]
            if exact:
                q[j] = self.q[i1, j]
            else:
                c0, c1 = self.cap[i1 - 1], self.cap[i1]
                w = (tau - c0) / (c1 - c0)
                q[j] = self.q[i1 - 1, j] + w * (self.q[i1, j] - self.q[i1 - 1, j])
        return Selection(q, np.full(3, tau, np.int64), used, miss, not miss.any())

    def select(self, method, t, exposure=None):
        if method == "latest":
            s = self.latest(t)
        elif method == "common":
            lt = self.latest(t)
            if not lt.ok:
                return lt
            s = self.at(int(lt.rep.min()), t)
        elif method == "exposure":
            s = self.at(int(exposure), t)
        else:
            raise ValueError(method)
        assert np.all(s.used_arrival[~s.missing] <= t), "a selection read a sample before it arrived"
        assert np.all(s.rep[~s.missing] <= t)
        return s


# ------------------------------------------------------------------ truth
class Truth:
    """Simulator truth: recorded state at ticks; cubic Hermite between ticks (exposure truth)."""

    def __init__(self, q6, qd6):
        self.q, self.qd = np.asarray(q6), np.asarray(qd6)

    def at(self, u, method="hermite"):
        k, rem = divmod(int(u), ob.TICK)
        if rem == 0:
            return self.q[k].copy()
        w = rem / ob.TICK
        if method == "linear":
            return self.q[k] + w * (self.q[k + 1] - self.q[k])
        h = 1e-3
        h00, h10 = 2 * w**3 - 3 * w**2 + 1, w**3 - 2 * w**2 + w
        h01, h11 = -2 * w**3 + 3 * w**2, w**3 - w**2
        return h00 * self.q[k] + h10 * h * self.qd[k] + h01 * self.q[k + 1] + h11 * h * self.qd[k + 1]


def frame_truth(model, kin, truth, fr, ncon):
    """Exposure truth of every frame: joint state (Hermite), the ideal bearing to the mark from
    the exposure pose, and validity (field of view, occlusion, joint limits, contact at either
    bracketing tick). The bearing generator is the only place the mark position is used."""
    import mujoco
    d = mujoco.MjData(model)
    fov = model.cam_fovy[kin.cam]
    lo, hi = model.jnt_range.T
    n = len(fr.exposure)
    out = {"q": np.empty((n, 6)), "bearing": np.empty((n, 3)), "valid": np.zeros(n, bool),
           "reasons": [], "pixel": np.empty((n, 2)), "linear_vs_hermite_camera_m": np.empty(n)}
    for i, u in enumerate(fr.exposure):
        qt = truth.at(u)
        p, R = kin.camera(qt)
        b = scene.bearing(p, R, scene.MARK_POS)
        d.qpos[:] = qt
        mujoco.mj_kinematics(model, d)
        k0 = int(u) // ob.TICK
        k1 = min(k0 + (1 if int(u) % ob.TICK else 0), len(ncon) - 1)
        why = []
        if not scene.in_fov(b, fov):
            why.append("outside field of view")
        if scene.occluded(model, d, p, scene.MARK_POS):
            why.append("occluded")
        if ncon[k0] or ncon[k1]:
            why.append("contact")
        if np.any(qt < lo) or np.any(qt > hi):
            why.append("joint limit")
        pl, _ = kin.camera(truth.at(u, "linear"))
        out["q"][i], out["bearing"][i], out["valid"][i] = qt, b, not why
        out["pixel"][i] = scene.pixel(b, fov)
        out["linear_vs_hermite_camera_m"][i] = np.linalg.norm(pl - p)
        out["reasons"].append(why)
    return out


# ------------------------------------------------------------------ estimator
def mark_estimate(kin, q_active, b):
    """Ray from the estimated camera pose along bearing b, intersected with the known plane.
    Inputs: joint estimate (locked joints at their nominal LOCK values), bearing, calibration
    (the model's camera), plane. The mark position is not an input."""
    p, R = kin.camera(scene.full_q(q_active))
    return scene.intersect_plane(p, R, b)


def decompose(kin, q_active, q_true6, b):
    """Planar (x, y) mark error with the estimated pose, and its parts: estimated camera
    position with the true orientation, true position with the estimated orientation, and the
    nonlinear residual combined - position - orientation. Reference point: the estimate with
    the true exposure pose (equal to the mark within numerical precision)."""
    pe, Re = kin.camera(scene.full_q(q_active))
    pt, Rt = kin.camera(np.asarray(q_true6))
    ref = scene.intersect_plane(pt, Rt, b)[:2]
    comb = scene.intersect_plane(pe, Re, b)[:2] - ref
    pos = scene.intersect_plane(pe, Rt, b)[:2] - ref
    rot = scene.intersect_plane(pt, Re, b)[:2] - ref
    return {"combined": comb, "position": pos, "orientation": rot, "residual": comb - pos - rot}


# ------------------------------------------------------------------ paired evaluation at releases
def rot_angle(Ra, Rb):
    """Angle of the rotation between two orientations: ||Ra - Rb||_F = 2 sqrt(2) sin(angle / 2),
    which, unlike arccos of the trace, resolves angles near zero."""
    x = np.linalg.norm(np.asarray(Ra) - np.asarray(Rb)) / (2 * np.sqrt(2))
    return float(2 * np.arcsin(min(x, 1.0)))


def evaluate_releases(kin, releases, table, segments, deliveries, selections, select_fn, frame_fn, now_fn,
                      mech_segments=(), mech_pairs=()):
    """Score A (tool pose against current truth) and B (mark estimate from the selected frame's
    bearing) on the same records: the same release, the same selection, the same joint values.

    select_fn(delivery, method, t, exposure) -> Selection
    frame_fn(t) -> (frame exposure, bearing, exposure-truth q6, frame arrival)
    now_fn(t) -> truth q6 at t
    Returns {delivery: {method: {segment: summary}}} plus per-release rows."""
    seg_rows = {nm: (s * ob.TICK, e * ob.TICK) for nm, s, e in table if nm in segments}
    rows = []
    for t in releases:
        t = int(t)
        seg = next((nm for nm, (s, e) in seg_rows.items() if s <= t < e), None)
        if seg is None:
            continue
        exp, b, q_exp6, arr = frame_fn(t)
        assert arr <= t, "the selected frame had not arrived"
        q_now6 = now_fn(t)
        p_now, R_now = kin.tool(q_now6)
        for dl in deliveries:
            for m in selections:
                s = select_fn(dl, m, t, exp)
                row = {"t": t, "segment": seg, "delivery": dl, "method": m, "ok": s.ok,
                       "missing": s.missing.tolist(), "image_age_ms": float(ob.to_ms(t - exp)),
                       "joint_age_ms": ob.to_ms(t - s.rep).tolist(),
                       "skew_ms": float(ob.to_ms(s.rep.max() - s.rep.min()))}
                if s.ok:
                    q6 = scene.full_q(s.q)
                    p, R = kin.tool(q6)
                    row["A_vec_mm"] = ((p - p_now) * 1e3).tolist()
                    row["A_pos_mm"] = float(np.linalg.norm(p - p_now) * 1e3)
                    row["A_ori_mrad"] = rot_angle(R, R_now) * 1e3
                    est = mark_estimate(kin, s.q, b)
                    row["B_xy_mm"] = ((est - scene.MARK_POS)[:2] * 1e3).tolist()
                    row["B_mm"] = float(np.hypot(*row["B_xy_mm"]))
                    if seg in mech_segments and [dl, m] in [list(x) for x in mech_pairs]:
                        d = decompose(kin, s.q, q_exp6, b)
                        row["mech_mm"] = {k: (v * 1e3).tolist() for k, v in d.items()}
                rows.append(row)
    return rows


def summarise(rows, segments, deliveries, selections):
    out = {}
    for dl in deliveries:
        out[dl] = {}
        for m in selections:
            out[dl][m] = {}
            for seg in segments:
                r = [x for x in rows if x["delivery"] == dl and x["method"] == m and x["segment"] == seg]
                ok = [x for x in r if x["ok"]]
                xy = np.array([x["B_xy_mm"] for x in ok]).reshape(-1, 2)
                mu = xy.mean(0) if len(xy) else np.full(2, np.nan)
                d = {"releases": len(r), "scored": len(ok), "missing": len(r) - len(ok),
                     "image_age_ms": [min(x["image_age_ms"] for x in r), max(x["image_age_ms"] for x in r)] if r else None,
                     "joint_age_ms_mean": np.mean([x["joint_age_ms"] for x in ok], 0).tolist() if ok else None,
                     "skew_ms_max": max(x["skew_ms"] for x in ok) if ok else None,
                     "A_pos_mm": stats([x["A_pos_mm"] for x in ok]),
                     "A_ori_mrad": stats([x["A_ori_mrad"] for x in ok]),
                     "B_mm": stats([x["B_mm"] for x in ok]),
                     "B_bias_mm": float(np.hypot(*mu)) if len(xy) else None,
                     "B_bias_xy_mm": mu.tolist(),
                     "B_motion_rms_mm": float(np.sqrt(((xy - mu) ** 2).sum(1).mean())) if len(xy) else None}
                mech = [x["mech_mm"] for x in ok if "mech_mm" in x]
                if mech:
                    d["mechanism"] = mechanism_summary(mech)
                out[dl][m][seg] = d
    return out


def mechanism_summary(mech):
    """Signed decomposition over releases. RMS of each planar part; the normalized inner product
    E[pos . rot] / (rms pos * rms rot) (not a correlation: means are not removed); and whether
    the parts cancel (combined rms below the larger part) or reinforce."""
    P = {k: np.array([m[k] for m in mech]) for k in ("combined", "position", "orientation", "residual")}
    rms = {k: float(np.sqrt((v ** 2).sum(1).mean())) for k, v in P.items()}
    inner = float((P["position"] * P["orientation"]).sum(1).mean())
    denom = rms["position"] * rms["orientation"]
    defined = min(rms["position"], rms["orientation"]) > MECH_PART_FLOOR_MM
    return {"rms_mm": rms, "signed_mean_x_mm": {k: float(v[:, 0].mean()) for k, v in P.items()},
            "normalized_inner_product": inner / denom if defined else None,
            "cancel": bool(rms["combined"] < max(rms["position"], rms["orientation"])),
            "residual_share_of_combined": rms["residual"] / rms["combined"] if rms["combined"] > 0 else None}


# ------------------------------------------------------------------ statistics
def stats(x):
    """n, rms, p95 (nearest rank: sorted value number ceil(0.95 n)) and peak of magnitudes."""
    x = np.asarray(x, float)
    if x.size == 0:
        return {"n": 0, "rms": None, "p95": None, "peak": None}
    if not np.all(np.isfinite(x)):
        raise ValueError("non-finite value in a scored series")
    s = np.sort(x)
    return {"n": int(x.size), "rms": float(np.sqrt(np.mean(x * x))),
            "p95": float(s[int(np.ceil(0.95 * x.size)) - 1]), "peak": float(s[-1])}
