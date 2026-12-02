"""EXPLORATORY: attribute long waits of the loop thread to what ran on its CPU (EVIDENCE.md, section 6).

    python -m study001_analysis.stalls <run dir>... [--threshold-us 500] [--out stalls.json]

Reads trace-report.txt.gz of runs recorded with the exploratory wrapper (s001-trace-x: every
CPU, nothing filtered) and the loop thread id from probe-info.txt. Not part of the frozen
protocol's analysis; these traces serve attribution only (the wrapper's overhead is larger than
V2's, so their latencies are never compared with formal results).

For each wakeup of the loop thread followed by a wait above the threshold before it ran, it
records what was running on the target CPU at the wakeup: the task, the workqueue item that task
was executing, where and why that item was queued (from a timer callback, and on which CPU the
timer was armed), whether the loop ran right after the item ended, and whether the fair deadline
server's timer (dl_task_timer) fired on that CPU shortly before. It also counts, per CPU,
successful tick stops (X1), timer-migration remote expiries (X2/X5), the loop's switch-ins, and
for wakeups whose last CPU was busy, whether the loop woke there or elsewhere (X6).
"""
import argparse
import gzip
import json
import re
from collections import Counter, namedtuple
from pathlib import Path

Event = namedtuple("Event", "comm pid cpu ts event rest")
_LINE = re.compile(r"^\s*(.+?)-(\d+)\s+\[(\d+)\]\s+(\d+\.\d+):\s+(\w+):\s*(.*)$")
_SWITCH = re.compile(r"^(.*):(\d+) \[(\d+)\] (\S+) ==> (.*):(\d+) \[(\d+)\]")
_WAKEUP = re.compile(r"^(.*):(\d+) \[(\d+)\].*CPU:(\d+)")
_FIELD = re.compile(r"(\w+)=(\S+)")
_WORK = re.compile(r"work struct (0x[0-9a-f]+): function (\S+)")
DL_SERVER_LOOKBACK_S = 1.0


def parse_line(line):
    m = _LINE.match(line)
    if not m:
        return None
    comm, pid, cpu, ts, event, rest = m.groups()
    return Event(comm, int(pid), int(cpu), float(ts), event, rest.strip())


def _fields(rest):
    f = dict(_FIELD.findall(rest))
    if "function" in f:  # hrtimer callbacks are printed as "name/0x0"
        f["function"] = f["function"].split("/", 1)[0]
    return f


