"""Analysis of one run directory (protocol.md §1 and §5).

    result, arrays = analyze_run(run_dir)

`result` is a JSON-ready dict of per-run statistics; `arrays` holds the per-cycle values the
figures need. Only cycles inside the measured window count (run.json: measure_start/end).

- V1 (probe): start proxy = read entry; start intervals only between consecutive records, never
  across a lost record; stage durations; execution time; core types; migrations.
- V2 (kernel trace): release grid from timer soft expiries; release lag split into wakeup latency
  and scheduling delay; response time; misses; dropped releases; idle state before each wakeup.
- V1 against V2: start-proxy offset and CPU agreement.
- V3: the end-of-run statistics snapshot as reported, and /diagnostics levels inside the window.

`problems` make a run unusable (it is reported, never silently dropped); `notes` are flags that
must be reported next to the run's results.
"""
import gzip
import json
from pathlib import Path

import numpy as np

from .grid import reconstruct_release_grid
from .metrics import count_misses, dropped_from_grid, lag_decomposition, stage_durations
from .records import FLAG_NO_READ, check_probe_run, load_probe_info, load_probe_records
from .summary import summarize
from .trace import join_cycles, parse_trace_report, wake_idle_states

PERIOD_NS = 1_000_000
CM_STATUS = "controller_manager: Controller Manager Activity"
FIFO_FAILED = "Could not enable FIFO RT scheduling policy"
SHALLOW_UPTO = "C1E"  # protocol H1c: C1E or shallower
DEEP_FROM = "C6"      # protocol H1c: C6 or deeper
_NOT_STATISTICS = ("idle_state", "release")  # per-cycle labels and absolute times


def core_type_map(topology):
    """CPU -> performance / efficiency / low_power_efficiency, from the manifest's topology.

    Hybrid PMUs only separate cpu_core from cpu_atom. Atom CPUs whose maximum frequency is below
    that of the other atom CPUs are the low-power efficiency cores.
    """
    types = topology["core_types"]
    freq = {cpu: int(khz) for khz, cpus in topology.get("max_freq_khz", {}).items() for cpu in cpus}
    out = {cpu: "performance" for cpu in types.get("cpu_core", [])}
    atoms = types.get("cpu_atom", [])
    top = max((freq.get(c, 0) for c in atoms), default=0)
    for cpu in atoms:
        out[cpu] = "low_power_efficiency" if freq.get(cpu, top) < top else "efficiency"
    return out


def parse_stats_snapshot(text):
    """name -> value from a `ros2 topic echo` of pal_statistics_msgs/msg/Statistics."""
    out, name = {}, None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("- name:"):
            name = s.split(":", 1)[1].strip()
        elif s.startswith("value:") and name is not None:
            out[name] = float(s.split(":", 1)[1])
            name = None
    return out


def _stats(arrays):
    return {k: summarize(v) for k, v in arrays.items()}


def _v1(rec, t0, t1, period, cores):
    no_read = (rec["flags"] & FLAG_NO_READ) != 0
    f = {k: rec[k].astype(float) for k in ("read_enter_ns", "read_exit_ns", "write_enter_ns", "write_exit_ns")}
    for k in ("read_enter_ns", "read_exit_ns"):
        f[k][no_read] = np.nan
    t = np.where(no_read, f["write_enter_ns"], f["read_enter_ns"])
    win = (t >= t0) & (t < t1)
    seq = rec["seq"][win].astype(np.int64)
    start = f["read_enter_ns"][win]
    consecutive = np.diff(seq) == 1
    interval = np.where(consecutive, np.diff(start), np.nan)
    periods = np.rint(interval[~np.isnan(interval)] / period)
    cpu = rec["cpu"][win]
    stages = stage_durations(start, f["read_exit_ns"][win], f["write_enter_ns"][win], f["write_exit_ns"][win])
    kinds = [cores.get(int(c), "unknown") for c in cpu]
    n = max(len(kinds), 1)
    shares = {k: sum(x == k for x in kinds) / n
              for k in ("performance", "efficiency", "low_power_efficiency", "unknown")}
    arrays = {"start_interval": interval, "interval_deviation": np.abs(interval - period), **stages}
    counts = {"v1_cycles": int(win.sum()), "no_read": int(no_read[win].sum()),
              "probe_records_missing": int(np.sum(np.diff(seq) - 1)) if seq.size else 0,
              "dropped_releases_estimate_v1": int(np.sum(np.maximum(periods - 1, 0))),
              "migrations": int(np.sum(consecutive & (np.diff(cpu) != 0)))}
    return arrays, counts, shares, win


