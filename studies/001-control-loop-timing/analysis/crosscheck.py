"""Cross-check of Study 001's headline numbers from the raw files (RESULTS.md, "How far to trust these numbers").

    python crosscheck.py <lab-data>/study001/runs [--out crosscheck.json]

Written separately from the study001_analysis package and imports nothing from it: its own trace
parser, its own pairing of events, integer nanoseconds throughout. It needs only numpy.

Where the package reconstructs the release grid, this script uses the timer's soft expiry as the
release instead. The soft expiry is the release plus the conversion gap (>= 0, median below 1 us),
so wakeup latency and release lag here are slightly smaller than the package's, and a deadline
counted here (completion > soft expiry + T) is slightly later. Scheduling delay (switch-in minus
wakeup) needs no release, so it must agree closely. Agreement is judged against these expectations,
not by exact equality.
"""
import argparse
import gzip
import json
import re
from pathlib import Path

import numpy as np

T = 1_000_000  # ns
EVENT = re.compile(r"^\s*.+?-(\d+)\s+\[(\d+)\]\s+(\d+)\.(\d{9}):\s+(\w+):\s*(.*)$")
REC = np.dtype([("seq", "<u8"), ("read_enter", "<i8"), ("read_exit", "<i8"), ("write_enter", "<i8"),
                ("write_exit", "<i8"), ("cpu", "<i4"), ("flags", "<u4")])
REC_HEADER = 16


def ns(sec, frac):
    return int(sec) * 1_000_000_000 + int(frac)


def loop_events(path, tid):
    """Arrays of (arm time, soft expiry) for the loop's sleeps, its wakeup times and switch-in times."""
    arms, softs, wakes, runs = [], [], [], []
    me = f":{tid} ["
    with gzip.open(path, "rt", errors="replace") as f:
        for line in f:
            if me not in line and f"-{tid} " not in line:
                continue
            m = EVENT.match(line)
            if not m:
                continue
            pid, _, sec, frac, ev, rest = m.groups()
            t = ns(sec, frac)
            if ev == "hrtimer_start" and int(pid) == tid and "function=hrtimer_wakeup" in rest:
                arms.append(t)
                softs.append(int(rest.split("softexpires=", 1)[1].split()[0]))
            elif ev == "sched_wakeup" and rest.startswith(f"ros2_control_no:{tid} "):
                wakes.append(t)
            elif ev == "sched_switch" and f"==> ros2_control_no:{tid} " in rest:
                runs.append(t)
    return (np.array(arms, np.int64), np.array(softs, np.int64), np.array(wakes, np.int64),
            np.array(runs, np.int64))


def first_after(times, after, before):
    """For each interval [after[i], before[i]), the first element of sorted `times` in it, else -1."""
    i = np.searchsorted(times, after, side="left")
    out = np.full(after.shape, -1, np.int64)
    ok = i < times.size
    out[ok] = times[i[ok]]
    out[(out < 0) | (out >= before)] = -1
    return out


def q(x, p):
    x = np.asarray(x)
    return float(np.quantile(x, p, method="higher")) / 1e3 if x.size else None  # us


def check_run(d):
    run = json.loads((d / "run.json").read_text())
    t0, t1 = run["measure_start_mono_ns"], run["measure_end_mono_ns"]
    info = dict(l.split("=", 1) for l in (d / "probe-info.txt").read_text().splitlines() if "=" in l)
    tid = int(info["loop_tid"])
    raw = (d / "probe-records.bin").read_bytes()
    # FORMAT.md: magic "S001PRB1", u32 version, u32 record size, then 48-byte records
    assert raw[:8] == b"S001PRB1" and int.from_bytes(raw[12:16], "little") == REC.itemsize, d
    assert (len(raw) - REC_HEADER) % REC.itemsize == 0, d
    rec = np.frombuffer(raw, REC, offset=REC_HEADER)
    rec = rec[np.argsort(rec["read_enter"])]
    has_read = rec["read_enter"] > 0
    win = has_read & (rec["read_enter"] >= t0) & (rec["read_enter"] < t1)
    re_ = rec["read_enter"][win]
    iv = np.diff(re_)
    out = {"config": run.get("config", {}).get("name") or d.name.split("-r")[0],
           "v1_cycles": int(win.sum()),
           "v1_read_median_us": float(np.median(rec["read_exit"][win] - re_)) / 1e3,
           "v1_rate_from_mean_interval_hz": 1e9 / float(iv.mean()),
           "v1_rate_mean_of_reciprocals_hz": float(np.mean(1e9 / iv))}
    stats = (d / "v3-stats-end.yaml").read_text().splitlines()
    for i, line in enumerate(stats):
        if line.strip() == "- name: OneJoint.stats/read_cycle/periodicity/average":
            out["v3_read_periodicity_average_hz"] = float(stats[i + 1].split(":", 1)[1])
    report = d / "trace-report.txt.gz"
    if not report.exists():
        return out
    arm, soft, wake_t, run_t = loop_events(report, tid)
    order = np.argsort(arm)
    arm, soft = arm[order], soft[order]
    wake_t.sort(); run_t.sort()
    nxt = np.append(arm[1:], np.iinfo(np.int64).max)
    wake = first_after(wake_t, arm, nxt)
    start = first_after(run_t, np.where(wake > 0, wake, nxt), nxt)
    sel = (soft >= t0) & (soft < t1)
    arm, soft, wake, start, nxt = arm[sel], soft[sel], wake[sel], start[sel], nxt[sel]
    ok = (wake > 0) & (start > 0)
    # the probe's read() entry after the switch-in and before the next sleep is armed
    rd = first_after(re_, np.where(ok, start, nxt), nxt)
    idx = np.searchsorted(re_, rd)
    done = rd > 0
    completion = np.full(rd.shape, -1, np.int64)
    completion[done] = rec["write_exit"][win][idx[done]]
    known = done & (completion > 0)
    out.update({
        "v2_sleeps": int(sel.sum()),
        "v2_complete_cycles": int(ok.sum()),
        "wakeup_latency_vs_soft_p50_us": q((wake - soft)[ok], 0.5),
        "scheduling_delay_p50_us": q((start - wake)[ok], 0.5),
        "scheduling_delay_p999_us": q((start - wake)[ok], 0.999),
        "release_lag_vs_soft_p50_us": q((start - soft)[ok], 0.5),
        "release_lag_vs_soft_p999_us": q((start - soft)[ok], 0.999),
        "misses_vs_soft": int(np.sum(completion[known] > soft[known] + T)),
        "outcome_unknown": int(np.sum(~known)),
        "waits_over_500us": int(np.sum((start - wake)[ok] > 500_000)),
        "worst_scheduling_delay_us": q((start - wake)[ok], 1.0),
        "v1_cycles_without_v2_sleep": int(np.sum((re_ >= arm[0]) & (re_ < arm[-1]))) - int(done.sum()),
    })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs_dir", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    results = {}
    for d in sorted(p for p in a.runs_dir.iterdir() if (p / "run.json").exists()):
        results[d.name] = check_run(d)
        print(d.name, json.dumps(results[d.name]), flush=True)
    if a.out:
        a.out.write_text(json.dumps(results, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
