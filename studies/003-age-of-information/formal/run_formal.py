"""Study 003 formal runner (PROTOCOL.md v1.0 section 10).

    python run_formal.py --out results/run-A

Refuses a dirty working tree, verifies the frozen inputs, runs the gate, then the primary matrix
(offset 0, spec order), the sensitivity grid (offsets, order variants, reversed pattern), checks,
pilot reproduction and prediction comparison. Numerical outputs are deterministic; run metadata is
kept apart in provenance.json and excluded from SHA256SUMS.
"""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import platform
import subprocess
import sys
from pathlib import Path

import numpy as np

import core
import metrics
from core import ALT_REVERSED, CONFIGS, OFFSETS, simulate

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
REPO = HERE.parents[2]
PILOT_MAP = {"I-1k-d0": "I-1k-d0", "I-1k-d4": "I-1k-d4", "II-100-fifo-s80": "II-100-fifo",
             "II-200-fifo-s80": "II-200-fifo", "II-200-latest-s80": "II-200-latest",
             "III-100-d8": "III-fixed8", "III-100-alt5-11": "III-alt5-11"}
ACT3_STREAMS = ("III-100-d8", "III-100-alt5-11", "III-100-d11", "III-100-alt11-5")


# ------------------------------------------------------------------ deterministic writers

def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, allow_nan=False) + "\n")


def write_csv_gz(path, cols):
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = list(cols)
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(keys)
        for row in zip(*(cols[k] for k in keys)):
            w.writerow([_fmt(v) for v in row])


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = list(rows[0]) if rows else []
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(keys)
        for r in rows:
            w.writerow([_fmt(r[k]) for k in keys])