def _idle_classes(names):
    if SHALLOW_UPTO in names and DEEP_FROM in names:
        return names.index(SHALLOW_UPTO), names.index(DEEP_FROM)
    return None


def _v2(lines, tid, rec, win, t0, t1, period, idle_names):
    tr = parse_trace_report(lines, tid)
    cyc = join_cycles(tr, rec["read_enter_ns"][win])  # -1 (no read) never falls in a join window
    sel = (cyc.soft >= t0) & (cyc.soft < t1)
    soft = cyc.soft[sel]
    grid = reconstruct_release_grid(soft.astype(float), period)
    release = grid.release
    wake, run, rd = cyc.wake[sel], cyc.run[sel], cyc.read_enter[sel]
    lag = lag_decomposition(release, wake, run)

    order = np.argsort(rec["read_enter_ns"])
    rec_re = rec["read_enter_ns"][order]
    joined = ~np.isnan(rd)
    idx = np.full(rd.shape, -1)
    idx[joined] = order[np.searchsorted(rec_re, rd[joined].astype(np.int64))]
    completion = np.full(rd.shape, np.nan)
    completion[joined] = rec["write_exit_ns"][idx[joined]]
    misses, unknown = count_misses(release, completion, period)

    run_index = cyc.run_index[sel]
    both = joined & (run_index >= 0)
    cpu_agree = (rec["cpu"][idx[both]] == tr.run_cpu[run_index[both]]).mean() if both.any() else float("nan")

    wake_index = cyc.wake_index[sel]
    states = np.full(wake_index.shape, -2)  # -2: no wakeup found
    states[wake_index >= 0] = wake_idle_states(tr)[wake_index[wake_index >= 0]]
    wl = lag["wakeup_latency"]
    has = ~np.isnan(wl)
    split = {}
    classes = _idle_classes(idle_names)
    if classes:
        shallow_max, deep_min = classes
        groups = {"shallow": (states >= 0) & (states <= shallow_max), "deep": states >= deep_min,
                  "not_idle": states == -1}
        for name, m in groups.items():
            split[name] = summarize(wl[m & has])
        for name in ("shallow", "deep"):
            split[f"{name}_share"] = float((groups[name] & has).sum() / max(has.sum(), 1))

    arrays = {**lag, "release": release, "response": completion - release, "conversion_gap": grid.gap,
              "timer_slack": (cyc.expires[sel] - cyc.soft[sel]).astype(float),
              "idle_state": states.astype(float), "start_proxy_minus_kernel": rd - run}
    counts = {"v2_sleeps": int(sel.sum()), "v2_joined": int(joined.sum()),
              "displaced": int(grid.displaced.sum()), "grid_ok": bool(grid.ok),
              # trace-cmd starts and stops inside the window, so the trace spans slightly less
              "v2_window_coverage": float((soft[-1] - soft[0] + period) / (t1 - t0)) if soft.size else 0.0,
              "dropped_releases": dropped_from_grid(grid.n), "misses": misses, "miss_unknown": unknown}
    agreement = {"start_proxy_minus_kernel": summarize(rd - run), "cpu_agreement": float(cpu_agree)}
    return arrays, counts, agreement, split, grid.ok


