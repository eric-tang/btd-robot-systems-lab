"""Study 004 formal run: A (reconstruct the arm) and B (reconstruct the mark). PROTOCOL.md v1.0.

    python formal/run_formal.py --out formal/results/run-A

Refuses a dirty study tree. Steps (section 10): model checksums; the fresh-feedback baseline
twice (bitwise agreement and equality with the pilot baseline are the gate); the frozen trace
written once and read back under its hash; every comparison replays that file. Only baseline
generation drives the simulated arm. No closed-loop condition (C) is run.

Outputs (all but provenance.json are listed in SHA256SUMS and must be byte-identical on a repeat):
  baseline_trace.npy.gz   frozen trace, columns q[6] qd[6] ctrl[6] force[6] ncon (float64)
  summary.json            every aggregate, checks, prediction deviations and verdicts
  primary.csv, sensitivity.csv, frame_delivery.csv, a_1khz.csv, mechanism.csv, frames.csv,
  releases_primary.csv    machine-readable tables
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
import pathlib
import platform
import subprocess
import sys
import time

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
STUDY = HERE.parent
sys.path[:0] = [str(HERE), str(STUDY)]

import core  # noqa: E402
import evaluate as ev  # noqa: E402
import obsbuf as ob  # noqa: E402
import scene  # noqa: E402
import verdicts as vd  # noqa: E402

CFG = json.loads((HERE / "config.json").read_text())
SEGS = CFG["scored_segments"]
MOVING = CFG["moving_segments"]
TOL = CFG["tolerances"]


# ------------------------------------------------------------------ trace file
def trace_hash(r):
    h = hashlib.sha256()
    for k in ("q", "qd", "ctrl", "force"):
        h.update(np.ascontiguousarray(r[k][:r["n"]]).tobytes())
    return h.hexdigest()


def save_trace(path, r):
    n = r["n"]
    arr = np.concatenate([r["q"][:n], r["qd"][:n], r["ctrl"][:n], r["force"][:n],
                          r["ncon"][:n, None].astype(float)], 1)
    buf = io.BytesIO()
    np.save(buf, np.ascontiguousarray(arr))
    with open(path, "wb") as f, gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0) as g:
        g.write(buf.getvalue())


def load_trace(path, expected):
    with gzip.open(path, "rb") as g:
        arr = np.load(io.BytesIO(g.read()))
    r = {"q": arr[:, 0:6].copy(), "qd": arr[:, 6:12].copy(), "ctrl": arr[:, 12:18].copy(),
         "force": arr[:, 18:24].copy(), "ncon": arr[:, 24].astype(np.int32), "n": len(arr)}
    if trace_hash(r) != expected:
        raise RuntimeError("frozen trace does not match its hash")
    return r


# ------------------------------------------------------------------ tables
FIELDS = ["view", "phase_ms", "camera", "delivery", "method", "segment", "releases", "scored", "missing",
          "image_age_min_ms", "image_age_max_ms", "age_shoulder_ms", "age_elbow_ms", "age_wrist_ms", "skew_max_ms",
          "A_rms_mm", "A_p95_mm", "A_peak_mm", "A_ori_rms_mrad", "A_ori_p95_mrad", "A_ori_peak_mrad",
          "B_rms_mm", "B_p95_mm", "B_peak_mm", "B_bias_mm", "B_motion_rms_mm"]


def flatten(S, view, phase_ms, camera):
    rows = []
    for dl, by_m in S.items():
        for m, by_s in by_m.items():
            for seg, d in by_s.items():
                ag = d["joint_age_ms_mean"] or [None] * 3
                ia = d["image_age_ms"] or [None, None]
                rows.append({"view": view, "phase_ms": phase_ms, "camera": camera, "delivery": dl, "method": m,
                             "segment": seg, "releases": d["releases"], "scored": d["scored"], "missing": d["missing"],
                             "image_age_min_ms": ia[0], "image_age_max_ms": ia[1], "age_shoulder_ms": ag[0],
                             "age_elbow_ms": ag[1], "age_wrist_ms": ag[2], "skew_max_ms": d["skew_ms_max"],
                             "A_rms_mm": d["A_pos_mm"]["rms"], "A_p95_mm": d["A_pos_mm"]["p95"],
                             "A_peak_mm": d["A_pos_mm"]["peak"], "A_ori_rms_mrad": d["A_ori_mrad"]["rms"],
                             "A_ori_p95_mrad": d["A_ori_mrad"]["p95"], "A_ori_peak_mrad": d["A_ori_mrad"]["peak"],
                             "B_rms_mm": d["B_mm"]["rms"], "B_p95_mm": d["B_mm"]["p95"], "B_peak_mm": d["B_mm"]["peak"],
                             "B_bias_mm": d["B_bias_mm"], "B_motion_rms_mm": d["B_motion_rms_mm"]})
    return rows


def write_csv(path, rows, fields=None):
    fields = fields or list(rows[0])
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: (repr(v) if isinstance(v, float) else v) for k, v in r.items()})


# ------------------------------------------------------------------ the run
class Run:
    def __init__(self, model, kin, trace, table):
        self.m, self.kin, self.r, self.table = model, kin, trace, table
        self.q, self.qd = trace["q"], trace["qd"]
        self.qa = self.q[:, scene.ACTIVE_IDX]
        self.truth = core.Truth(self.q, self.qd)
        self.seg = {nm: (s, e) for nm, s, e in table}
        self.ft_cache = {}

    def frames(self, delays_ms):
        key = tuple(delays_ms)
        if key not in self.ft_cache:
            fr = core.enumerate_frames(0, core.RUN_END, delays_ms=delays_ms)
            self.ft_cache[key] = (fr, core.frame_truth(self.m, self.kin, self.truth, fr, self.r["ncon"]))
        return self.ft_cache[key]

    def histories(self):
        return {dl: core.Histories(self.qa, ages) for dl, ages in CFG["deliveries_ms"].items()}

    def releases(self, phase_ms, delays_ms):
        fr, ft = self.frames(delays_ms)
        H = self.histories()

        def frame_fn(t):
            i = core.latest_frame(fr, t)
            if not ft["valid"][i]:
                raise RuntimeError(f"invalid frame {i} selected at {t}")     # none in feasibility
            return fr.exposure[i], ft["bearing"][i], ft["q"][i], fr.arrival[i]

        rows = core.evaluate_releases(
            self.kin, core.release_ticks(phase_ms), self.table, SEGS, list(H), CFG["selections"],
            lambda dl, m, t, e: H[dl].select(m, t, e), frame_fn, lambda t: self.q[int(t) // ob.TICK],
            CFG["mechanism"]["segments"], CFG["mechanism"]["pairs"])
        return rows, core.summarise(rows, SEGS, list(H), CFG["selections"])

    # -------------------------------------------------- A at 1 kHz (diagnostic)
    def a_1khz(self):
        exp, _ = self.frames((CFG["camera"]["delay_ms"],))
        s0 = core.SCORED_START
        off = [u for u in exp.exposure if u % ob.TICK and s0 <= u < core.RUN_END - ob.TICK]
        floor_pts = np.array([self.truth.at(u)[scene.ACTIVE_IDX] for u in off])
        floor, _ = ev.min_distance_to_path(floor_pts, self.qa)
        out = {"joint_distance_floor_mrad": {"n": len(off), "rms": float(np.sqrt((floor ** 2).mean()) * 1e3),
                                             "max": float(floor.max() * 1e3)}}
        thr = TOL["joint_distance_off_path_factor"] * floor.max()
        tool = {}
        fresh_err = {}
        for case, ages in CFG["A_cases_ms"].items():
            out[case] = {}
            for nm in SEGS:
                s, e = self.seg[nm]
                pos, ori, pts, hist_equal = [], [], [], True
                for k in range(s, e):
                    qe = np.array([self.qa[k - a, j] for j, a in enumerate(ages)])
                    p, R = self.kin.tool(scene.full_q(qe))
                    if k not in tool:
                        tool[k] = self.kin.tool(self.q[k])
                    pt, Rt = tool[k]
                    pos.append(np.linalg.norm(p - pt) * 1e3)
                    ori.append(core.rot_angle(R, Rt) * 1e3)
                    pts.append(qe)
                    if case == "fresh":
                        fresh_err[k] = (p - pt)
                    elif len(set(ages)) == 1:
                        a = ages[0]
                        if k - a not in tool:
                            tool[k - a] = self.kin.tool(self.q[k - a])
                        if not np.array_equal(p - tool[k - a][0], self._fresh_vec(k - a, fresh_err)):
                            hist_equal = False
                d = {"pos_mm": core.stats(pos), "ori_mrad": core.stats(ori)}
                if len(set(ages)) == 1 and case != "fresh":
                    d["historical_truth_equals_fresh_floor_bitwise"] = hist_equal
                if case in ("mixed", "reversed"):
                    dist, where = ev.min_distance_to_path(np.array(pts), self.qa)
                    d["min_joint_distance_mrad"] = {"rms": float(np.sqrt((dist ** 2).mean()) * 1e3),
                                                    "max": float(dist.max() * 1e3)}
                    d["above_10x_floor_fraction"] = float((dist > thr).mean())
                    lag = np.arange(s, e) - where
                    d["nearest_match_lag_ms"] = {"median": float(np.median(lag)), "min": float(lag.min()),
                                                 "max": float(lag.max())}
                out[case][nm] = d
        return out

    def _fresh_vec(self, k, cache):
        if k not in cache:
            p, _ = self.kin.tool(scene.full_q(self.qa[k]))
            cache[k] = p - self.kin.tool(self.q[k])[0]
        return cache[k]

    # -------------------------------------------------- B frame-delivery view (diagnostic)
    def frame_delivery(self):
        fr, ft = self.frames((CFG["camera"]["delay_ms"],))
        H = self.histories()
        out = {}
        for dl in H:
            out[dl] = {}
            for m in CFG["selections"]:
                out[dl][m] = {}
                for nm in SEGS:
                    s, e = (x * ob.TICK for x in self.seg[nm])
                    idx = [i for i in range(len(fr.index)) if s <= fr.delivery_tick[i] < e and ft["valid"][i]]
                    errs, missing = [], 0
                    for i in idx:
                        t = int(fr.delivery_tick[i])
                        sel = H[dl].select(m, t, fr.exposure[i])
                        if not sel.ok:
                            missing += 1
                            continue
                        est = core.mark_estimate(self.kin, sel.q, ft["bearing"][i])
                        errs.append(np.hypot(*(est - scene.MARK_POS)[:2]) * 1e3)
                    ages = [float(ob.to_ms(fr.delivery_tick[i] - fr.exposure[i])) for i in idx]
                    out[dl][m][nm] = {"frames": len(idx), "missing": missing, "B_mm": core.stats(errs),
                                      "image_age_ms": [min(ages), max(ages)] if ages else None}
        return out

    # -------------------------------------------------- controls and checks
    def controls(self, rows0):
        fr, ft = self.frames((CFG["camera"]["delay_ms"],))
        worst = 0.0
        for i in range(len(fr.index)):
            if ft["valid"][i]:
                q6 = ft["q"][i]
                p, R = self.kin.camera(q6)
                est = scene.intersect_plane(p, R, ft["bearing"][i])
                worst = max(worst, float(np.abs(est - scene.MARK_POS).max()))
        # common and exposure selections against truth at their own represented time
        H = self.histories()
        rep_err = {"common_vs_represented_truth_mm_max": 0.0, "exposure_vs_hermite_truth_mm_max": 0.0,
                   "common_equals_fresh_floor_bitwise": True}
        for t in core.release_ticks(0):
            t = int(t)
            i = core.latest_frame(fr, t)
            for dl, h in H.items():
                c = h.select("common", t)
                tc = int(c.rep[0]) // ob.TICK
                pc = self.kin.tool(scene.full_q(c.q))[0]
                d = pc - self.kin.tool(self.q[tc])[0]
                rep_err["common_vs_represented_truth_mm_max"] = max(rep_err["common_vs_represented_truth_mm_max"],
                                                                    float(np.linalg.norm(d) * 1e3))
                if not np.array_equal(d, self._fresh_vec(tc, {})):
                    rep_err["common_equals_fresh_floor_bitwise"] = False
                x = h.select("exposure", t, fr.exposure[i])
                dx = self.kin.tool(scene.full_q(x.q))[0] - self.kin.tool(scene.full_q(ft["q"][i][scene.ACTIVE_IDX]))[0]
                rep_err["exposure_vs_hermite_truth_mm_max"] = max(rep_err["exposure_vs_hermite_truth_mm_max"],
                                                                  float(np.linalg.norm(dx) * 1e3))
        # bitwise equalities between selections, every phase-0 release
        def sel_equal(d1, m1, d2, m2):
            return all(np.array_equal(H[d1].select(m1, int(t), fr.exposure[core.latest_frame(fr, int(t))]).q,
                                      H[d2].select(m2, int(t), fr.exposure[core.latest_frame(fr, int(t))]).q)
                       for t in core.release_ticks(0))
        fresh_tool = [np.linalg.norm(self._fresh_vec(k, {})) * 1e3 for k in range(core.SCORED_START // ob.TICK, self.r["n"])]
        return {"exact_exposure_reconstruction_max_m": worst,
                "exact_exposure_within_tolerance": worst <= TOL["exact_exposure_reconstruction_m"],
                "locked_joint_floor_tool_mm_max": float(max(fresh_tool)),
                **rep_err,
                "sync_latest_equals_sync_common_bitwise": sel_equal("sync", "latest", "sync", "common"),
                "mixed_common_equals_reversed_common_bitwise": sel_equal("mixed", "common", "reversed", "common"),
                "exposure_identical_across_deliveries_bitwise": (sel_equal("sync", "exposure", "mixed", "exposure")
                                                                 and sel_equal("sync", "exposure", "reversed", "exposure")),
                "missing_selections_primary": sum(not x["ok"] for x in rows0)}

    def camera_paths(self):
        (sa, ea), (sb, eb) = self.seg["matched-A"], self.seg["matched-B"]
        pa = np.array([self.kin.camera(self.q[k])[0] for k in range(sa, ea)])
        pb = np.array([self.kin.camera(self.q[k])[0] for k in range(sb, eb)])
        la = np.array([self.kin.camera(self.q[k])[1][:, 2] for k in range(sa, ea)])
        lb = np.array([self.kin.camera(self.q[k])[1][:, 2] for k in range(sb, eb)])
        ang = lambda L: np.degrees(np.arctan2(L[:, 2], -L[:, 0]))
        return {"measured_max_centre_difference_mm": float(np.abs(pa - pb).max() * 1e3),
                "measured_rms_centre_difference_mm": float(np.sqrt(((pa - pb) ** 2).sum(1).mean()) * 1e3),
                "centre_travel_x_mm": [float(np.ptp(pa[:, 0]) * 1e3), float(np.ptp(pb[:, 0]) * 1e3)],
                "optical_axis_depression_deg_mean": [float(ang(la).mean()), float(ang(lb).mean())],
                "optical_axis_depression_deg_range_A": [float(ang(la).min()), float(ang(la).max())],
                "optical_axis_depression_deg_range_B": [float(ang(lb).min()), float(ang(lb).max())]}


# ------------------------------------------------------------------ predictions and verdicts
def compare(pred, res, path=""):
    """Deviation of every rms in res from pred (same keys)."""
    out = {}
    if isinstance(res, dict):
        if "rms" in res and "n" in res:
            floor = 1e-3
            return vd.deviation(pred.get("rms") if pred else None, res["rms"], floor=floor)
        for k, v in res.items():
            if isinstance(v, dict) and isinstance(pred, dict) and k in pred:
                c = compare(pred[k], v, f"{path}/{k}")
                if c:
                    out[k] = c
    return out


def flagged(c, path=""):
    out = []
    for k, v in c.items():
        if isinstance(v, dict) and "flag" in v:
            if v["flag"]:
                out.append((f"{path}/{k}", v["plan"], v["result"], v["relative"]))
        elif isinstance(v, dict):
            out += flagged(v, f"{path}/{k}")
    return out


def rms_of(S, dl, m, seg, q):
    return S[dl][m][seg][q]["rms"]


def verdicts_all(P, R, checks):
    pa, ra = P["A_1khz"], R["A_1khz"]
    pp, rp = P["primary_phase0"], R["primary_phase0"]
    eq = CFG["equal_mean_cases"]
    V = {}
    # H1: equal-mean reversal (1 kHz and at the phase-0 releases with mixed/reversed latest)
    h1 = {}
    for seg in MOVING:
        h1[seg] = vd.ranking_verdict({c: pa[c][seg]["pos_mm"]["rms"] for c in eq},
                                     {c: ra[c][seg]["pos_mm"]["rms"] for c in eq})
    se = [ra[c]["single-elbow"]["pos_mm"]["rms"] for c in eq]
    older = {seg: ra["older"][seg]["pos_mm"]["rms"] < ra["mixed"][seg]["pos_mm"]["rms"] for seg in ("matched-A", "matched-B")}
    V["H1"] = {"rankings": h1, "single_elbow_spread": max(se) / min(se) - 1,
               "single_elbow_within_1pct": max(se) / min(se) - 1 <= 0.01, "older_below_mixed_matched": older,
               "holds": all(v["holds"] for v in h1.values()) and max(se) / min(se) - 1 <= 0.01 and all(older.values())}
    # H2: coherence
    coh = {c: {seg: ra[c][seg].get("historical_truth_equals_fresh_floor_bitwise") for seg in SEGS} for c in ("uniform", "older")}
    V["H2"] = {"historical_truth_bitwise": coh, "common_equals_fresh_floor_bitwise": checks["common_equals_fresh_floor_bitwise"],
               "exposure_vs_hermite_truth_mm_max": checks["exposure_vs_hermite_truth_mm_max"],
               "holds": all(all(v.values()) for v in coh.values()) and checks["common_equals_fresh_floor_bitwise"]
               and checks["exposure_vs_hermite_truth_mm_max"] <= TOL["exposure_floor_mark_mm"]}
    # H3: off-path states
    off = ("shoulder-dominant", "wrist-dominant", "target-centred", "matched-A", "matched-B")
    fr = {c: {seg: ra[c][seg]["above_10x_floor_fraction"] for seg in SEGS} for c in ("mixed", "reversed")}
    V["H3"] = {"above_10x_floor_fraction": fr, "floor_mrad": ra["joint_distance_floor_mrad"],
               "holds": all(fr[c][s] >= 0.5 for c in fr for s in off)
               and all(fr[c][s] < 0.5 for c in fr for s in ("rest", "single-elbow"))}
    # H4: exposure floor and rest control
    fl = TOL["exposure_floor_mark_mm"]
    views = {"primary": rp, "phase50": R["sensitivity_phase50"],
             **{f"irregular{ph}-{mode}": R["sensitivity_irregular"][ph][mode] for ph in R["sensitivity_irregular"]
                for mode in ("constant", "irregular")}}
    exp_max = max(S[dl]["exposure"][seg]["B_mm"]["peak"] for S in views.values() for dl in S for seg in SEGS)
    rest_max = max(rp[dl][m]["rest"]["B_mm"]["peak"] for dl in rp for m in rp[dl])
    V["H4"] = {"exposure_B_peak_mm_all_views": exp_max, "rest_B_peak_mm_all_selections": rest_max,
               "exact_exposure_reconstruction_max_m": checks["exact_exposure_reconstruction_max_m"],
               "exposure_identical_across_deliveries_bitwise": checks["exposure_identical_across_deliveries_bitwise"],
               "holds": exp_max <= fl and rest_max <= fl and checks["exact_exposure_within_tolerance"]
               and checks["exposure_identical_across_deliveries_bitwise"]}
    # H5: nulls
    tc = {f"{dl}-{m}": rms_of(rp, dl, m, "target-centred", "B_mm") for dl in rp for m in ("latest", "common")}
    coherent = ["sync-latest", "sync-common", "mixed-common", "reversed-common"]
    ab = {k: rms_of(rp, *k.split("-"), "matched-A", "B_mm") / rms_of(rp, *k.split("-"), "matched-B", "B_mm") - 1
          for k in coherent + ["mixed-latest", "reversed-latest"]}
    V["H5"] = {"sync_latest_equals_common_bitwise": checks["sync_latest_equals_sync_common_bitwise"],
               "mixed_common_equals_reversed_common_bitwise": checks["mixed_common_equals_reversed_common_bitwise"],
               "target_centred_B_rms_mm": tc, "matched_A_over_B_minus_1": ab,
               "holds": checks["sync_latest_equals_sync_common_bitwise"] and checks["mixed_common_equals_reversed_common_bitwise"]
               and all(tc[k] <= 0.01 for k in coherent) and all(tc[k] > 0.05 for k in ("mixed-latest", "reversed-latest"))
               and all(abs(ab[k]) <= 0.01 for k in coherent) and all(abs(ab[k]) > 0.01 for k in ("mixed-latest", "reversed-latest"))}
    # H6: paired comparison
    h6 = {}
    ok6 = True
    for dl in rp:
        for seg in MOVING:
            a = {m: rms_of(rp, dl, m, seg, "A_pos_mm") for m in CFG["selections"]}
            b = {m: rms_of(rp, dl, m, seg, "B_mm") for m in CFG["selections"]}
            pa_ = {m: rms_of(pp, dl, m, seg, "A_pos_mm") for m in ("latest", "common")}
            pb_ = {m: rms_of(pp, dl, m, seg, "B_mm") for m in ("latest", "common")}
            ra_ = vd.ranking_verdict(pa_, {m: a[m] for m in pa_}) if dl != "sync" else None
            rb_ = vd.ranking_verdict(pb_, {m: b[m] for m in pb_}) if dl != "sync" else None
            b_best = min(b, key=b.get)
            a_best = min(a, key=a.get)
            if seg == "target-centred":     # coherent selections are invisible here (H5): exposure need not be unique
                cell_ok = b["exposure"] <= TOL["exposure_floor_mark_mm"] and a_best != "exposure"
            else:
                cell_ok = b_best == "exposure" and a_best != "exposure"
            if dl != "sync":
                cell_ok = cell_ok and ra_["holds"] and rb_["holds"]
            h6[f"{dl}/{seg}"] = {"A": a, "B": b, "A_best": a_best, "B_best": b_best,
                                 "A_latest_vs_common": ra_, "B_latest_vs_common": rb_, "holds": cell_ok}
            ok6 = ok6 and cell_ok
    V["H6"] = {"cells": h6, "holds": ok6}
    # H7: mechanism
    h7 = {}
    ok7 = True
    for seg in CFG["mechanism"]["segments"]:
        for dl, m in CFG["mechanism"]["pairs"]:
            x = rp[dl][m][seg]["mechanism"]
            r = x["rms_mm"]
            if (dl, m) == ("mixed", "latest"):
                ok = x["normalized_inner_product"] < -0.5 and r["combined"] < max(r["position"], r["orientation"]) \
                    and x["residual_share_of_combined"] <= 0.05
            elif (dl, m) == ("reversed", "latest"):
                ok = x["normalized_inner_product"] > 0.5 and r["combined"] > max(r["position"], r["orientation"]) \
                    and x["residual_share_of_combined"] <= 0.05
            else:
                ok = r["orientation"] <= 0.05 * r["position"]
            h7[f"{dl}-{m}/{seg}"] = {**x, "holds": bool(ok)}
            ok7 = ok7 and ok
    V["H7"] = {"cells": h7, "holds": ok7}
    # H8: phase 50
    r50 = R["sensitivity_phase50"]
    grow = {f"{dl}-{m}/{seg}": rms_of(r50, dl, m, seg, "B_mm") > rms_of(rp, dl, m, seg, "B_mm")
            for dl, m in (("sync", "latest"), ("mixed", "common")) for seg in MOVING if seg != "target-centred"}
    ages50 = {r50[dl][m][seg]["image_age_ms"][0] for dl in r50 for m in r50[dl] for seg in SEGS} | \
             {r50[dl][m][seg]["image_age_ms"][1] for dl in r50 for m in r50[dl] for seg in SEGS}
    V["H8"] = {"B_grows_with_image_age": grow, "image_ages_ms": sorted(ages50),
               "holds": all(grow.values()) and all(abs(a - 50) < 1e-9 for a in ages50)}
    # H9: irregular delay
    h9 = {}
    ok9 = True
    expect = {"18": (18.0, 51 + 1 / 3), "88": (54 + 2 / 3, 21 + 1 / 3)}
    for ph, (ia, ca) in expect.items():
        S = R["sensitivity_irregular"][ph]
        ai = {S["irregular"][dl][m][seg]["image_age_ms"][k] for dl in S["irregular"] for m in CFG["selections"] for seg in SEGS for k in (0, 1)}
        ac = {S["constant"][dl][m][seg]["image_age_ms"][k] for dl in S["constant"] for m in CFG["selections"] for seg in SEGS for k in (0, 1)}
        order = {seg: (rms_of(S["irregular"], "sync", "latest", seg, "B_mm") < rms_of(S["constant"], "sync", "latest", seg, "B_mm")) == (ia < ca)
                 for seg in MOVING if seg != "target-centred"}
        ok = all(abs(a - ia) < 1e-9 for a in ai) and all(abs(a - ca) < 1e-9 for a in ac) and all(order.values())
        h9[ph] = {"image_age_irregular_ms": sorted(ai), "image_age_constant_ms": sorted(ac),
                  "sync_latest_B_follows_image_age": order, "holds": ok}
        ok9 = ok9 and ok
    V["H9"] = {"phases": h9, "holds": ok9}
    return V


def smoke_trace(qref):
    """The plan trace: q = q_ref (locked joints nominal), qd its central difference."""
    q = scene.full_q(qref)
    qd = np.gradient(q, 1e-3, axis=0)
    n = len(q)
    return {"q": q, "qd": qd, "ctrl": q.copy(), "force": np.zeros((n, 6)), "ncon": np.zeros(n, np.int32),
            "n": n, "stop": None}


# ------------------------------------------------------------------ provenance
def git(*a):
    return subprocess.run(["git", *a], cwd=STUDY, capture_output=True, text=True).stdout.strip()


def sha_file(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-dirty", action="store_true", help="development only; never for a formal run")
    ap.add_argument("--smoke-plan", action="store_true",
                    help="code check before the freeze: replay the plan trace (q_ref), not the simulated baseline; "
                         "no gate; output is not evidence and may not go under formal/results")
    args = ap.parse_args()
    t0 = time.time()
    dirty = bool(git("status", "--porcelain", "--untracked-files=no", "--", "."))
    if dirty and not args.allow_dirty:
        sys.exit("refusing to run: the study tree has uncommitted changes")
    out = pathlib.Path(args.out).resolve()
    if args.smoke_plan and (HERE / "results") in out.parents:
        sys.exit("smoke output may not go under formal/results")
    out.mkdir(parents=True, exist_ok=False)

    import fetch_model
    import motion
    import sim
    problems = fetch_model.verify()
    if problems:
        sys.exit(f"model checksum problems: {problems}")
    model = scene.build_model()
    kin = scene.Kinematics(model)
    qref, table = motion.build_reference(kin)

    # ---- gate: the baseline twice, equal to each other and to the pilot baseline
    if args.smoke_plan:
        b1 = smoke_trace(qref)
        b2 = b1
    else:
        b1, b2 = sim.simulate(model, qref), sim.simulate(model, qref)
    h1, h2 = trace_hash(b1), trace_hash(b2)
    gate = {"baseline_trace_sha256": h1, "repeat_trace_sha256": h2, "repeat_bitwise_equal": h1 == h2,
            "equals_pilot_baseline": h1 == CFG["pilot_baseline_trace_sha256"], "stop": b1["stop"],
            "contact_ticks": int((b1["ncon"][:b1["n"]] > 0).sum()), "n_ticks": int(b1["n"])}
    if args.smoke_plan:
        gate["smoke_plan_trace_not_evidence"] = True
    elif not (gate["repeat_bitwise_equal"] and gate["equals_pilot_baseline"] and b1["stop"] is None and b1["n"] == 12000):
        (out / "gate-failed.json").write_text(json.dumps(gate, indent=1) + "\n")
        sys.exit(f"gate failed: {gate}")
    save_trace(out / "baseline_trace.npy.gz", b1)
    del b1, b2
    trace = load_trace(out / "baseline_trace.npy.gz", h1)      # every comparison replays this file
    gate["trace_file_sha256"] = sha_file(out / "baseline_trace.npy.gz")

    run = Run(model, kin, trace, table)
    R = {"label": "replay of the frozen simulated baseline; synthetic delivery; ideal bearings",
         "protocol": "PROTOCOL.md v1.0", "gate": gate, "segments": table,
         "reference_sha256": hashlib.sha256(np.ascontiguousarray(qref).tobytes()).hexdigest()}
    fr, ft = run.frames((CFG["camera"]["delay_ms"],))
    fr_i, ft_i = run.frames(tuple(CFG["sensitivity"]["irregular"]["camera_delays_ms"]))
    R["frames"] = {"exposed": len(fr.index), "last_index": int(fr.index[-1]),
                   "last_delivery_tick_ms": float(ob.to_ms(fr.delivery_tick[-1])),
                   "delivered": core.count_delivered(fr, core.RUN_END), "valid": int(ft["valid"].sum()),
                   "invalid": [(int(i), r) for i, r in enumerate(ft["reasons"]) if r],
                   "irregular": {"exposed": len(fr_i.index), "delivered": core.count_delivered(fr_i, core.RUN_END),
                                 "valid": int(ft_i["valid"].sum())},
                   "linear_vs_hermite_camera_max_m": float(ft["linear_vs_hermite_camera_m"].max())}
    R["A_1khz"] = run.a_1khz()
    rows0, R["primary_phase0"] = run.releases(0, (CFG["camera"]["delay_ms"],))
    used = {}
    for x in rows0:
        if x["ok"]:
            used.setdefault(x["segment"], set()).add(x["t"])
    R["frames"]["scored_releases_by_segment"] = {k: len(v) for k, v in sorted(used.items())}
    R["frames"]["distinct_frames_scored"] = len({core.latest_frame(fr, t) for v in used.values() for t in v})
    R["frame_delivery"] = run.frame_delivery()
    _, R["sensitivity_phase50"] = run.releases(50, (CFG["camera"]["delay_ms"],))
    irr = CFG["sensitivity"]["irregular"]
    R["sensitivity_irregular"] = {
        str(ph): {"constant": run.releases(ph, (irr["compare_with_constant_ms"],))[1],
                  "irregular": run.releases(ph, tuple(irr["camera_delays_ms"]))[1]} for ph in irr["phases_ms"]}
    R["checks"] = run.controls(rows0)
    R["camera_paths"] = run.camera_paths()

    P = json.loads((HERE / "predictions.json").read_text())
    keys = ("A_1khz", "primary_phase0", "sensitivity_phase50", "sensitivity_irregular")
    R["prediction_deviation"] = {k: compare(P[k], R[k]) for k in keys}
    R["prediction_flags"] = [f for k in keys for f in flagged(R["prediction_deviation"][k], k)]
    R["verdicts"] = verdicts_all(P, R, R["checks"])

    # ---- outputs
    (out / "summary.json").write_text(json.dumps(R, indent=1, default=float) + "\n")
    write_csv(out / "primary.csv", flatten(R["primary_phase0"], "primary", 0, "20"), FIELDS)
    sens = flatten(R["sensitivity_phase50"], "phase50", 50, "20")
    for ph, v in R["sensitivity_irregular"].items():
        sens += flatten(v["constant"], "irregular-check", int(ph), "20")
        sens += flatten(v["irregular"], "irregular-check", int(ph), "16/20/24")
    write_csv(out / "sensitivity.csv", sens, FIELDS)
    write_csv(out / "a_1khz.csv", [
        {"case": c, "segment": s, "pos_rms_mm": d["pos_mm"]["rms"], "pos_p95_mm": d["pos_mm"]["p95"],
         "pos_peak_mm": d["pos_mm"]["peak"], "ori_rms_mrad": d["ori_mrad"]["rms"], "ori_peak_mrad": d["ori_mrad"]["peak"],
         "min_joint_distance_rms_mrad": d.get("min_joint_distance_mrad", {}).get("rms"),
         "min_joint_distance_max_mrad": d.get("min_joint_distance_mrad", {}).get("max"),
         "above_10x_floor_fraction": d.get("above_10x_floor_fraction")}
        for c, v in R["A_1khz"].items() if c in CFG["A_cases_ms"] for s, d in v.items()])
    write_csv(out / "frame_delivery.csv", [
        {"delivery": dl, "method": m, "segment": s, "frames": d["frames"], "missing": d["missing"],
         "B_rms_mm": d["B_mm"]["rms"], "B_p95_mm": d["B_mm"]["p95"], "B_peak_mm": d["B_mm"]["peak"],
         "image_age_min_ms": d["image_age_ms"][0], "image_age_max_ms": d["image_age_ms"][1]}
        for dl, v in R["frame_delivery"].items() for m, w in v.items() for s, d in w.items()])
    write_csv(out / "mechanism.csv", [
        {"segment": seg, "delivery": dl, "method": m, **{f"{k}_rms_mm": v for k, v in x["rms_mm"].items()},
         "normalized_inner_product": x["normalized_inner_product"], "cancel": x["cancel"],
         "residual_share_of_combined": x["residual_share_of_combined"]}
        for seg in CFG["mechanism"]["segments"] for dl, m in CFG["mechanism"]["pairs"]
        for x in [R["primary_phase0"][dl][m][seg]["mechanism"]]])
    write_csv(out / "frames.csv", [
        {"frame": int(fr.index[i]), "exposure_ms": float(ob.to_ms(fr.exposure[i])), "arrival_ms": float(ob.to_ms(fr.arrival[i])),
         "delivery_tick_ms": float(ob.to_ms(fr.delivery_tick[i])), "valid": bool(ft["valid"][i]),
         "reasons": ";".join(ft["reasons"][i]), "pixel_x": float(ft["pixel"][i][0]), "pixel_y": float(ft["pixel"][i][1]),
         "bearing_x": float(ft["bearing"][i][0]), "bearing_y": float(ft["bearing"][i][1]), "bearing_z": float(ft["bearing"][i][2])}
        for i in range(len(fr.index))])
    write_csv(out / "releases_primary.csv", [
        {"t_ms": float(ob.to_ms(x["t"])), "segment": x["segment"], "delivery": x["delivery"], "method": x["method"],
         "ok": x["ok"], "image_age_ms": x["image_age_ms"], "age_shoulder_ms": x["joint_age_ms"][0],
         "age_elbow_ms": x["joint_age_ms"][1], "age_wrist_ms": x["joint_age_ms"][2], "skew_ms": x["skew_ms"],
         "A_pos_mm": x.get("A_pos_mm"), "A_ori_mrad": x.get("A_ori_mrad"),
         "B_x_mm": x.get("B_xy_mm", [None])[0], "B_y_mm": x.get("B_xy_mm", [None, None])[1], "B_mm": x.get("B_mm"),
         **({f"mech_{k}_x_mm": v[0] for k, v in x["mech_mm"].items()} if "mech_mm" in x else {})}
        for x in rows0], ["t_ms", "segment", "delivery", "method", "ok", "image_age_ms", "age_shoulder_ms", "age_elbow_ms",
                          "age_wrist_ms", "skew_ms", "A_pos_mm", "A_ori_mrad", "B_x_mm", "B_y_mm", "B_mm",
                          "mech_combined_x_mm", "mech_position_x_mm", "mech_orientation_x_mm", "mech_residual_x_mm"])
    files = sorted(p.name for p in out.iterdir() if p.is_file())
    (out / "SHA256SUMS").write_text("".join(f"{sha_file(out / f)}  {f}\n" for f in files))
    import mujoco
    prov = {"commit": git("rev-parse", "HEAD"), "tree_clean_at_start": not dirty,
            "protocol_sha256": sha_file(STUDY / "PROTOCOL.md") if (STUDY / "PROTOCOL.md").exists() else None,
            "predictions_sha256": sha_file(HERE / "predictions.json"), "config_sha256": sha_file(HERE / "config.json"),
            "inputs": {"model_revision": CFG["model_revision"], "model_sha256_file": sha_file(STUDY / "model.sha256")},
            "python": platform.python_version(), "machine": platform.machine(), "system": platform.system(),
            "kernel": platform.release(), "mujoco": mujoco.__version__, "numpy": np.__version__,
            "argv": sys.argv, "out": str(out), "runtime_s": round(time.time() - t0, 1)}
    (out / "provenance.json").write_text(json.dumps(prov, indent=1) + "\n")
    held = {k: v["holds"] for k, v in R["verdicts"].items()}
    print(f"done in {prov['runtime_s']} s; verdicts {held}; {len(R['prediction_flags'])} prediction flags")


if __name__ == "__main__":
    main()
