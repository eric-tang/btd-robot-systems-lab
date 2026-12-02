"""Analyse runs and aggregate them per configuration (protocol.md §5).

    python -m study001_analysis.analyze <run dir>... --out <dir>
    python -m study001_analysis.analyze --session <lab-data>/sessions/<id> --out <dir>

Writes <out>/runs/<run id>.json (per-run statistics), <out>/runs/<run id>.npz (per-cycle arrays
for figures) and <out>/summary.json: per configuration, the median and min-max range over runs
of every per-run statistic, and the verdicts of protocol §5. Cycles are never pooled across runs.
Unusable runs are listed with their reasons and left out of the statistics, never silently dropped.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from .hypotheses import evaluate
from .run import analyze_run

_SECTIONS = ("counts", "v1", "v2", "agreement", "idle_split", "core_types")


def flatten(result):
    """view.metric.statistic -> number, for every numeric per-run statistic."""
    flat = {}
    for section in _SECTIONS:
        for key, value in result.get(section, {}).items():
            if isinstance(value, dict):
                for stat, v in value.items():
                    if isinstance(v, (int, float)):
                        flat[f"{section}.{key}.{stat}"] = float(v)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                flat[f"{section}.{key}"] = float(value)
    return flat


def aggregate(results):
    by_case = {}
    for r in results:
        case = r["config"].get("case", "unknown")
        entry = by_case.setdefault(case, {"runs": [], "unusable": {}, "notes": {}, "_flat": []})
        if not r["usable"]:
            entry["unusable"][r["run_id"]] = r["problems"]
            continue
        entry["runs"].append(r["run_id"])
        if r.get("notes"):
            entry["notes"][r["run_id"]] = r["notes"]
        entry["_flat"].append(flatten(r))
    for entry in by_case.values():
        flats = entry.pop("_flat")
        stats = {}
        for key in sorted({k for f in flats for k in f}):
            vals = np.array([f[key] for f in flats if key in f and not math.isnan(f[key])])
            if vals.size:
                stats[key] = {"median": float(np.median(vals)), "min": float(vals.min()),
                              "max": float(vals.max())}
                if vals.size != len(flats):
                    stats[key]["n_runs"] = int(vals.size)
        entry["stats"] = stats
    return by_case


def session_run_dirs(session_dir):
    """Run directories of every attempt recorded by a session that left one behind."""
    session_dir = Path(session_dir)
    runs = session_dir.parent.parent / "runs"
    out = []
    for line in (session_dir / "results.jsonl").read_text().splitlines():
        rid = json.loads(line).get("run_id")
        if rid and (runs / rid).is_dir() and runs / rid not in out:
            out.append(runs / rid)
    return out


def _formal(result):
    rev = result.get("revision") or ""
    return bool(rev) and not rev.endswith("-dirty") and not result["config"].get("dev", True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="*", type=Path)
    ap.add_argument("--session", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    dirs = list(a.runs) + (session_run_dirs(a.session) if a.session else [])
    if not dirs:
        ap.error("no runs given")
    (a.out / "runs").mkdir(parents=True, exist_ok=True)
    results = []
    for d in dirs:
        res, arrays = analyze_run(d)
        (a.out / "runs" / f"{res['run_id']}.json").write_text(json.dumps(res, indent=1) + "\n")
        np.savez_compressed(a.out / "runs" / f"{res['run_id']}.npz", **arrays)
        results.append(res)
        print(f"{res['run_id']}: {'usable' if res['usable'] else 'UNUSABLE ' + '; '.join(res['problems'])}")
    summary = {"synthetic_or_development": not all(_formal(r) for r in results),
               "session": str(a.session) if a.session else None,
               "configurations": aggregate(results), "verdicts": evaluate(results)}
    (a.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
