"""Study 002 analysis: metrics, step-sensitivity tolerances, figures and the formal run (protocol.md v1.0).

Definitions (protocol.md, "Logging and analysis"):
- local error = delivered (held) reference - actual q; plan error = q_d(t) - actual q.
- resumption tick r = (a+N)*spp. The reference step is qref[r] - qref[r-1], where qref[r-1] still holds
  the value from the last update (a-1). Kp*step is the reference-induced term at fixed state; it is
  reported separately from the measured torque change tau[r] - tau[r-1].
- Baseline comparisons are at matched physical time.

Usage: python analysis.py [out_dir]   (default: results/; refuses to run with uncommitted study files)
The pilot outputs in pilot/ were written by the pilot version of this file (commit a249bde); they are kept as
they were and are not regenerated.
"""
import json
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

from experiment import Gap, Params, simulate

RECOVERY_S = 0.2


def _stats(local, plan_err, tau, qd):
    return {"local_rmse": float(np.sqrt(np.mean(local**2))), "local_peak": float(np.max(np.abs(local))),
            "plan_rmse": float(np.sqrt(np.mean(plan_err**2))), "plan_peak": float(np.max(np.abs(plan_err))),
            "peak_abs_tau": float(np.max(np.abs(tau))), "peak_abs_qd": float(np.max(np.abs(qd)))}


def metrics(run, base, p, gap, recovery=RECOVERY_S):
    spp = p.steps_per_period
    r, last = (gap.first + gap.count) * spp, (gap.first - 1) * spp
    lo, hi = gap.first * spp, r + round(recovery / p.physics_dt)
    local, plan_err = run["qref"] - run["q"], run["plan"] - run["q"]
    ref_step = float(run["qref"][r] - run["qref"][r - 1])
    w = slice(lo, hi)
    lag = float(run["lag"][r]) if "lag" in run else 0.0
    shift = round(lag / p.physics_dt)
    q_base_delayed = base["q"][hi - shift:len(base["q"]) - shift]
    return {
        "resume_tick": r,
        "window_ticks": [lo, hi],
        "resume_time_s": r * p.physics_dt,
        "window_s": [lo * p.physics_dt, hi * p.physics_dt],
        "lag_at_resume_s": lag,
        "shifted_baseline_dev_after_recovery": float(np.max(np.abs(run["q"][hi:] - q_base_delayed))),
        "ref_step": ref_step,
        "kp_ref_step": p.kp * ref_step,
        "tau_step": float(run["tau"][r] - run["tau"][r - 1]),
        "baseline_ref_step_one_period": float(base["qref"][r] - base["qref"][r - spp]),
        "baseline_tau_change_same_interval": float(base["tau"][r] - base["tau"][last]),
        "q_dev_at_resume": float(run["q"][r] - base["q"][r]),
        "max_q_dev_after_resume": float(np.max(np.abs(run["q"][r:] - base["q"][r:]))),
        "window": _stats(local[w], plan_err[w], run["tau"][w], run["qd"][w]),
        "whole": _stats(local, plan_err, run["tau"], run["qd"]),
    }


# ---------- Step sensitivity: per-metric units and combined tolerances (protocol.md, "Tolerances") ----------
RTOL = 1e-3
TOL = {"rad": 2e-8, "N*m": 1e-6, "rad/s": 1e-5, "s": 1e-12}
_TORQUE = ("kp_ref_step", "tau_step", "baseline_tau_change_same_interval", "peak_abs_tau")
_ANGLE = ("ref_step", "baseline_ref_step_one_period", "q_dev_at_resume", "max_q_dev_after_resume",
          "shifted_baseline_dev_after_recovery", "local_rmse", "local_peak", "plan_rmse", "plan_peak")