def _fmt(v):
    if isinstance(v, (bool, np.bool_)):
        return int(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return "nan" if np.isnan(v) else repr(float(v))
    return v


# ------------------------------------------------------------------ provenance

def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True).stdout.strip()


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def provenance(out, started, require_clean):
    import matplotlib
    freeze = subprocess.run([sys.executable, "-m", "pip", "freeze"], capture_output=True, text=True).stdout
    return {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "tree_clean_at_start": require_clean,
            "protocol_sha256": sha256_file(STUDY / "PROTOCOL.md"),
            "predictions_sha256": sha256_file(HERE / "predictions.json"),
            "inputs": {"revision": core.REVISION,
                       "recording": {"path": core.RECORDING, "blob": core.RECORDING_BLOB, "sha256": core.RECORDING_SHA256},
                       "config": {"path": core.CONFIG, "blob": core.CONFIG_BLOB, "sha256": core.CONFIG_SHA256}},
            "environment": {"python": platform.python_version(), "numpy": np.__version__,
                            "matplotlib": matplotlib.__version__, "machine": platform.machine(),
                            "system": platform.system(), "pip_freeze": freeze.splitlines()},
            "command": "python run_formal.py --out " + _rel(out),
            "started_utc": started, "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "label": "Study 003 formal run. Synthetic delivery conditions applied to a simulated recording."}


def _rel(p):
    p = Path(p).resolve()
    for base in (HERE, REPO):
        try:
            return str(p.relative_to(base))
        except ValueError:
            pass
    return p.name


# ------------------------------------------------------------------ evaluation helpers

def run_condition(cid, cond, offset, order, rec, cfg, qref, phases=None, keep=False):
    r = simulate(cond.source, offset, rec["n"], order)
    res = {"age": metrics.age_block(r, *core.W), "methods": {}}
    if phases:
        res["age_phases"] = {p: metrics.age_stats(r.rx_age()[metrics.window_sel(r, lo * 10, hi * 10)] / 10)
                             for p, (lo, hi) in phases.items()}
    per = {}
    for m in cond.methods:
        est = core.estimate(r, rec, m)
        t = r.rx["tick"]
        terms = core.shadow_terms(qref, est["q"], est["qd"], rec["q"][t], rec["qd"][t], cfg["kp"], cfg["kd"])
        blk = {"window": metrics.state_block(r, est, terms, rec, qref, cfg, *core.W)}
        if phases:
            blk["phases"] = {p: metrics.state_block(r, est, terms, rec, qref, cfg, lo * 10, hi * 10)
                             for p, (lo, hi) in phases.items()}
        res["methods"][m] = blk
        per[m] = (est, terms)
    if isinstance(cond.source, core.Stage):
        res["overload"] = metrics.overload(r)
    return (res, r, per) if keep else res


def structural_checks(cid, r):
    o, src = r.obs, r.source
    d = o["arrival"] >= 0
    st = o["start"] >= 0
    u = o["first_consumed"] >= 0
    h = r.rx["held"] >= 0
    wsel = metrics.window_sel(r, *core.W)
    c = {"causal_capture_le_arrival": bool(np.all(o["arrival"][d] >= o["capture"][d])),
         "causal_capture_le_start": bool(np.all(o["start"][st] >= o["capture"][st])),
         "causal_start_le_arrival": bool(np.all(o["arrival"][st & d] >= o["start"][st & d])),
         "causal_arrival_le_first_use": bool(np.all(o["first_consumed"][u] >= o["arrival"][u])),
         "no_future_samples": bool(np.all(o["capture"][r.rx["held"][h]] <= r.rx["tick"][h])),
         "in_order_delivery": bool(np.all(np.diff(o["arrival"][d]) >= 0) and np.all(np.diff(o["capture"][d]) > 0)),
         "held_valid_in_window": bool(np.all(r.rx["held"][wsel] >= 0))}
    if isinstance(src, core.Stage):
        c["no_preemption"] = bool(np.all(o["arrival"][d] - o["start"][d] == src.service))
        c["started_never_discarded"] = not bool(np.any(st & (o["discard_tick"] >= 0)))
        if src.policy == "latest":
            c["latest_waiting_le_1"] = bool(r.rx["waiting"].max() <= 1)
    return c


def conservation_ok(r, windows):
    out = {}
    for name, (lo, hi) in windows.items():
        f = metrics.flow(r, lo, hi)
        out[name] = f["in_system_start"] + f["captured"] == f["delivered"] + f["discarded"] + f["in_system_end"]
    return out


def compact(res):
    """Sensitivity summary row content."""
    a = res["age"]
    out = {"age_ms": a["age_ms"], "age_ms_continuous_mean": a["age_ms_continuous_mean"],
           "captured": a["flow"]["captured"], "delivered": a["flow"]["delivered"],
           "discarded": a["flow"]["discarded"], "methods": {}}
    for m, b in res["methods"].items():
        w = b["window"]
        out["methods"][m] = {"pos_err_mrad": w["pos_err_mrad"], "tau_err": {k: w["tau_err"][k] for k in ("mean", "rms", "max_abs")},
                             "eP_rms": w["eP"]["rms"], "eD_rms": w["eD"]["rms"], "cross": w["cross"],
                             "normalized": w["normalized"], "horizon_err_ms_mean": w.get("horizon_err_ms_mean")}
        if "phases" in b:
            out["methods"][m]["phases"] = {p: {"pos_rms_mrad": x["pos_err_mrad"]["rms"], "tau_rms": x["tau_err"]["rms"]}
                                           for p, x in b["phases"].items()}
    return out


def ranking(values):
    """Ascending ranking string; exact ties joined with '='."""
    items = sorted(values.items(), key=lambda kv: (kv[1], kv[0]))
    s = items[0][0]
    for (k0, v0), (k1, v1) in zip(items, items[1:]):
        s += ("=" if v1 == v0 else "<") + k1
    return s


# ------------------------------------------------------------------ main

def main(out, rec=None, cfg=None, require_clean=True, compare_pilot=True):
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    out = Path(out)
    if require_clean and git("status", "--porcelain"):
        raise SystemExit("refusing: working tree is not clean (formal runs start from a committed revision)")
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"refusing: {out} exists and is not empty")
    if rec is None:
        rec, cfg = core.load_recording(REPO), core.load_config(REPO)
    checks = {}

    # ---- gate
    fr = core.fresh_replay(rec, cfg)
    tau_rec, qref_rec = rec["tau"][fr["tick"]], rec["qref"][fr["tick"]]
    z = simulate(CONFIGS["I-1k-d0"].source, 0, rec["n"])
    ez = core.estimate(z, rec, "raw")
    tz = core.shadow_terms(fr["qref"], ez["q"], ez["qd"], rec["q"][fr["tick"]], rec["qd"][fr["tick"]], cfg["kp"], cfg["kd"])
    gate = {"releases": int(len(fr["tick"])),
            "qref_bitwise": bool(np.array_equal(fr["qref"], qref_rec)),
            "tau_bitwise": bool(np.array_equal(fr["tau"], tau_rec)),
            "tau_max_abs_diff": float(np.max(np.abs(fr["tau"] - tau_rec))),
            "zero_delay_pipeline_bitwise": bool(np.array_equal(tz["tau"], fr["tau"]))}
    gate["passed"] = gate["qref_bitwise"] and gate["tau_bitwise"] and gate["zero_delay_pipeline_bitwise"]
    write_json(out / "gate.json", gate)
    if not gate["passed"]:
        write_json(out / "provenance.json", provenance(out, started, require_clean))
        raise SystemExit(f"GATE FAILED: {gate}")
    qref = fr["qref"]

    jb = metrics.joint_boundaries(rec)
    phases = {**metrics.PLAN_PHASES, **metrics.joint_phases(jb)}
    phase_windows = {p: (lo * 10, hi * 10) for p, (lo, hi) in phases.items()}

    # ---- primary matrix
    primary, kept = {}, {}
    for cid, cond in CONFIGS.items():
        res, r, per = run_condition(cid, cond, 0, "spec", rec, cfg, qref, phases, keep=True)
        primary[cid] = res
        kept[cid] = (r, per)
        checks[f"structure/{cid}"] = structural_checks(cid, r)
        checks[f"conservation/{cid}"] = conservation_ok(r, {"W": core.W, "all": (0, rec["n"]), **phase_windows})
        for m, b in res["methods"].items():
            checks[f"identity/{cid}/{m}"] = {"per_sample_ok": b["window"]["identity"]["per_sample_ok"],
                                             "squared_ok": b["window"]["identity"]["squared_ok"],
                                             **{f"{p}_squared_ok": x["identity"]["squared_ok"] and x["identity"]["per_sample_ok"]
                                                for p, x in b["phases"].items()}}
        _write_logs(out, cid, r, per, rec, qref)

    # ---- equivalences
    ra, rb = kept["II-100-fifo-s80"][0], kept["III-100-d8"][0]
    eq = {"fifo100_s80_vs_d8_delivery_timeline": bool(
              np.array_equal(ra.obs["capture"][ra.obs["arrival"] >= 0], rb.obs["capture"][rb.obs["arrival"] >= 0])
              and np.array_equal(ra.obs["arrival"][ra.obs["arrival"] >= 0], rb.obs["arrival"][rb.obs["arrival"] >= 0])),
          "fifo100_s80_vs_d8_receiver_held_capture": bool(np.array_equal(
              ra.obs["capture"][ra.rx["held"]], rb.obs["capture"][rb.rx["held"]])),
          "fifo100_s80_vs_d8_raw_tau_bitwise": bool(np.array_equal(
              kept["II-100-fifo-s80"][1]["raw"][1]["tau"], kept["III-100-d8"][1]["raw"][1]["tau"], equal_nan=True)),
          "d0_aligned_tau_equals_fresh_bitwise": bool(np.array_equal(
              kept["I-1k-d0"][1]["raw"][1]["tau"], fr["tau"]))}
    for s in ("III-100-d8", "III-100-alt5-11", "III-100-d11"):
        per = kept[s][1]
        eq[f"{s}/eD_identical_across_methods"] = all(
            np.array_equal(per["raw"][1]["eD"], per[m][1]["eD"], equal_nan=True) for m in core.METHODS)
    eq["III-100-d8/nominal_equals_timestamp_bitwise"] = bool(np.array_equal(
        kept["III-100-d8"][1]["nominal"][1]["tau"], kept["III-100-d8"][1]["timestamp"][1]["tau"], equal_nan=True))
    checks["equivalence"] = eq

    # ---- sensitivity
    sens_off, sens_ord = {}, {}
    variants = dict(CONFIGS)
    variants["III-100-alt11-5"] = ALT_REVERSED
    for cid, cond in variants.items():
        ph = phases if cond.act == "III" else None
        sens_off[cid] = {}
        for off in OFFSETS:
            if cid == "III-100-alt11-5" and off == 0:
                res, r, _ = run_condition(cid, cond, off, "spec", rec, cfg, qref, phases, keep=True)
                primary_rev = res
                checks[f"structure/{cid}"] = structural_checks(cid, r)
                checks[f"conservation/{cid}"] = conservation_ok(r, {"W": core.W})
            else:
                res = run_condition(cid, cond, off, "spec", rec, cfg, qref, ph)
            sens_off[cid][f"{off / 10:g}"] = compact(res)
        if cid in CONFIGS:
            sens_ord[cid] = {}
            for order in ("rx_first", "start_first"):
                res = run_condition(cid, cond, 0, order, rec, cfg, qref, ph)
                sens_ord[cid][order] = compact(res)
                r = simulate(cond.source, 0, rec["n"], order)
                checks[f"structure/{cid}/{order}"] = structural_checks(cid, r)
                checks[f"conservation/{cid}/{order}"] = conservation_ok(r, {"W": core.W})
    for cid in CONFIGS:      # structure and conservation at every offset, too
        for off in OFFSETS[1:]:
            r = simulate(CONFIGS[cid].source, off, rec["n"])
            checks[f"structure/{cid}/offset{off}"] = structural_checks(cid, r)
            checks[f"conservation/{cid}/offset{off}"] = conservation_ok(r, {"W": core.W})

    # ---- rankings
    rankings = _rankings(primary, primary_rev, sens_off, sens_ord, phases)

    # ---- predictions and pilot
    pred = json.loads((HERE / "predictions.json").read_text())
    pred_cmp = _compare_predictions(pred, primary, sens_off, sens_ord)
    checks["predictions_schedule_exact"] = pred_cmp["schedule_all_exact"]
    pilot_cmp = _compare_pilot(primary) if compare_pilot else None
    if pilot_cmp is not None:
        checks["pilot_reproduction"] = pilot_cmp["all_within_tolerance"]

    # ---- write
    write_json(out / "summary" / "primary.json", {"joint_boundaries_ms": jb, "phases_ms": phases,
                                                   "window_ms": [100, 1100], "conditions": primary,
                                                   "III-100-alt11-5": primary_rev})
    write_json(out / "summary" / "sensitivity_offsets.json", sens_off)
    write_json(out / "summary" / "sensitivity_orders.json", sens_ord)
    write_json(out / "summary" / "rankings.json", rankings)
    write_json(out / "summary" / "predictions_comparison.json", pred_cmp)
    if pilot_cmp is not None:
        write_json(out / "summary" / "pilot_reproduction.json", pilot_cmp)
    flat = _flatten_checks(checks)
    write_json(out / "checks.json", {"all_passed": all(flat.values()), "failed": [k for k, v in flat.items() if not v],
                                     "checks": checks})
    _write_tables(out, primary, primary_rev, sens_off, sens_ord, rankings)
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name not in ("SHA256SUMS", "provenance.json"))
    (out / "SHA256SUMS").write_text("".join(f"{sha256_file(p)}  {p.relative_to(out)}\n" for p in files))
    write_json(out / "provenance.json", provenance(out, started, require_clean))
    return {"gate": gate, "checks_all_passed": all(flat.values()), "failed": [k for k, v in flat.items() if not v]}


