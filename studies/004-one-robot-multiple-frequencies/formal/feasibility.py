"""Baseline feasibility for the formal run (before the protocol freeze; no condition compared).

    python formal/feasibility.py        # writes formal/feasibility.json

Checks the pinned model, generates the 12 s fresh-feedback baseline twice, and inspects only
the baseline itself and the delivery schedules: stops, contacts, saturation, locked joints,
tracking, and the validity of every exposure on the half-open run (360 frames). It also lists,
from the schedules alone, the consumer phases at which a 16/20/24 ms camera delay selects a
different frame from the constant 20 ms delay. No selection is scored here.
"""
import hashlib
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import core  # noqa: E402
import fetch_model  # noqa: E402
import motion  # noqa: E402
import obsbuf as ob  # noqa: E402
import scene  # noqa: E402
import sim  # noqa: E402

PILOT_BASELINE = "3d17c7380833"


def trace_hash(r):
    h = hashlib.sha256()
    for k in ("q", "qd", "ctrl", "force"):
        h.update(np.ascontiguousarray(r[k][:r["n"]]).tobytes())
    return h.hexdigest()


def main():
    problems = fetch_model.verify()
    model = scene.build_model()
    kin = scene.Kinematics(model)
    qref, table = motion.build_reference(kin)
    a, b = sim.simulate(model, qref), sim.simulate(model, qref)
    ha, hb = trace_hash(a), trace_hash(b)
    n = a["n"]
    q = a["q"][:n]
    err = q[:, scene.ACTIVE_IDX] - qref[:n]
    fr = core.enumerate_frames(0, core.RUN_END)
    ft = core.frame_truth(model, kin, core.Truth(q, a["qd"][:n]), fr, a["ncon"][:n])
    px = ft["pixel"]
    margin = np.minimum.reduce([px[:, 0], scene.IMAGE_W - px[:, 0], px[:, 1], scene.IMAGE_H - px[:, 1]])
    seg_of = lambda u: next(nm for nm, s, e in table if s * ob.TICK <= u < e * ob.TICK)

    # schedule-only: phases where the irregular camera delay changes the selected frame
    const = core.enumerate_frames(0, core.RUN_END)
    irr = core.enumerate_frames(0, core.RUN_END, delays_ms=(16, 20, 24))
    differs = []
    for ph in range(100):
        rel = core.release_ticks(ph)
        if any(const.exposure[core.latest_frame(const, t)] != irr.exposure[core.latest_frame(irr, t)] for t in rel):
            differs.append(ph)

    out = {
        "label": "feasibility of the baseline before the formal freeze; no condition compared",
        "model_checksum_problems": problems,
        "baseline_trace_sha256": ha, "repeat_trace_sha256": hb, "repeat_bitwise_equal": ha == hb,
        "equals_pilot_baseline": ha.startswith(PILOT_BASELINE),
        "stop": a["stop"], "contact_ticks": int((a["ncon"][:n] > 0).sum()),
        "force_saturated_ticks": int(a["force_saturated"][:n].any(1).sum()),
        "ctrl_clipped_ticks": int(a["ctrl_clipped"][:n].sum()),
        "locked_joint_max_dev_urad": float(np.abs(q[:, scene.LOCKED_IDX] - list(scene.LOCK.values())).max() * 1e6),
        "tracking_err_max_mrad": float(np.abs(err).max() * 1e3),
        "active_joint_range_margin_min_rad": float(np.min(np.minimum(q - model.jnt_range[:, 0], model.jnt_range[:, 1] - q)[:, scene.ACTIVE_IDX])),
        "frames": {"exposed": int(len(fr.exposure)), "last_index": int(fr.index[-1]),
                   "last_exposure_ms": float(ob.to_ms(fr.exposure[-1])),
                   "last_delivery_tick_ms": float(ob.to_ms(fr.delivery_tick[-1])),
                   "delivered_in_run": core.count_delivered(fr, core.RUN_END),
                   "delivered_in_run_irregular": core.count_delivered(irr, core.RUN_END),
                   "valid": int(ft["valid"].sum()),
                   "invalid": [(int(i), r) for i, r in enumerate(ft["reasons"]) if r],
                   "pilot_enumeration_count": int((n - 1) * ob.U_PER_MS // ob.FRAME),
                   "frame_359": {"segment": seg_of(fr.exposure[-1]), "valid": bool(ft["valid"][-1]),
                                 "pixel": ft["pixel"][-1].tolist()},
                   "pixel_margin_min": float(margin.min()),
                   "pixel_margin_min_frame": int(margin.argmin()),
                   "pixel_margin_min_segment": seg_of(fr.exposure[int(margin.argmin())]),
                   "linear_vs_hermite_camera_max_m": float(ft["linear_vs_hermite_camera_m"].max())},
        "irregular_delay_phases_that_change_the_selected_frame_ms": differs,
        "segments": table,
    }
    (HERE / "feasibility.json").write_text(json.dumps(out, indent=1, default=float) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "segments"}, indent=1, default=float))


if __name__ == "__main__":
    main()