def unit_of(key):
    """Physical unit of a (flattened) metric name; None for tick counts, which are not compared."""
    leaf = key.split(".")[-1].split("[")[0]
    if leaf in ("resume_tick", "window_ticks"):
        return None
    if leaf in _TORQUE:
        return "N*m"
    if leaf in _ANGLE:
        return "rad"
    if leaf == "peak_abs_qd":
        return "rad/s"
    if leaf.endswith("_s"):
        return "s"
    raise KeyError(key)


def _flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from _flat(v, f"{pre}{k}.")
        elif isinstance(v, list):
            for i, x in enumerate(v):
                yield f"{pre}{k}[{i}]", x
        else:
            yield pre + k, v


def compare(coarse, fine):
    """Pass if |coarse - fine| <= TOL[unit] + RTOL * max(|coarse|, |fine|), per metric."""
    f = dict(_flat(fine))
    rows = []
    for key, a in _flat(coarse):
        u = unit_of(key)
        if u is None:
            continue
        b = f[key]
        diff = a - b
        allowed = TOL[u] + RTOL * max(abs(a), abs(b))
        rows.append({"metric": key, "unit": u, "coarse": a, "fine": b, "diff": diff, "allowed": allowed,
                     "pass": bool(abs(diff) <= allowed)})
    return rows


# ---------- Per-tick logs: gzip CSV, exact round trip (%.17g), byte-reproducible (mtime 0) ----------
LOG_COLUMNS = ("t", "mj_time", "plan", "clock", "lag", "qref", "q", "qd", "tau", "tau_applied",
               "scheduled", "executed", "in_gap")


def write_log(run, path):
    import gzip
    import io
    buf = io.StringIO()
    buf.write("tick," + ",".join(LOG_COLUMNS) + "\n")
    cols = [run[c] for c in LOG_COLUMNS]
    for i in range(len(run["t"])):
        buf.write(str(i) + "," + ",".join(str(int(c[i])) if c.dtype == bool else "%.17g" % c[i]
                                          for c in cols) + "\n")
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
        gz.write(buf.getvalue().encode())


def read_log(path):
    import gzip
    with gzip.open(path, "rt") as fh:
        header = fh.readline().strip().split(",")
        data = np.loadtxt(fh, delimiter=",", dtype=float)
    out = {}
    for j, name in enumerate(header):
        if name == "tick":
            continue
        out[name] = data[:, j].astype(bool) if name in ("scheduled", "executed", "in_gap") else data[:, j]
    return out


# ---------- Figures ----------
BLUE, ORANGE = "#257de0", "#f47230"          # Study 001 slots 1-2, validated (orange: labels required)
NEUTRAL, TEXT, TEXT2, GRID = "#9c9c9c", "#191919", "#666666", "#e5e5e5"
STYLE = {"baseline": (NEUTRAL, "no gap (baseline)"), "sample": (BLUE, "sample-driven"),
         "time": (ORANGE, "time-driven")}
FORMAL_NOTE = "Study 002 formal run · MuJoCo simulation of an idealized plant, not hardware"