def _flatten_checks(checks, prefix=""):
    flat = {}
    for k, v in checks.items():
        if isinstance(v, dict):
            flat.update(_flatten_checks(v, f"{prefix}{k}/"))
        else:
            flat[f"{prefix}{k}"] = bool(v)
    return flat


def _write_logs(out, cid, r, per, rec, qref):
    o = r.obs
    write_csv_gz(out / "logs" / f"{cid}-obs.csv.gz",
                 {"id": np.arange(len(o["capture"])), "capture": o["capture"], "start": o["start"],
                  "arrival": o["arrival"], "first_consumed": o["first_consumed"], "discard_tick": o["discard_tick"]})
    t, h = r.rx["tick"], r.rx["held"]
    hi = np.maximum(h, 0)
    for m, (est, terms) in per.items():
        write_csv_gz(out / "logs" / f"{cid}-{m}-rx.csv.gz",
                     {"tick": t, "held_id": h, "capture": np.where(h >= 0, o["capture"][hi], -1),
                      "arrival": np.where(h >= 0, o["arrival"][hi], -1), "age_ticks": r.rx_age(),
                      "horizon_ticks": est["horizon"], "q": rec["q"][t], "qd": rec["qd"][t],
                      "q_hat": est["q"], "qd_hat": est["qd"], "qref": qref, "tau_fresh": terms["tau_fresh"],
                      "tau_shadow": terms["tau"], "err": terms["err"], "eP": terms["eP"], "eD": terms["eD"],
                      "waiting": r.rx["waiting"], "in_flight": r.rx["in_flight"]})


