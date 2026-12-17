"""Post-hoc analyses of formal run A (PROTOCOL.md v1.0 section 12, amendment A2). Not preregistered.

    python formal/posthoc_analyses.py formal/results/run-A     # writes formal/results/posthoc.json

1. Prediction flags. The frozen flag rule compares relatively whenever the measured value is at
   least 1e-3, even when the plan value is a structural zero. Each flag is classified by its plan
   value, and the largest relative deviation among cells with a plan value >= 1e-3 is reported.
2. Target-centred residual. Coherent selections are invisible on an ideal orbit (plan ~2e-6 mm)
   but measure ~1.7e-3 mm. Hypothesis: the servo leaves the camera aiming slightly off the mark,
   and that aim error changes during the image age. Model: |aim(now) - aim(exposure)| * range /
   sin(elevation), compared release by release with the sync-latest mark error.
"""
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import core  # noqa: E402
import motion  # noqa: E402
import obsbuf as ob  # noqa: E402
import run_formal as rf  # noqa: E402
import scene  # noqa: E402


def walk(d, p=""):
    if isinstance(d, dict) and "relative" in d:
        yield p, d
        return
    if isinstance(d, dict):
        for k, v in d.items():
            yield from walk(v, f"{p}/{k}")


def flags(S):
    cells = list(walk(S["prediction_deviation"]))
    real = [(p, d) for p, d in cells if d["plan"] is not None and abs(d["plan"]) >= 1e-3]
    null = [(p, d) for p, d in cells if d["plan"] is not None and abs(d["plan"]) < 1e-3]
    worst = max(real, key=lambda x: abs(x[1]["relative"]))
    by_metric = {}
    for p, d in null:
        m = p.split("/")[-1]
        by_metric[m] = max(by_metric.get(m, 0.0), d["result"])
    return {"cells": len(cells), "flags": len(S["prediction_flags"]),
            "flags_with_plan_below_1e-3": sum(abs(f[1]) < 1e-3 for f in S["prediction_flags"]),
            "flags_max_plan_value": max(abs(f[1]) for f in S["prediction_flags"]),
            "cells_with_plan_at_least_1e-3": len(real),
            "max_relative_deviation_where_plan_at_least_1e-3": {"cell": worst[0], **worst[1]},
            "structural_null_cells": len(null), "structural_null_measured_max_by_metric": by_metric}


def target_centred(run, S):
    r = rf.load_trace(run / "baseline_trace.npy.gz", S["gate"]["baseline_trace_sha256"])
    kin = scene.Kinematics(scene.build_model())
    qref, table = motion.build_reference(kin)
    s, e = {n: (a, b) for n, a, b in table}["target-centred"]
    truth = core.Truth(r["q"], r["qd"])

    def aim(q6):
        p, R = kin.camera(q6)
        look = -R[:, 2]
        v = scene.MARK_POS - p
        d = np.linalg.norm(v)
        v = v / d
        return float(np.arctan2(np.cross(look, v)[1], look @ v)), float(d), p

    meas = np.array([aim(r["q"][k])[:2] for k in range(s, e)])
    plan = np.array([aim(scene.full_q(qref[k]))[:2] for k in range(s, e)])
    fr = core.enumerate_frames(0, core.RUN_END)
    obs, model = [], []
    for t in core.release_ticks(0):
        t = int(t)
        if not s * ob.TICK <= t < e * ob.TICK:
            continue
        i = core.latest_frame(fr, t)
        qe = truth.at(fr.exposure[i])
        a_now, d_now, _ = aim(r["q"][t // ob.TICK])
        a_exp, _, p = aim(qe)
        pc, Rc = kin.camera(qe)
        b = scene.bearing(pc, Rc, scene.MARK_POS)
        est = core.mark_estimate(kin, r["q"][t // ob.TICK][scene.ACTIVE_IDX], b)
        obs.append(float(np.linalg.norm((est - scene.MARK_POS)[:2]) * 1e3))
        model.append(abs(a_now - a_exp) * d_now / np.sin(np.arcsin(p[2] / d_now)) * 1e3)
    obs, model = np.array(obs), np.array(model)
    return {"aim_error_max_mrad": {"measured": float(np.abs(meas[:, 0]).max() * 1e3),
                                   "plan": float(np.abs(plan[:, 0]).max() * 1e3)},
            "range_span_mm": {"measured": float(np.ptp(meas[:, 1]) * 1e3), "plan": float(np.ptp(plan[:, 1]) * 1e3)},
            "sync_latest_B_rms_mm": float(np.sqrt((obs ** 2).mean())),
            "aim_change_model_rms_mm": float(np.sqrt((model ** 2).mean())),
            "max_abs_difference_mm": float(np.abs(obs - model).max()),
            "correlation": float(np.corrcoef(obs, model)[0, 1]), "releases": int(len(obs))}


def main():
    run = pathlib.Path(sys.argv[1])
    S = json.loads((run / "summary.json").read_text())
    out = {"label": "post-hoc analyses (amendment A2), not preregistered; replay of the frozen trace",
           "prediction_flags": flags(S), "target_centred_residual": target_centred(run, S)}
    (run.parent / "posthoc.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
