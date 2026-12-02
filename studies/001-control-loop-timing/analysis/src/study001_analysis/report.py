"""Reader-facing tables: one row per run and one per configuration (data/README.md).

    python -m study001_analysis.report <analysis dir> --out <data dir>

<analysis dir> is what `study001_analysis.analyze` wrote. Writes runs.csv, runs.json, cases.json and
tables.md. Every run keeps its row, usable or not; aggregates use usable runs only and report each
run's worst case individually, never a median of maxima. Unknown values are None (CSV: empty,
Markdown: n/a), never zero: an untraced run has no deadline outcomes. No local paths are written.

Definitions (protocol.md §1; RESULTS.md, "Exclusions, unknowns and denominators"):
- outcomes_known = sleeps in the window minus cycles whose deadline outcome is unknown (release or
  completion missing); miss_fraction_known = misses / outcomes_known.
- Cycles that ran without sleeping are not sleeps, so they count as dropped releases and their
  outcome is not tracked (RESULTS.md, "Exclusions, unknowns and denominators").
- cycles_per_second = 1 / mean start interval: the rate the loop actually ran at. ros2_control's
  periodicity statistic is the mean of 1/interval, which is biased high when intervals vary.
- A long wait is a scheduling delay (wakeup to switch-in) above 500 µs; an episode is a group of
  long waits whose cycles lie within WAIT_EPISODE_GAP_CYCLES of each other.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

US = 1_000.0
LONG_WAIT_NS = 500e3
WAIT_EPISODE_GAP_CYCLES = 20
V3_RATE = "OneJoint.stats/read_cycle/periodicity/average"
CASE_ORDER = ["e00", "e01", "e02", "e03a", "e03b", "e04d500", "e04d900", "e04d1500", "o1"]

RUN_COLUMNS = [
    "run_id", "case", "repeat", "policy", "load", "delay_us", "traced", "usable", "problems",
    "v1_cycles", "cycles_per_second_hz", "v3_read_periodicity_average_hz", "read_p50_us",
    "execution_p99_9_us", "execution_max_us", "performance_core_share",
    "v2_sleeps", "v2_joined", "displaced", "v2_window_coverage", "outcomes_known", "misses", "miss_unknown",
    "miss_fraction_known", "dropped_releases",
    "wakeup_latency_p50_us", "scheduling_delay_p99_9_us", "scheduling_delay_max_us",
    "waits_over_500us", "wait_episodes",
    "release_lag_p50_us", "release_lag_p99_9_us", "release_lag_max_us",
    "response_p50_us", "response_p99_9_us", "response_max_us",
    "diagnostics_max_level", "diagnostics_messages",
]
SPREAD = ["cycles_per_second_hz", "v3_read_periodicity_average_hz", "read_p50_us", "wakeup_latency_p50_us",
          "scheduling_delay_p99_9_us", "release_lag_p50_us", "release_lag_p99_9_us", "response_p50_us",
          "response_p99_9_us", "miss_fraction_known", "performance_core_share"]
WORST = ["scheduling_delay_max_us", "release_lag_max_us", "response_max_us", "execution_max_us"]
TOTALS = ["v1_cycles", "v2_sleeps", "outcomes_known", "misses", "miss_unknown", "dropped_releases",
          "waits_over_500us", "wait_episodes", "displaced"]


def _get(d, path):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _us(v):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v) / US


def episodes(idx, gap=WAIT_EPISODE_GAP_CYCLES):
    idx = np.asarray(idx)
    return int(np.sum(np.diff(idx) > gap) + 1) if idx.size else 0


def run_row(result, arrays):
    cfg, c = result.get("config", {}), result.get("counts", {})
    iv = np.asarray(arrays.get("start_interval", []), float)
    iv = iv[~np.isnan(iv) & (iv > 0)]
    row = {
        "run_id": result["run_id"], "case": cfg.get("case"), "repeat": cfg.get("repeat"),
        "policy": cfg.get("policy"), "load": cfg.get("load"), "delay_us": cfg.get("delay_us"),
        "traced": bool(cfg.get("trace")), "usable": bool(result.get("usable")),
        "problems": "; ".join(result.get("problems") or []),
        "v1_cycles": c.get("v1_cycles"),
        "cycles_per_second_hz": float(1e9 / iv.mean()) if iv.size else None,
        "v3_read_periodicity_average_hz": _get(result, "v3.snapshot").get(V3_RATE) if _get(result, "v3.snapshot") else None,
        "read_p50_us": _us(_get(result, "v1.read.p50")),
        "execution_p99_9_us": _us(_get(result, "v1.execution.p99_9")),
        "execution_max_us": _us(_get(result, "v1.execution.max")),
        "performance_core_share": _get(result, "core_types.performance"),
        "diagnostics_max_level": _get(result, "v3.diagnostics.cm_max_level"),
        "diagnostics_messages": _get(result, "v3.diagnostics.messages"),
    }
    for k in ("v2_sleeps", "v2_joined", "displaced", "v2_window_coverage", "misses", "miss_unknown",
              "dropped_releases"):
        row[k] = c.get(k)
    traced_ok = row["v2_sleeps"] is not None and row["miss_unknown"] is not None
    row["outcomes_known"] = row["v2_sleeps"] - row["miss_unknown"] if traced_ok else None
    row["miss_fraction_known"] = (row["misses"] / row["outcomes_known"]
                                  if traced_ok and row["outcomes_known"] and row["misses"] is not None else None)
    for name, stat in (("wakeup_latency", "p50"), ("scheduling_delay", "p99_9"), ("scheduling_delay", "max"),
                       ("release_lag", "p50"), ("release_lag", "p99_9"), ("release_lag", "max"),
                       ("response", "p50"), ("response", "p99_9"), ("response", "max")):
        row[f"{name}_{stat}_us"] = _us(_get(result, f"v2.{name}.{stat}"))
    sd = arrays.get("scheduling_delay")
    if sd is None:
        row["waits_over_500us"] = row["wait_episodes"] = None
    else:
        idx = np.flatnonzero(np.nan_to_num(np.asarray(sd, float), nan=0.0) > LONG_WAIT_NS)
        row["waits_over_500us"], row["wait_episodes"] = int(idx.size), episodes(idx)
    return {k: row.get(k) for k in RUN_COLUMNS}


def case_rows(rows):
    by = {}
    for r in rows:
        by.setdefault(r["case"], []).append(r)
    out = []
    for case in sorted(by, key=lambda c: CASE_ORDER.index(c) if c in CASE_ORDER else len(CASE_ORDER)):
        allr = by[case]
        ok = [r for r in allr if r["usable"]]
        row = {"case": case, "runs": len(allr), "usable_runs": len(ok),
               "unusable": [r["run_id"] for r in allr if not r["usable"]]}
        for k in SPREAD:
            vals = [r[k] for r in ok if r[k] is not None]
            row[k] = ({"median": float(np.median(vals)), "min": float(min(vals)), "max": float(max(vals))}
                      if vals else None)
        for k in WORST:
            vals = [r[k] for r in ok]
            row[f"{k}_per_run"] = vals if any(v is not None for v in vals) else None
        for k in TOTALS:
            vals = [r[k] for r in ok]
            row[f"{k}_total"] = int(sum(vals)) if vals and None not in vals else None
        row["runs_with_misses"] = (sum(r["misses"] >= 1 for r in ok)
                                   if ok and all(r["misses"] is not None for r in ok) else None)
        out.append(row)
    return out


def _cell(v):
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, np.integer)):
        return f"{v:,}"
    if isinstance(v, float):
        if v == 0:
            return "0"
        a = abs(v)
        return f"{v:,.0f}" if a >= 1e5 else f"{v:,.1f}" if a >= 9.995 else f"{v:.2f}" if a >= 0.1 else f"{v:.3g}"
    if isinstance(v, dict):
        return f"{_cell(v['median'])} ({_cell(v['min'])}–{_cell(v['max'])})"
    if isinstance(v, list):
        return ", ".join(_cell(x) for x in v) if v else "–"
    return str(v)


def markdown(columns, rows, headers=None):
    head = "| " + " | ".join(headers or columns) + " |"
    rule = "|" + "|".join("---" for _ in columns) + "|"
    return "\n".join([head, rule] + ["| " + " | ".join(_cell(r.get(k)) for k in columns) + " |" for r in rows]) + "\n"


# Tables quoted in RESULTS.md; `--check` asserts that file contains each of them verbatim.
def tables(rows, cases):
    pct = lambda r, k: None if r[k] is None else r[k] * 100  # noqa: E731
    run_view = [{**r, "miss_pct_known": pct(r, "miss_fraction_known"), "perf_pct": pct(r, "performance_core_share"),
                 "coverage_pct": pct(r, "v2_window_coverage")} for r in rows]
    traced = [r for r in run_view if r["traced"]]
    t = {}
    t["Per-run deadline outcomes (traced runs)"] = markdown(
        ["run_id", "usable", "v2_sleeps", "outcomes_known", "misses", "miss_unknown", "miss_pct_known",
         "dropped_releases", "displaced", "coverage_pct"],
        traced, ["Run", "Usable", "Sleeps", "Known outcomes", "Misses", "Unknown", "Miss % of known",
                 "Dropped releases", "Displaced expiries", "Trace covers % of window"])
    t["Per-run latency and worst cases (traced runs, µs)"] = markdown(
        ["run_id", "wakeup_latency_p50_us", "scheduling_delay_p99_9_us", "scheduling_delay_max_us",
         "waits_over_500us", "wait_episodes", "release_lag_p99_9_us", "release_lag_max_us", "response_p50_us",
         "response_max_us", "perf_pct"],
        traced, ["Run", "Wakeup p50", "Sched. delay p99.9", "Sched. delay max", "Waits > 500 µs", "Episodes",
                 "Release lag p99.9", "Release lag max", "Response p50", "Response max", "P-core %"])
    t["Per-run loop rate and diagnostics (all runs)"] = markdown(
        ["run_id", "traced", "usable", "v1_cycles", "cycles_per_second_hz", "v3_read_periodicity_average_hz",
         "read_p50_us", "execution_p99_9_us", "execution_max_us", "diagnostics_max_level"],
        run_view, ["Run", "Traced", "Usable", "Cycles (V1)", "Cycles per second", "V3 reported rate",
                   "Read p50 (µs)", "Execution p99.9 (µs)", "Execution max (µs)", "Diagnostics max level"])
    t["Per configuration (usable runs; median and range across runs; worst case of every run)"] = markdown(
        ["case", "runs", "usable_runs", "wakeup_latency_p50_us", "scheduling_delay_p99_9_us", "release_lag_p99_9_us",
         "release_lag_max_us_per_run", "misses_total", "outcomes_known_total", "runs_with_misses",
         "dropped_releases_total", "waits_over_500us_total", "wait_episodes_total"],
        cases, ["Case", "Runs", "Usable", "Wakeup p50 (µs)", "Sched. delay p99.9 (µs)", "Release lag p99.9 (µs)",
                "Release lag max per run (µs)", "Misses (sum)", "Known outcomes (sum)", "Runs with misses",
                "Dropped releases (sum)", "Waits > 500 µs (sum)", "Episodes (sum)"])
    return t


def tables_markdown(t):
    return "".join(f"### {title}\n\n{body}\n" for title, body in t.items())


def _load(analysis_dir):
    summary = json.loads((analysis_dir / "summary.json").read_text())
    rows = []
    for jf in sorted((analysis_dir / "runs").glob("*.json")):
        npz = jf.with_suffix(".npz")
        arrays = {}
        if npz.exists():
            with np.load(npz) as z:
                arrays = {k: z[k] for k in ("start_interval", "scheduling_delay") if k in z.files}
        rows.append(run_row(json.loads(jf.read_text()), arrays))
    return summary, rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("analysis", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--check", type=Path, help="fail unless this file quotes every table verbatim")
    a = ap.parse_args(argv)
    summary, rows = _load(a.analysis)
    cases = case_rows(rows)
    label = "synthetic_or_development" if summary["synthetic_or_development"] else "independently measured"
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, RUN_COLUMNS)
        w.writeheader()
        w.writerows({k: ("" if v is None else v) for k, v in r.items()} for r in rows)
    (a.out / "runs.json").write_text(json.dumps({"label": label, "runs": rows}, indent=1) + "\n")
    (a.out / "cases.json").write_text(json.dumps({"label": label, "cases": cases}, indent=1) + "\n")
    t = tables(rows, cases)
    (a.out / "tables.md").write_text(("**SYNTHETIC OR DEVELOPMENT DATA**\n\n" if label != "independently measured"
                                      else "") + tables_markdown(t))
    if a.check:
        text = a.check.read_text()
        missing = [title for title, body in t.items() if body not in text]
        for title in missing:
            print(f"{a.check} does not quote the current table: {title}")
        return 1 if missing else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