def _rankings(primary, primary_rev, sens_off, sens_ord, phases):
    out = {"act3": {}, "act2": {}}
    prim = dict(primary)
    prim["III-100-alt11-5"] = primary_rev
    for s in ACT3_STREAMS:
        rows = []
        ms = prim[s]["methods"]
        for scope in ["W", *phases]:
            get = (lambda b: b["window"]) if scope == "W" else (lambda b, sc=scope: b["phases"][sc])
            rows.append({"variant": "offset 0 spec", "scope": scope,
                         "position": ranking({m: get(b)["pos_err_mrad"]["rms"] for m, b in ms.items()}),
                         "command": ranking({m: get(b)["tau_err"]["rms"] for m, b in ms.items()})})
        variants = [(f"offset {k}", v) for k, v in sens_off[s].items() if k != "0"]
        variants += [(f"order {k}", v) for k, v in sens_ord.get(s, {}).items()]
        for name, v in variants:
            for scope in ["W", *phases]:
                if scope == "W":
                    pos = {m: x["pos_err_mrad"]["rms"] for m, x in v["methods"].items()}
                    cmd = {m: x["tau_err"]["rms"] for m, x in v["methods"].items()}
                else:
                    pos = {m: x["phases"][scope]["pos_rms_mrad"] for m, x in v["methods"].items()}
                    cmd = {m: x["phases"][scope]["tau_rms"] for m, x in v["methods"].items()}
                rows.append({"variant": name, "scope": scope, "position": ranking(pos), "command": ranking(cmd)})
        out["act3"][s] = rows
    for svc in ("s80", "s79"):
        f, l = f"II-100-fifo-{svc}", f"II-200-latest-{svc}"
        rows = []
        for k in sens_off[f]:
            a, b = sens_off[f][k], sens_off[l][k]
            rows.append(_cmp_row(f"offset {k}", a, b))
        for k in sens_ord[f]:
            rows.append(_cmp_row(f"order {k}", sens_ord[f][k], sens_ord[l][k]))
        out["act2"][svc] = rows
    return out