def _diagnostics(path, t0_real, t1_real):
    """Levels per status inside the window, and for the controller manager's own status its
    highest level and largest periodicity mean error |periodicity.average - update_rate| (Hz)."""
    levels, n, cm_level, cm_err = {}, 0, None, None
    for line in Path(path).read_text().splitlines():
        msg = json.loads(line)
        if not t0_real <= msg["recv_real_ns"] < t1_real:
            continue
        n += 1
        for s in msg["status"]:
            per = levels.setdefault(s["name"], {})
            per[str(s["level"])] = per.get(str(s["level"]), 0) + 1
            if s["name"] == CM_STATUS:
                cm_level = max(s["level"], cm_level if cm_level is not None else -1)
                v = s["values"]
                if "periodicity.average" in v and "update_rate" in v:
                    err = abs(float(v["periodicity.average"]) - float(v["update_rate"]))
                    cm_err = max(err, cm_err if cm_err is not None else -1.0)
    return {"messages": n, "levels": levels, "cm_max_level": cm_level, "max_mean_error_hz": cm_err}


def analyze_run(run_dir, period=PERIOD_NS):
    d = Path(run_dir)
    run = json.loads((d / "run.json").read_text())
    cfg = run.get("config", {})
    problems, notes = [], []
    if run.get("status") != "complete":
        problems.append(f"run status is {run.get('status')!r}: {run.get('reason', '')}")
    t0, t1 = run.get("measure_start_mono_ns"), run.get("measure_end_mono_ns")
    result = {"run_id": run.get("run_id"), "revision": run.get("revision"), "config": cfg,
              "problems": problems, "notes": notes,
              "timers_fired_in_window": run.get("timers_fired_in_window")}
    if t0 is None or t1 is None or not (d / "probe-records.bin").exists():
        problems.append("no measured window or no probe records")
        result["usable"] = False
        return result, {}

    info = load_probe_info(d / "probe-info.txt")
    result["loop_policy"] = info.get("loop_policy")
    launch = d / "launch.log"
    result["fifo_warning_logged"] = launch.exists() and FIFO_FAILED in launch.read_text(errors="replace")
    rec = load_probe_records(d / "probe-records.bin")
    problems += [f"probe: {p}" for p in check_probe_run(info, rec.size)]
    manifest = json.loads((d / "manifest-start.json").read_text())
    cores = core_type_map(manifest["cpu_topology"])
    idle_names = [s["name"] for s in manifest.get("power", {}).get("idle_states_cpu0", [])
                  if isinstance(s, dict)]

    v1_arrays, counts, shares, win = _v1(rec, t0, t1, period, cores)
    result.update(counts=counts, v1=_stats(v1_arrays), core_types=shares)
    arrays = {k: np.asarray(v, float) for k, v in v1_arrays.items()}
    arrays["cpu"] = rec["cpu"][win].astype(float)

    report = d / "trace-report.txt.gz"
    if report.exists():
        with gzip.open(report, "rt") as f:
            v2_arrays, v2_counts, agreement, split, grid_ok = _v2(
                f, int(info["loop_tid"]), rec, win, t0, t1, period, idle_names)
        counts.update(v2_counts)
        result.update(v2=_stats({k: v for k, v in v2_arrays.items() if k not in _NOT_STATISTICS}),
                      agreement=agreement, idle_split=split)
        arrays.update({k: np.asarray(v, float) for k, v in v2_arrays.items()})
        if not grid_ok:
            problems.append("release grid reconstruction failed (two expiries on one grid point)")
        if not split:
            notes.append(f"idle states {idle_names} lack {SHALLOW_UPTO}/{DEEP_FROM}; no idle split")
    elif cfg.get("trace"):
        problems.append("traced case but the kernel trace report is missing")

    v3 = {}
    snap = d / "v3-stats-end.yaml"
    stats = parse_stats_snapshot(snap.read_text()) if snap.exists() else {}
    if stats:
        v3["snapshot"] = stats
    else:
        notes.append("no V3 statistics snapshot")
    diag = d / "v3-diagnostics.jsonl"
    if diag.exists() and "measure_start_real_ns" in run:
        v3["diagnostics"] = _diagnostics(diag, run["measure_start_real_ns"], run["measure_end_real_ns"])
    else:
        notes.append("no V3 diagnostics export for the window")
    result["v3"] = v3
    if run.get("timers_fired_in_window"):
        notes.append(f"timers fired in the window: {run['timers_fired_in_window']}")
    result["usable"] = not problems
    return result, arrays