def attribute(lines, loop_tid, threshold_us=500.0):
    current = {}           # cpu -> (comm, pid) of the running task
    work_running = {}      # pid -> (work ptr, function)
    last_work_end = {}     # cpu -> ts of the last workqueue_execute_end
    in_timer = {}          # cpu -> (timer ptr, function) inside a timer callback
    timer_armed = {}       # timer ptr -> cpu where timer_start ran
    queued = {}            # work ptr -> where/why it was queued
    dl_timer = {}          # cpu -> ts of the last dl_task_timer expiry
    tick_stops, remote, loop_cpus = Counter(), Counter(), Counter()
    busy = {"same_cpu": 0, "other_cpu": 0}
    stalls, wakeups, pending, last_cpu = [], 0, None, None

    for line in lines:
        e = parse_line(line)
        if e is None:
            continue
        ev = e.event
        if ev == "sched_switch":
            m = _SWITCH.match(e.rest)
            if not m:
                continue
            prev_pid, next_comm, next_pid = int(m.group(2)), m.group(5), int(m.group(6))
            current[e.cpu] = (next_comm, next_pid)
            if next_pid == loop_tid:
                loop_cpus[e.cpu] += 1
                if pending is not None:
                    wait_us = (e.ts - pending["ts"]) * 1e6
                    if wait_us > threshold_us:
                        end = last_work_end.get(e.cpu)
                        dl = dl_timer.get(e.cpu)
                        stalls.append({
                            **pending["snapshot"], "t": pending["ts"], "cpu": e.cpu, "wait_us": wait_us,
                            "switch_after_work_end_us": (round((e.ts - end) * 1e6, 3)
                                                         if end is not None and end >= pending["ts"] else None),
                            "dl_server_timer_before": dl is not None and pending["ts"] - DL_SERVER_LOOKBACK_S <= dl <= e.ts,
                        })
                    pending = None
            if next_pid == loop_tid or prev_pid == loop_tid:
                last_cpu = e.cpu
        elif ev == "sched_wakeup":
            m = _WAKEUP.match(e.rest)
            if not m or int(m.group(2)) != loop_tid:
                continue
            wakeups += 1
            target = int(m.group(4))
            comm, pid = current.get(target, ("?", -1))
            work = work_running.get(pid)
            q = queued.get(work[0], {}) if work else {}
            pending = {"ts": e.ts, "snapshot": {
                "running_at_wakeup": comm, "work_at_wakeup": work[1] if work else None,
                "work_queued_on_cpu": q.get("cpu"), "work_req_cpu": q.get("req_cpu"),
                "queued_from_timer": q.get("timer_fn"), "timer_armed_on_cpu": q.get("timer_cpu")}}
            if last_cpu is not None and current.get(last_cpu, ("", 0))[1] != 0:
                busy["same_cpu" if target == last_cpu else "other_cpu"] += 1
        elif ev == "workqueue_execute_start":
            m = _WORK.search(e.rest)
            if m:
                work_running[e.pid] = (m.group(1), m.group(2))
        elif ev == "workqueue_execute_end":
            work_running.pop(e.pid, None)
            last_work_end[e.cpu] = e.ts
        elif ev == "workqueue_queue_work":
            f = _fields(e.rest)
            ptr = e.rest.split("work struct=", 1)[1].split()[0] if "work struct=" in e.rest else None
            timer = in_timer.get(e.cpu)
            queued[ptr] = {"cpu": int(f["cpu"]) if "cpu" in f else e.cpu,
                           "req_cpu": int(f["req_cpu"]) if "req_cpu" in f else None,
                           "timer_fn": timer[1] if timer else None,
                           "timer_cpu": timer_armed.get(timer[0]) if timer else None}
        elif ev == "timer_start":
            f = _fields(e.rest)
            timer_armed[f.get("timer")] = e.cpu
        elif ev == "timer_expire_entry":
            f = _fields(e.rest)
            in_timer[e.cpu] = (f.get("timer"), f.get("function"))
        elif ev == "timer_expire_exit":
            in_timer.pop(e.cpu, None)
        elif ev == "hrtimer_expire_entry":
            if _fields(e.rest).get("function") == "dl_task_timer":
                dl_timer[e.cpu] = e.ts
        elif ev == "tick_stop":
            if _fields(e.rest).get("success") == "1":
                tick_stops[e.cpu] += 1
        elif ev == "tmigr_handle_remote_cpu":
            f = _fields(e.rest)
            if f.get("cpu") is not None and int(f["cpu"]) != e.cpu:
                remote[e.cpu] += 1

    return {"wakeups": wakeups, "stalls": stalls, "tick_stops": dict(tick_stops),
            "remote_expiries": dict(remote), "loop_cpus": dict(loop_cpus), "wakeups_last_cpu_busy": busy}


def _loop_tid(run_dir):
    for line in (run_dir / "probe-info.txt").read_text().splitlines():
        if line.startswith("loop_tid="):
            return int(line.split("=", 1)[1])
    raise ValueError(f"{run_dir}: no loop_tid in probe-info.txt")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--threshold-us", type=float, default=500.0)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    out = {}
    for d in a.runs:
        with gzip.open(d / "trace-report.txt.gz", "rt", errors="replace") as f:
            out[d.name] = attribute(f, _loop_tid(d), a.threshold_us)
        r = out[d.name]
        print(f"{d.name}: {r['wakeups']} wakeups, {len(r['stalls'])} waits > {a.threshold_us:g} µs")
    text = json.dumps({"label": "exploratory", "threshold_us": a.threshold_us, "runs": out}, indent=1)
    if a.out:
        a.out.write_text(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