def _cmp_row(name, fifo, latest):
    return {"variant": name, "fifo100_age_mean": fifo["age_ms"]["mean"], "latest200_age_mean": latest["age_ms"]["mean"],
            "age_younger": "fifo100" if fifo["age_ms"]["mean"] < latest["age_ms"]["mean"] else
            ("equal" if fifo["age_ms"]["mean"] == latest["age_ms"]["mean"] else "latest200"),
            "fifo100_tau_rms": fifo["methods"]["raw"]["tau_err"]["rms"],
            "latest200_tau_rms": latest["methods"]["raw"]["tau_err"]["rms"],
            "command_smaller": "fifo100" if fifo["methods"]["raw"]["tau_err"]["rms"] < latest["methods"]["raw"]["tau_err"]["rms"]
            else "latest200"}


def _compare_predictions(pred, primary, sens_off, sens_ord):
    sched, errs = [], []
    for cid, c in pred["configs"].items():
        for k, p in c["offsets"].items():
            got = sens_off[cid][f"{int(k) / 10:g}"]
            sched.append(_sched_row(cid, f"offset {int(k) / 10:g}", p, got))
        for order, p in c["orders"].items():
            sched.append(_sched_row(cid, f"order {order}", p, sens_ord[cid][order]))
        p0 = c["offsets"]["0"]["errors_model"]
        for m, pe in p0.items():
            w = primary[cid]["methods"][m]["window"]
            for key, got in (("pos_err_mrad_rms", w["pos_err_mrad"]["rms"]), ("tau_err_rms", w["tau_err"]["rms"]),
                             ("eP_rms", w["eP"]["rms"]), ("eD_rms", w["eD"]["rms"])):
                exp = pe[key]
                rel = abs(got - exp) / abs(exp) if exp else (0.0 if got == 0 else float("inf"))
                errs.append({"id": cid, "method": m, "metric": key, "predicted": exp, "observed": got,
                             "rel_dev": rel, "flag_gt_10pct": rel > 0.10})
            for ph, pp in pe.get("phases", {}).items():
                got = primary[cid]["methods"][m]["phases"][ph]["tau_err"]["rms"]
                exp = pp["tau_err_rms"]
                rel = abs(got - exp) / abs(exp) if exp else 0.0
                errs.append({"id": cid, "method": m, "metric": f"{ph}/tau_err_rms", "predicted": exp,
                             "observed": got, "rel_dev": rel, "flag_gt_10pct": rel > 0.10})
    for k, p in pred["alt_reversed"].items():
        sched.append(_sched_row("III-100-alt11-5", f"offset {int(k) / 10:g}", p, sens_off["III-100-alt11-5"][f"{int(k) / 10:g}"]))
    return {"schedule_all_exact": all(r["exact"] for r in sched), "schedule": sched, "errors": errs}