def _axes(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(TEXT2)
    ax.tick_params(colors=TEXT2, labelsize=9)


def _label(ax, x, y, i, text, dx=6, dy=0, ha="left"):
    ax.annotate(text, (x[i], y[i]), xytext=(dx, dy), textcoords="offset points",
                color=TEXT, fontsize=9, va="center", ha=ha)


def _shade_gap(ax, p, gap):
    ax.axvspan(0, gap.count * p.period * 1e3, color="#cfcfcf", alpha=0.45, linewidth=0)


def _title(ax, text, note=None):
    ax.set_title(text, color=TEXT, fontsize=11, loc="left", pad=16 if note else 6)
    if note:
        ax.text(0, 1.01, note, transform=ax.transAxes, fontsize=8, color=TEXT2, va="bottom")


def _baseline(ax, x, y, step=False):
    """The baseline as a wide pale underlay, so a policy that coincides with it stays visible."""
    c, name = STYLE["baseline"]
    (ax.step if step else ax.plot)(x, y, **({"where": "post"} if step else {}), color=c, alpha=0.45,
                                   linewidth=6, solid_capstyle="butt", label=name)


def figures(runs, p, gap, out, m, note=FORMAL_NOTE):
    """runs: baseline / sample / time logs; m: their metrics (same keys)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from experiment import plan
    plt.rcParams["svg.hashsalt"] = "study002"  # stable element ids, so reruns are byte-identical
    T, n = p.period, gap.count
    t = runs["baseline"]["t"]
    t0 = gap.first * T
    made = []

    # A: delivered reference around the gap
    sel = (t >= t0 - 6 * T) & (t < t0 + (n + 6) * T)
    x = (t[sel] - t0) * 1e3
    off = plan(t0, p)
    y = {k: (runs[k]["qref"][sel] - off) * 1e3 for k in ("baseline", "sample", "time")}
    fig, ax = plt.subplots(figsize=(8, 4.2))
    _axes(ax)
    _shade_gap(ax, p, gap)
    ax.plot(x, (runs["baseline"]["plan"][sel] - off) * 1e3, color=TEXT2, linewidth=1,
            linestyle=(0, (4, 3)), label="nominal plan q_d(t)")
    _baseline(ax, x, y["baseline"], step=True)
    ax.step(x, y["sample"], where="post", color=BLUE, linewidth=2, label="sample-driven")
    ax.step(x, y["time"], where="post", color=ORANGE, linewidth=2, label="time-driven")
    last = len(x) - 1
    _label(ax, x, y["time"], last, "time-driven: back on the baseline")
    _label(ax, x, y["sample"], last, f"sample-driven: {n} ms behind")
    k = np.searchsorted(x, 2.5)
    ax.annotate("both policies hold\nthe last reference", (n / 2, y["time"][k] - 1.2), ha="center",
                va="top", fontsize=8.5, color=TEXT2)
    step_t, step_s = m["time"]["ref_step"] * 1e3, m["sample"]["ref_step"] * 1e3
    normal = m["time"]["baseline_ref_step_one_period"] * 1e3
    ax.annotate(f"time-driven resumes with one\n{step_t:.1f} mrad step ({step_t / normal:.0f} normal steps)",
                xy=(n, y["time"][k] + step_t / 2), xytext=(n - 0.25, 11.5), ha="right", va="center",
                fontsize=8.5, color=TEXT, arrowprops={"arrowstyle": "-", "color": TEXT2, "linewidth": 0.8})
    ax.annotate(f"sample-driven resumes with an\nordinary {step_s:.1f} mrad step", xy=(n + 0.1, -1.0),
                xytext=(n + 0.4, -2.6), ha="left", va="center", fontsize=8.5, color=TEXT)
    ax.set_xlabel(f"time from the first suppressed release (ms); grey band: {n} suppressed releases",
                  color=TEXT2, fontsize=9)
    ax.set_ylabel("delivered reference − q_d(a·T) (mrad)", color=TEXT2, fontsize=9)
    _title(ax, "Delivered reference around the gap", note)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax.set_xlim(x[0], x[-1] + 7)
    made.append(_save(fig, out, "ref_around_gap"))

    # B: response (deviation from baseline) and torque
    sel = (t >= t0 - 10 * T) & (t < t0 + 0.25)
    x = (t[sel] - t0) * 1e3
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 5.8), sharex=True)
    for ax in (a1, a2):
        _axes(ax)
        _shade_gap(ax, p, gap)
    dev = {k: (runs[k]["q"][sel] - runs["baseline"]["q"][sel]) * 1e3 for k in ("sample", "time")}
    a1.axhline(0, color=NEUTRAL, linewidth=1)
    a1.plot(x, dev["sample"], color=BLUE, linewidth=2)
    a1.plot(x, dev["time"], color=ORANGE, linewidth=2)
    j = int(np.argmin(dev["sample"]))
    _label(a1, x, dev["sample"], j, f"sample-driven: at most {-dev['sample'][j]:.1f} mrad "
           f"({np.degrees(-dev['sample'][j] / 1e3):.2f}°) behind", dx=0, dy=-11, ha="center")
    _label(a1, x, dev["time"], np.searchsorted(x, 190), "time-driven: within "
           f"{m['time']['max_q_dev_after_resume'] * 1e6:.0f} µrad", dy=-10)
    a1.set_ylabel("q − q_baseline (mrad)", color=TEXT2, fontsize=9)
    a1.set_ylim(dev["sample"].min() - 1.6, 0.8)
    _title(a1, "Joint response and commanded torque after the gap", note)
    tau = {k: runs[k]["tau"][sel] * 1e3 for k in ("baseline", "sample", "time")}
    _baseline(a2, x, tau["baseline"])
    a2.plot(x, tau["sample"], color=BLUE, linewidth=2, label="sample-driven")
    a2.plot(x, tau["time"], color=ORANGE, linewidth=2, label="time-driven")
    i = int(np.searchsorted(x, n * T * 1e3))  # resumption tick
    _label(a2, x, tau["sample"], i, f"sample-driven: torque falls {tau['sample'][i - 1] - tau['sample'][i]:.0f} "
           f"mN·m at resumption (the move's peak is {m['baseline']['whole']['peak_abs_tau'] * 1e3:.0f} mN·m)")
    _label(a2, x, tau["time"], np.searchsorted(x, 15), "time-driven: on the baseline", dx=2, dy=11)
    a2.set_ylabel("commanded torque (mN·m)", color=TEXT2, fontsize=9)
    a2.set_xlabel("time from the first suppressed release (ms); grey band: the gap", color=TEXT2, fontsize=9)
    a2.legend(frameon=False, fontsize=8, loc="upper right")
    a2.set_xlim(x[0], x[-1] + 5)
    made.append(_save(fig, out, "response_torque"))

    # C: plan error vs local error, as excess over the baseline's own error
    sel = (t >= 0.4) & (t < 1.6)
    x = t[sel] * 1e3
    b = runs["baseline"]
    own = m["baseline"]["whole"]["plan_peak"] * 1e3
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 5.8), sharex=True)
    panels = ((a1, lambda r: r["plan"] - r["q"],
               f"Plan error q_d(t) − q, excess over the baseline's (baseline's own peaks at {own:.0f} mrad)"),
              (a2, lambda r: r["qref"] - r["q"], "Local error q_ref − q, excess over the baseline's"))
    for ax, err, title in panels:
        _axes(ax)
        ax.axvline(t0 * 1e3, color=NEUTRAL, linewidth=1, linestyle=(0, (2, 2)))
        ax.axhline(0, color=NEUTRAL, linewidth=1)
        ys = {k: (err(runs[k])[sel] - err(b)[sel]) * 1e3 for k in ("sample", "time")}
        ax.plot(x, ys["sample"], color=BLUE, linewidth=2, label="sample-driven")
        ax.plot(x, ys["time"], color=ORANGE, linewidth=2, label="time-driven")
        ax.set_ylabel("excess error (mrad)", color=TEXT2, fontsize=9)
        _title(ax, title, note if ax is a1 else None)
        ax.set_xlim(x[0], x[-1])
        if ax is a1:
            i = int(np.argmax(ys["sample"]))
            _label(ax, x, ys["sample"], i, "sample-driven: about 4 ms late", dx=14, dy=0)
            _label(ax, x, ys["time"], np.searchsorted(x, 1300), "time-driven: on the baseline", dy=9)
            ax.annotate(f"gap ({n} ms)", (t0 * 1e3, ax.get_ylim()[1]), xytext=(-4, -2), textcoords="offset points",
                        ha="right", va="top", fontsize=8.5, color=TEXT2)
        else:
            i = np.searchsorted(x, 850)
            _label(ax, x, ys["sample"], i, "sample-driven", dy=9)
            _label(ax, x, ys["time"], np.searchsorted(x, 1300), "time-driven", dy=9)
            ax.set_ylim(min(ys["time"].min(), ys["sample"].min()) - 1.2, None)
            j = int(np.argmin(ys["time"]))
            _label(ax, x, ys["time"], j, "during the gap the held reference stands still\nwhile the joint moves (both policies)", dx=10, dy=-4)
    a2.set_xlabel("time (ms); the move runs 100–1100 ms; dotted line: the gap", color=TEXT2, fontsize=9)
    a2.legend(frameon=False, fontsize=8, loc="lower right")
    made.append(_save(fig, out, "plan_vs_local_error"))
    return made


def _save(fig, out, name):
    import matplotlib.pyplot as plt
    fig.tight_layout()
    for ext in ("png", "svg"):
        fig.savefig(out / f"{name}.{ext}", dpi=150 if ext == "png" else None,
                    metadata={"Date": None} if ext == "svg" else None)
    plt.close(fig)
    return name


# ---------- Formal run (protocol.md v1.0) ----------
P0, GAP0 = Params(), Gap(600, 4)
FINER = (Params(physics_dt=5e-5, steps_per_period=20), Params(physics_dt=2.5e-5, steps_per_period=40))
CASES = {"B0-time": ("time", False), "B0-sample": ("sample", False),
         "E1-sample": ("sample", True), "E2-time": ("time", True)}
REPORTED = ("B0-time", "E1-sample", "E2-time")      # B0-time is the baseline for every comparison
KEYS = ("clock", "qref", "q", "qd", "tau")


def run_cases(p=P0, gap=GAP0):
    return {name: simulate(pol, gap if g else None, p) for name, (pol, g) in CASES.items()}


def case_metrics(runs, p=P0, gap=GAP0):
    return {name: metrics(runs[name], runs["B0-time"], p, gap) for name in REPORTED}


def derived(m):
    """Every ratio or difference quoted in RESULTS.md, computed here rather than by hand."""
    b, s, t = m["B0-time"], m["E1-sample"], m["E2-time"]
    link = 0.1  # m, rendered link length; for scale only, it plays no part in the dynamics
    return {
        "E2_ref_step_in_normal_steps": t["ref_step"] / t["baseline_ref_step_one_period"],
        "E2_tau_step_minus_baseline_change_Nm": t["tau_step"] - t["baseline_tau_change_same_interval"],
        "E1_tau_drop_share_of_move_peak_torque": -s["tau_step"] / b["whole"]["peak_abs_tau"],
        "E1_max_dev_deg": float(np.degrees(s["max_q_dev_after_resume"])),
        "E1_max_dev_at_0.1m_link_mm": s["max_q_dev_after_resume"] * link * 1e3,
        "E1_peak_qd_change_rel": s["whole"]["peak_abs_qd"] / b["whole"]["peak_abs_qd"] - 1,
        "E2_peak_qd_change_rel": t["whole"]["peak_abs_qd"] / b["whole"]["peak_abs_qd"] - 1,
        "E1_shifted_dev_share_of_max_dev": s["shifted_baseline_dev_after_recovery"] / s["max_q_dev_after_resume"],
        "baseline_plan_peak_deg": float(np.degrees(b["whole"]["plan_peak"])),
        **{f"{c}_{w}_{e}_excess": m[c][w][e] - b[w][e] for c in ("E1-sample", "E2-time")
           for w in ("window", "whole") for e in ("plan_rmse", "local_rmse")},
    }


def _git(*args):
    import subprocess
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def _sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def formal(out_dir="results"):
    import matplotlib
    import mujoco
    import platform
    here = Path(__file__).parent
    out = here / out_dir
    dirty = _git("-C", str(here), "status", "--porcelain", "--", ".", f":(exclude){out_dir}")
    if dirty:
        raise SystemExit(f"formal runs need a clean study directory; uncommitted:\n{dirty}")
    (out / "logs").mkdir(parents=True, exist_ok=True)
    (out / "figures").mkdir(exist_ok=True)

    runs = run_cases()
    m = case_metrics(runs)
    again = run_cases()
    finer = [case_metrics(run_cases(fp), fp) for fp in FINER]
    pilot = json.loads((here / "pilot" / "summary.json").read_text())

    sens = {c: compare(m[c], finer[0][c]) for c in REPORTED}
    order = {c: {r["metric"]: (r["diff"] / f["diff"] if f["diff"] else None)
                 for r, f in zip(sens[c], compare(finer[0][c], finer[1][c]))} for c in REPORTED}
    pilot_names = {"B0-time": "baseline", "E1-sample": "sample", "E2-time": "time"}
    pilot_flat = {c: dict(_flat(pilot[pilot_names[c]])) for c in REPORTED}
    pilot_diff = {c: [k for k, v in _flat(m[c]) if k in pilot_flat[c] and pilot_flat[c][k] != v] for c in REPORTED}
    checks = {
        "B0_policies_bitwise_identical": all(np.array_equal(runs["B0-time"][k], runs["B0-sample"][k]) for k in KEYS),
        "repeatable_bitwise": all(np.array_equal(runs[c][k], again[c][k]) for c in CASES for k in KEYS),
        "pilot_metrics_reproduced_exactly": {c: not pilot_diff[c] for c in REPORTED},
        "pilot_metrics_differing": pilot_diff,
        "step_sensitivity_all_pass": all(r["pass"] for c in REPORTED for r in sens[c]),
        "step_sensitivity": {"coarse_dt": P0.physics_dt, "fine_dt": FINER[0].physics_dt, "rtol": RTOL, "atol": TOL,
                             "rows": sens},
        "convergence_ratio_d(100-50)/d(50-25)": order,
        "finer_25us_metrics": finer[1],
    }
    for name, run in runs.items():
        write_log(run, out / "logs" / f"{name}.csv.gz")
    names = {"baseline": "B0-time", "sample": "E1-sample", "time": "E2-time"}
    figs = figures({k: runs[v] for k, v in names.items()}, P0, GAP0, out / "figures",
                   {k: m[v] for k, v in names.items()})
    config = {"protocol": "protocol.md v1.0", "params": asdict(P0), "gap": asdict(GAP0), "recovery_s": RECOVERY_S,
              "cases": {k: {"policy": v[0], "gap": v[1]} for k, v in CASES.items()},
              "finer_steps": [asdict(fp) for fp in FINER], "model": "model.xml", "model_sha256": _sha256(here / "model.xml")}
    prov = {"commit": _git("-C", str(here), "rev-parse", "HEAD"), "study_dir_clean": True,
            "command": f"python analysis.py {out_dir}",
            "environment": {"mujoco": mujoco.__version__, "numpy": np.__version__, "matplotlib": matplotlib.__version__,
                            "python": platform.python_version(), "machine": platform.machine()},
            "reproducibility": "bit-exact only with the same MuJoCo version on the same architecture (MuJoCo docs)"}
    for name, obj in (("config", config), ("metrics", {"cases": m, "derived": derived(m)}), ("checks", checks),
                      ("provenance", prov)):
        (out / f"{name}.json").write_text(json.dumps(obj, indent=1) + "\n")
    files = sorted(f for f in out.rglob("*") if f.is_file() and f.name != "SHA256SUMS")
    (out / "SHA256SUMS").write_text("".join(f"{_sha256(f)}  {f.relative_to(out)}\n" for f in files))
    print(json.dumps({k: checks[k] for k in ("B0_policies_bitwise_identical", "repeatable_bitwise",
                                             "pilot_metrics_reproduced_exactly", "step_sensitivity_all_pass")}))
    return checks


if __name__ == "__main__":
    formal(*sys.argv[1:2])
