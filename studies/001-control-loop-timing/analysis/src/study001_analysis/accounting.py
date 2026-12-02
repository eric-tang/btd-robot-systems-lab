"""Cycle accounting, analysis amendment A1 (RESULTS.md, "Cycle accounting").

    python -m study001_analysis.accounting <runs dir> <analysis dir> --out <dir> [--jobs N]

The frozen analysis counts deadline outcomes over kernel sleeps (V2). A cycle that runs without
sleeping (ros2_control preempted between computing its target and calling sleep_until, after the
target has passed; libstdc++ then returns at once) has no sleep, so the frozen grid counts its
release as dropped and its outcome is neither a miss nor an unknown. This module counts those
cycles from V1 and, where it can be done without guessing, gives them a release and an outcome.

It changes nothing in the frozen analysis: it re-derives the frozen selection, checks that its
counts equal the frozen per-run output, and writes separate files.

Per run, over the span of the release grid (first to last selected sleep):
- span_releases: grid points in the span; sleeps: selected kernel sleeps; dropped_frozen:
  span_releases - sleeps, as the frozen analysis reports it.
- sleepless: V1 cycles between two joined sleeps with no timer armed since the previous cycle.
- extra_with_timer: V1 cycles between two joined sleeps that had a timer armed but no sleep of
  their own (expected 0; reported, not explained away).
- executed: sleeps + sleepless + extra_with_timer. skipped_inferred: span_releases - executed.
- sleepless_known / sleepless_missed: ros2_control advances its target by one period per cycle and
  only ever jumps forward by whole periods (sleeping_policies.cpp 70-88), so targets strictly
  increase. Between joined sleeps at grid points a and c with k extra cycles (no unjoined sleep,
  no armed extra), the j-th extra cycle's release lies in slots a+j ... c-(k+1-j). Its outcome is
  known when its completion is at or before the earliest candidate deadline (met for every
  candidate) or after the latest (missed for every candidate); otherwise it stays unknown. When
  c - a == k + 1 the slot is unique and the outcome always known.
- slot_conflicts: extra cycles in a gap with fewer grid points than cycles (impossible under that
  policy; expected 0).

Limits: cycles outside the first and last joined sleep are not examined (at most a few per run);
the silent aliasing of the frozen grid (RESULTS.md) applies here too.
"""
import argparse
import csv
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

VERSION = "A1 (2026-11-29)"
FIELDS = ["span_releases", "sleeps", "dropped_frozen", "sleepless", "extra_with_timer", "executed",
          "skipped_inferred", "sleepless_known", "sleepless_missed", "slot_conflicts"]


def account(n, rec_index, read_enter, write_exit, arm, r0, period):
    """Accounting for one run. `n`: grid index of each selected sleep, in order. `rec_index`: index
    of each sleep's joined V1 record, -1 if not joined. `read_enter`, `write_exit`: V1 records in
    sequence order. `arm`: times the loop armed a sleep timer. `r0`: grid origin (release of n=0)."""
    n = np.asarray(n, dtype=np.int64)
    idx = np.asarray(rec_index, dtype=np.int64)
    re_ = np.asarray(read_enter, dtype=np.int64)
    we = np.asarray(write_exit, dtype=np.int64)
    arm = np.sort(np.asarray(arm, dtype=np.int64))
    if np.any(np.diff(re_) <= 0):
        raise ValueError("V1 records must be in sequence order with increasing read() entries")

    sleepless = with_timer = known = missed = conflicts = 0
    joined = np.flatnonzero(idx >= 0)
    for a, c in zip(joined[:-1], joined[1:]):
        between = np.arange(idx[a] + 1, idx[c])
        if between.size == 0:
            continue
        armed = np.searchsorted(arm, re_[between]) != np.searchsorted(arm, re_[between - 1])
        unjoined_sleeps = c - a - 1           # their cycles are among `between`, with a timer
        n_armed, n_free = int(armed.sum()), int((~armed).sum())
        with_timer += max(n_armed - unjoined_sleeps, 0)
        sleepless += n_free
        if unjoined_sleeps or n_armed:
            continue
        k = n_free
        if n[c] - n[a] < k + 1:
            conflicts += k
            continue
        j = np.arange(1, k + 1)
        earliest = r0 + (n[a] + j) * period + period          # deadline if released as early as possible
        latest = r0 + (n[c] - (k + 1 - j)) * period + period  # ... as late as possible
        f = we[between]
        met, late = f <= earliest, f > latest
        known += int(np.sum(met | late))
        missed += int(np.sum(late))

    span = int(n[-1] - n[0] + 1) if n.size else 0
    executed = int(n.size) + sleepless + with_timer
    out = {"span_releases": span, "sleeps": int(n.size), "dropped_frozen": span - int(n.size),
            "sleepless": sleepless, "extra_with_timer": with_timer, "executed": executed,
            "skipped_inferred": span - executed, "sleepless_known": known, "sleepless_missed": missed,
            "slot_conflicts": conflicts}
    return {k: int(v) for k, v in out.items()}