def _sched_row(cid, variant, p, got):
    keys = ("mean", "sd", "max", "p95")
    d = max(abs(p["age_ms"][k] - got["age_ms"][k]) for k in keys)
    d = max(d, abs(p["age_ms_continuous_mean"] - got["age_ms_continuous_mean"]))
    cnt = (p["captured_in_W"], p["delivered_in_W"]) == (got["captured"], got["delivered"])
    return {"id": cid, "variant": variant, "max_abs_dev_ms": d, "counts_equal": cnt, "exact": d <= 1e-9 and cnt}


def _compare_pilot(primary):
    pilot = json.loads((STUDY / "pilot" / "results.json").read_text())["conditions"]
    rows = []
    for fid, pid in PILOT_MAP.items():
        for m, pb in pilot[pid]["methods"].items():
            pw, fw = pb["window"], primary[fid]["methods"][m]["window"]
            fa = primary[fid]["age"]
            pairs = {"age_mean": (pw["age_ms"]["mean"], fa["age_ms"]["mean"]),
                     "age_sd": (pw["age_ms"]["sd"], fa["age_ms"]["sd"]),
                     "age_max": (pw["age_ms"]["max"], fa["age_ms"]["max"]),
                     "completed": (pw["completed"], fa["flow"]["delivered"]),
                     "discarded": (pw["discarded"], fa["flow"]["discarded"]),
                     "pos_rms": (pw["pos_err_mrad"]["rms"], fw["pos_err_mrad"]["rms"]),
                     "pos_max": (pw["pos_err_mrad"]["max"], fw["pos_err_mrad"]["max_abs"]),
                     "pos_mean": (pw["pos_err_mrad"]["mean"], fw["pos_err_mrad"]["mean"]),
                     "vel_rms": (pw["vel_err_rad_s"]["rms"], fw["vel_err_rad_s"]["rms"]),
                     "tau_rms": (pw["tau_err"]["rms"], fw["tau_err"]["rms"]),
                     "tau_max": (pw["tau_err"]["max"], fw["tau_err"]["max_abs"]),
                     "tau_mean": (pw["tau_err"]["mean"], fw["tau_err"]["mean"]),
                     "eP_rms": (pw["eP"]["rms"], fw["eP"]["rms"]), "eD_rms": (pw["eD"]["rms"], fw["eD"]["rms"])}
            for k, (a, b) in pairs.items():
                rel = abs(a - b) / max(abs(a), abs(b)) if max(abs(a), abs(b)) > 0 else 0.0
                rows.append({"id": fid, "method": m, "metric": k, "pilot": a, "formal": b, "rel_dev": rel,
                             "ok": rel <= 1e-12})
    return {"all_within_tolerance": all(r["ok"] for r in rows), "max_rel_dev": max(r["rel_dev"] for r in rows),
            "rows": rows}


