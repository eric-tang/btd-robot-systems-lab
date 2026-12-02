"""Figures and the V3 comparison table (protocol.md §5), from an analysis directory.

    python -m study001_analysis.figures <analysis dir> --out <figures dir>

<analysis dir> is what `study001_analysis.analyze` wrote (summary.json, runs/*.json, runs/*.npz).
Writes SVG figures (text kept as text), v3_table.md and figures.json, which lists what was made,
what was skipped and why, and the data label. Unless every run is formal, every figure is stamped
SYNTHETIC OR DEVELOPMENT DATA. Only usable runs are drawn; cycles are never pooled across runs.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from .plots import TEXT_SECONDARY, plot_ccdf, plot_miss_zoom, plot_timeline

US = 1_000.0
CASE_ORDER = ["e00", "e01", "e02", "e03a", "e03b", "e04d500", "e04d900", "e04d1500", "o1"]
CASE_LABEL = {"e00": "E00 300 µs read", "e01": "E01 idle, default", "e02": "E02 load, default",
              "e03a": "E03a idle, FIFO", "e03b": "E03b load, FIFO", "e04d500": "E04 500 µs read",
              "e04d900": "E04 900 µs read", "e04d1500": "E04 1500 µs read", "o1": "O1 no trace"}
STAMP = "SYNTHETIC OR DEVELOPMENT DATA"
V3_PREFIX = "OneJoint.stats/read_cycle/"


def overrun_episode(arrays, period, before=5, after=15):
    """Consecutive cycles around the first missed deadline of a run: release, start and completion.

    The first miss is taken, never a hand-picked one. Start is the kernel switch-in (release + lag).
    """
    release, lag, response = (np.asarray(arrays[k], float) for k in ("release", "release_lag", "response"))
    late = np.flatnonzero(response > period)
    if not late.size:
        return None
    i = int(late[0])
    lo, hi = max(i - before, 0), min(i + after + 1, release.size)
    r = release[lo:hi]
    return {"release": r, "start": r + lag[lo:hi], "completion": r + response[lo:hi], "first_miss_index": i - lo}


def timeline_figure(episode, period):
    """The timeline of an overrun episode, with a zoom strip below that shows how late the missed
    cycle finished (a miss of a few microseconds is invisible at the timeline's scale)."""
    import matplotlib.pyplot as plt
    fig, (ax, zoom) = plt.subplots(2, 1, figsize=(10, 3.6), gridspec_kw={"height_ratios": [2.6, 1], "hspace": 0.9})
    args = (episode["release"], episode["start"], episode["completion"], period)
    marks = plot_timeline(ax, *args)
    marks.update(plot_miss_zoom(zoom, *args))
    return fig, marks


def _run_row(result, arrays):
    snap = (result.get("v3") or {}).get("snapshot") or {}
    iv = np.asarray(arrays.get("start_interval", []), float)
    rate = 1e9 / iv[~np.isnan(iv) & (iv > 0)]
    read = (result.get("v1") or {}).get("read") or {}
    return {
        "v3_rate_mean_hz": snap.get(V3_PREFIX + "periodicity/average"),
        "measured_rate_mean_hz": float(rate.mean()) if rate.size else None,
        # cycles actually run per second; the per-cycle mean above is biased high when intervals vary
        "measured_rate_from_mean_interval_hz": float(1e9 / iv[~np.isnan(iv) & (iv > 0)].mean()) if rate.size else None,
        "v3_rate_min_hz": snap.get(V3_PREFIX + "periodicity/min"),
        "measured_rate_min_hz": float(rate.min()) if rate.size else None,
        "v3_rate_max_hz": snap.get(V3_PREFIX + "periodicity/max"),
        "measured_rate_max_hz": float(rate.max()) if rate.size else None,
        "v3_read_mean_us": snap.get(V3_PREFIX + "execution_time/average"),
        "measured_read_mean_us": read["mean"] / US if "mean" in read else None,
        "v3_read_max_us": snap.get(V3_PREFIX + "execution_time/max"),
        "measured_read_max_us": read["max"] / US if "max" in read else None,
    }


def v3_table(pairs):
    """Per configuration: V3's end-of-run read-cycle statistics next to the measured equivalents.

    Each cell is the median over usable runs. The measured rate is the per-cycle rate 1/interval
    between consecutive starts, as ros2_control's periodicity statistic is. V3 accumulates from node
    start, warmup included; the measurement covers the window only.
    """
    by = {}
    for result, arrays in pairs:
        if result.get("usable"):
            by.setdefault(result["config"].get("case"), []).append((result, arrays))
    rows = []
    for case in sorted(by, key=lambda c: CASE_ORDER.index(c) if c in CASE_ORDER else len(CASE_ORDER)):
        per_run = [_run_row(r, a) for r, a in by[case]]
        row = {"case": case, "runs": len(per_run)}
        for key in per_run[0]:
            vals = [p[key] for p in per_run if p[key] is not None]
            row[key] = float(np.median(vals)) if vals else None
        # an untraced run has no V2 and no "misses" count: unknown, never zero
        misses = [(r.get("counts") or {}).get("misses") for r, _ in by[case]]
        known = None not in misses
        row["misses_median"] = float(np.median(misses)) if known else None
        row["runs_with_misses"] = sum(m >= 1 for m in misses) if known else None
        levels = [((r.get("v3") or {}).get("diagnostics") or {}).get("cm_max_level") or 0 for r, _ in by[case]]
        row["runs_flagged"] = sum(level >= 1 for level in levels)
        rows.append(row)
    return rows


_COLUMNS = [("Case", "case"), ("Runs", "runs"),
            ("V3 rate mean (Hz)", "v3_rate_mean_hz"), ("Measured rate mean (Hz)", "measured_rate_mean_hz"),
            ("Measured cycles per second (Hz)", "measured_rate_from_mean_interval_hz"),
            ("V3 rate min (Hz)", "v3_rate_min_hz"), ("Measured rate min (Hz)", "measured_rate_min_hz"),
            ("V3 rate max (Hz)", "v3_rate_max_hz"), ("Measured rate max (Hz)", "measured_rate_max_hz"),
            ("V3 read mean (µs)", "v3_read_mean_us"), ("Measured read mean (µs)", "measured_read_mean_us"),
            ("V3 read max (µs)", "v3_read_max_us"), ("Measured read max (µs)", "measured_read_max_us"),
            ("Misses (median)", "misses_median"), ("Runs with misses", "runs_with_misses"),
            ("Runs flagged by diagnostics", "runs_flagged")]


_COUNTS = {"misses_median", "runs_with_misses", "runs_flagged", "runs"}


def _fmt(v, key=None):
    if v is None:
        return "n/a"
    if isinstance(v, (int, str)):
        return str(v)
    if key in _COUNTS and float(v).is_integer():
        return str(int(v))
    return f"{v:.1f}" if abs(v) < 1e5 else f"{v:.3g}"


def table_markdown(rows):
    head = "| " + " | ".join(h for h, _ in _COLUMNS) + " |"
    rule = "|" + "|".join("---" for _ in _COLUMNS) + "|"
    body = ["| " + " | ".join(_fmt(r.get(k), k) for _, k in _COLUMNS) + " |" for r in rows]
    return "\n".join([head, rule, *body]) + "\n"


# ---------- command line ----------

def _load(analysis_dir):
    summary = json.loads((analysis_dir / "summary.json").read_text())
    pairs = []
    for jf in sorted((analysis_dir / "runs").glob("*.json")):
        npz = jf.with_suffix(".npz")
        arrays = dict(np.load(npz)) if npz.exists() else {}
        pairs.append((json.loads(jf.read_text()), arrays))
    return summary, pairs


def _usable(pairs, case):
    return [(r, a) for r, a in pairs if r.get("usable") and r["config"].get("case") == case]


def main(argv=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("analysis", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    summary, pairs = _load(a.analysis)
    dev = summary["synthetic_or_development"]
    a.out.mkdir(parents=True, exist_ok=True)
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["svg.hashsalt"] = "study001"  # stable element ids, so reruns are byte-identical
    made, skipped, notes = [], {}, {}

    def save(fig, name):
        if dev:
            fig.text(0.01, 0.01, STAMP, color=TEXT_SECONDARY, fontsize=8, ha="left", va="bottom")
        fig.savefig(a.out / name, bbox_inches="tight", metadata={"Date": None})  # byte-reproducible
        fig.savefig((a.out / name).with_suffix(".png"), bbox_inches="tight", dpi=150)  # for review and the web
        plt.close(fig)
        made.append(name)

    ccdfs = [("ccdf_release_lag.svg", "release_lag", "Release lag (µs)", ["e01", "e02", "e03a", "e03b"], None),
             ("ccdf_response_e04.svg", "response", "Response time (µs)", ["e01", "e04d500", "e04d900", "e04d1500"],
              1_000_000),
             ("ccdf_execution_o1.svg", "execution", "Execution time (µs)", ["e01", "o1"], None)]
    for name, key, xlabel, cases, deadline in ccdfs:
        groups = {CASE_LABEL[c]: [arr[key] for _, arr in _usable(pairs, c) if key in arr] for c in cases}
        groups = {k: v for k, v in groups.items() if v}
        if not groups:
            skipped[name] = "no usable runs with this metric"
            continue
        fig, ax = plt.subplots(figsize=(8, 4.5))
        notes[name] = {"values_not_positive": plot_ccdf(ax, groups, xlabel=xlabel, deadline_ns=deadline)}
        save(fig, name)

    episode = None
    for r, arr in _usable(pairs, "e04d900"):
        if {"release", "release_lag", "response"} <= set(arr):
            episode = overrun_episode(arr, 1_000_000)
            if episode:
                notes["timeline_e04d900.svg"] = {"run_id": r["run_id"]}
                break
    if episode:
        fig, marks = timeline_figure(episode, 1_000_000)
        notes["timeline_e04d900.svg"].update(marks)
        save(fig, "timeline_e04d900.svg")
    else:
        skipped["timeline_e04d900.svg"] = "no usable E04 900 µs run with a missed deadline"

    rows = v3_table(pairs)
    caption = ("V3 (ros2_control's statistics, read cycle) next to the measurement; median over usable runs. "
               "V3 accumulates from node start, warmup included; the measurement covers the window only. "
               "Measured rate mean = mean of the per-cycle rate 1/interval between consecutive starts, the same "
               "statistic ros2_control reports; measured cycles per second = 1 / mean interval, the rate the loop "
               "actually ran at. Misses are n/a for untraced runs (no kernel trace, so no deadline outcome). "
               "Runs flagged = runs where the controller manager's diagnostics reached WARN or above.\n\n")
    (a.out / "v3_table.md").write_text(("**" + STAMP + "**\n\n" if dev else "") + caption + table_markdown(rows))
    made.append("v3_table.md")

    index = {"label": "synthetic_or_development" if dev else "independently measured",
             "runs": [r["run_id"] for r, _ in pairs if r.get("usable")], "made": made, "skipped": skipped,
             "notes": notes}
    (a.out / "figures.json").write_text(json.dumps(index, indent=1) + "\n")
    for name, why in skipped.items():
        print(f"skipped {name}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