def _frozen_selection(run_dir, period):
    """Re-derive the frozen analysis's selection, join and grid (run.py, _v1 and _v2)."""
    from .grid import reconstruct_release_grid
    from .metrics import count_misses, dropped_from_grid
    from .records import FLAG_NO_READ, load_probe_info, load_probe_records
    from .trace import join_cycles, parse_trace_report

    d = Path(run_dir)
    run = json.loads((d / "run.json").read_text())
    t0, t1 = run["measure_start_mono_ns"], run["measure_end_mono_ns"]
    info = load_probe_info(d / "probe-info.txt")
    rec = load_probe_records(d / "probe-records.bin")
    no_read = (rec["flags"] & FLAG_NO_READ) != 0
    t = np.where(no_read, rec["write_enter_ns"], rec["read_enter_ns"])
    win = (t >= t0) & (t < t1)
    with gzip.open(d / "trace-report.txt.gz", "rt") as f:
        tr = parse_trace_report(f, int(info["loop_tid"]))
    cyc = join_cycles(tr, rec["read_enter_ns"][win])
    sel = (cyc.soft >= t0) & (cyc.soft < t1)
    grid = reconstruct_release_grid(cyc.soft[sel].astype(float), period)
    rd = cyc.read_enter[sel]
    order = np.argsort(rec["read_enter_ns"])
    rec_re = rec["read_enter_ns"][order]
    joined = ~np.isnan(rd)
    idx = np.full(rd.shape, -1, dtype=np.int64)
    idx[joined] = order[np.searchsorted(rec_re, rd[joined].astype(np.int64))]
    completion = np.full(rd.shape, np.nan)
    completion[joined] = rec["write_exit_ns"][idx[joined]]
    misses, unknown = count_misses(grid.release, completion, period)
    frozen = {"v2_sleeps": int(sel.sum()), "v2_joined": int(joined.sum()),
              "dropped_releases": dropped_from_grid(grid.n), "misses": misses, "miss_unknown": unknown,
              "grid_ok": bool(grid.ok)}
    ok = ~np.isnan(grid.release)
    r0 = float(np.median(grid.release[ok] - grid.n[ok] * period))
    if no_read.any():
        raise ValueError(f"{d.name}: records without read() entry; not handled")
    return frozen, grid.n, idx, rec["read_enter_ns"], rec["write_exit_ns"], tr.sleep_arm, r0


def account_run(run_dir, frozen_json, period=1_000_000):
    frozen, n, idx, re_, we, arm, r0 = _frozen_selection(run_dir, period)
    expected = json.loads(Path(frozen_json).read_text())["counts"]
    mismatch = {k: (v, expected.get(k)) for k, v in frozen.items() if expected.get(k) != v}
    if mismatch:
        raise ValueError(f"{Path(run_dir).name}: re-derived counts differ from the frozen output: {mismatch}")
    a = account(n, idx, re_, we, arm, r0, period)
    if a["dropped_frozen"] != frozen["dropped_releases"]:
        raise ValueError(f"{Path(run_dir).name}: span identity broken")
    return {"run_id": Path(run_dir).name, "grid_ok": frozen["grid_ok"], "misses_frozen": frozen["misses"],
            "unknown_frozen": frozen["miss_unknown"], **a}


def derived(row):
    """Outcome counts over executed cycles, with the sleepless cycles added."""
    known = row["sleeps"] - row["unknown_frozen"] + row["sleepless_known"]
    misses = row["misses_frozen"] + row["sleepless_missed"]
    unknown = row["unknown_frozen"] + (row["sleepless"] - row["sleepless_known"]) + row["extra_with_timer"]
    total = known + unknown
    return {"outcomes_known_a1": known, "misses_a1": misses, "unknown_a1": unknown,
            "miss_fraction_known_a1": misses / known if known else None,
            "miss_fraction_if_unknown_missed_a1": (misses + unknown) / total if total else None}


def table(rows):
    """The table quoted in RESULTS.md: runs with at least one cycle that ran without sleeping."""
    from .report import markdown
    cols = ["run_id", "grid_ok", "dropped_frozen", "sleepless", "skipped_inferred", "sleepless_known",
            "sleepless_missed", "misses_a1", "unknown_frozen", "unknown_a1", "miss_pct_known_a1",
            "miss_pct_if_unknown_missed_a1"]
    heads = ["Run", "Usable", "Dropped (frozen)", "Ran without sleeping", "Skipped (inferred)",
             "Without sleep: outcome known", "Without sleep: missed", "Misses", "Unknown (frozen)",
             "Unknown (A1)", "Miss % of known (A1)", "Miss % if every unknown missed"]
    shown = [{**r, "miss_pct_known_a1": 100 * r["miss_fraction_known_a1"],
              "miss_pct_if_unknown_missed_a1": 100 * r["miss_fraction_if_unknown_missed_a1"]}
             for r in rows if r["sleepless"] > 0]
    return markdown(cols, shown, heads)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("runs", type=Path)
    p.add_argument("analysis", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--from-json", type=Path, help="render accounting.md from an existing accounting.json")
    p.add_argument("--check", type=Path, help="fail unless this file quotes the table verbatim")
    args = p.parse_args(argv)
    if args.from_json:
        rows = json.loads(args.from_json.read_text())["runs"]
        md = table(rows)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "accounting.md").write_text(md)
        if args.check and md not in args.check.read_text():
            print(f"{args.check} does not quote the current accounting table")
            return 1
        return 0
    jobs = []
    for fj in sorted((args.analysis / "runs").glob("*.json")):
        d = args.runs / fj.stem
        if (d / "trace-report.txt.gz").exists():
            jobs.append((d, fj))
    with ProcessPoolExecutor(args.jobs) as ex:
        rows = list(ex.map(account_run, *zip(*jobs)))
    rows = [{**r, **derived(r)} for r in rows]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "accounting.json").write_text(json.dumps(
        {"version": VERSION, "label": "independently measured; analysis amendment A1", "runs": rows},
        indent=1) + "\n")
    cols = list(rows[0])
    with open(args.out / "accounting.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows({k: ("" if v is None else v) for k, v in r.items()} for r in rows)
    (args.out / "accounting.md").write_text(table(rows))
    print(f"{len(rows)} traced runs; re-derived counts equal the frozen output in every run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