def _write_tables(out, primary, primary_rev, sens_off, sens_ord, rankings):
    rows, prow = [], []
    allp = dict(primary)
    allp["III-100-alt11-5"] = primary_rev
    for cid, res in allp.items():
        a = res["age"]
        for m, b in res["methods"].items():
            w = b["window"]
            rows.append({"id": cid, "method": m, "age_mean_ms": a["age_ms"]["mean"], "age_sd_ms": a["age_ms"]["sd"],
                         "age_max_ms": a["age_ms"]["max"], "age_p95_ms": a["age_ms"]["p95"],
                         "age_cont_mean_ms": a["age_ms_continuous_mean"], "captured": a["flow"]["captured"],
                         "delivered": a["flow"]["delivered"], "discarded": a["flow"]["discarded"],
                         "in_system_start": a["flow"]["in_system_start"], "in_system_end": a["flow"]["in_system_end"],
                         "waiting_max": a["waiting"]["max"], "distinct_consumed": a["distinct_consumed"],
                         "pos_mean_mrad": w["pos_err_mrad"]["mean"], "pos_rms_mrad": w["pos_err_mrad"]["rms"],
                         "pos_max_mrad": w["pos_err_mrad"]["max_abs"], "vel_mean": w["vel_err_rad_s"]["mean"],
                         "vel_rms": w["vel_err_rad_s"]["rms"], "vel_max": w["vel_err_rad_s"]["max_abs"],
                         "tau_err_mean": w["tau_err"]["mean"], "tau_err_rms": w["tau_err"]["rms"],
                         "tau_err_max": w["tau_err"]["max_abs"], "tau_fresh_rms": w["tau_fresh_rms"],
                         "eP_mean": w["eP"]["mean"], "eP_rms": w["eP"]["rms"], "eD_mean": w["eD"]["mean"],
                         "eD_rms": w["eD"]["rms"], "cross": w["cross"], "normalized_inner": w["normalized"],
                         "horizon_err_ms_mean": w.get("horizon_err_ms_mean")})
            for p, x in b.get("phases", {}).items():
                prow.append({"id": cid, "method": m, "phase": p, "age_mean_ms": res["age_phases"][p]["mean"],
                             "pos_mean_mrad": x["pos_err_mrad"]["mean"], "pos_rms_mrad": x["pos_err_mrad"]["rms"],
                             "tau_err_mean": x["tau_err"]["mean"], "tau_err_rms": x["tau_err"]["rms"],
                             "tau_fresh_rms": x["tau_fresh_rms"], "eP_rms": x["eP"]["rms"], "eD_rms": x["eD"]["rms"],
                             "cross": x["cross"], "normalized_inner": x["normalized"]})
    write_csv(out / "tables" / "primary_window.csv", rows)
    write_csv(out / "tables" / "primary_phases.csv", prow)
    srows = []
    for kind, data in (("offset", sens_off), ("order", sens_ord)):
        for cid, vs in data.items():
            for v, x in vs.items():
                for m, y in x["methods"].items():
                    srows.append({"id": cid, "variant": f"{kind} {v}", "method": m, "age_mean_ms": x["age_ms"]["mean"],
                                  "age_sd_ms": x["age_ms"]["sd"], "age_max_ms": x["age_ms"]["max"],
                                  "age_cont_mean_ms": x["age_ms_continuous_mean"], "delivered": x["delivered"],
                                  "discarded": x["discarded"], "pos_rms_mrad": y["pos_err_mrad"]["rms"],
                                  "pos_mean_mrad": y["pos_err_mrad"]["mean"], "tau_err_rms": y["tau_err"]["rms"],
                                  "tau_err_mean": y["tau_err"]["mean"], "tau_err_max": y["tau_err"]["max_abs"],
                                  "eP_rms": y["eP_rms"], "eD_rms": y["eD_rms"], "cross": y["cross"],
                                  "horizon_err_ms_mean": y["horizon_err_ms_mean"]})
    write_csv(out / "tables" / "sensitivity.csv", srows)
    rrows = [{"stream": s, **r} for s, rs in rankings["act3"].items() for r in rs]
    write_csv(out / "tables" / "rankings_act3.csv", rrows)
    write_csv(out / "tables" / "rankings_act2.csv", [{"service": s, **r} for s, rs in rankings["act2"].items() for r in rs])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = main(a.out)
    print(json.dumps(res, indent=1))
    sys.exit(0 if res["checks_all_passed"] else 1)
