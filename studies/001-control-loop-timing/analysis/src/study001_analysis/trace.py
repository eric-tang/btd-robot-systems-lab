"""Kernel trace (view V2, protocol.md §1 and §4): parse `trace-cmd report -t` text and join it
to the probe's records.

The trace holds, for the loop thread only, `hrtimer_start`, `sched_wakeup` and `sched_switch`,
plus `power:cpu_idle` on all CPUs, on the monotonic clock: the same clock as the probe.
"""
import re
from dataclasses import dataclass

import numpy as np

EXIT = 4294967295  # cpu_idle state value for "leaving idle"

_EVENT = re.compile(r"^\s*(.*)-(\d+)\s+\[(\d+)\]\s+(\d+)\.(\d{9}):\s+(\w+):\s+(.*)$")
_TIMER = re.compile(r"function=(\S+?)(?:/\S*)?\s+expires=(\d+)\s+softexpires=(\d+)")
_WAKE = re.compile(r":(\d+) \[\d+\] CPU:(\d+)\s*$")
_SWITCH = re.compile(r"==>\s+.*:(\d+) \[\d+\]\s*$")
_IDLE = re.compile(r"state=(\d+) cpu_id=(\d+)")


@dataclass
class Trace:
    sleep_arm: np.ndarray       # when the loop armed its sleep timer
    sleep_soft: np.ndarray      # softexpires: the requested wake time
    sleep_expires: np.ndarray   # expires: latest permitted wake time (soft + timer slack)
    wake_t: np.ndarray
    wake_cpu: np.ndarray        # CPU the wakeup ran on (where the timer fired)
    wake_target: np.ndarray     # CPU the loop thread was woken onto
    wake_from_idle: np.ndarray  # the wakeup ran in the idle task (the CPU was idle)
    run_t: np.ndarray           # loop thread switched in
    run_cpu: np.ndarray
    idle_t: np.ndarray
    idle_cpu: np.ndarray
    idle_state: np.ndarray      # state index entered, or EXIT


def parse_trace_report(lines, tid):
    """Parse `trace-cmd report -t` lines; keep the loop thread's events and all idle events.

    Only `hrtimer_wakeup` timers armed by the loop thread are its sleeps; it also arms other
    kernel timers (for example `dl_task_timer`), which are ignored (protocol §1).
    """
    cols = {k: [] for k in Trace.__dataclass_fields__}
    for raw in lines:
        m = _EVENT.match(raw)
        if not m:
            continue
        pid, cpu, t = int(m[2]), int(m[3]), int(m[4]) * 1_000_000_000 + int(m[5])
        event, rest = m[6], m[7]
        if event == "hrtimer_start":
            f = _TIMER.search(rest)
            if f and pid == tid and f[1] == "hrtimer_wakeup":
                cols["sleep_arm"].append(t)
                cols["sleep_expires"].append(int(f[2]))
                cols["sleep_soft"].append(int(f[3]))
        elif event == "sched_wakeup":
            f = _WAKE.search(rest)
            if f and int(f[1]) == tid:
                cols["wake_t"].append(t)
                cols["wake_cpu"].append(cpu)
                cols["wake_target"].append(int(f[2]))
                cols["wake_from_idle"].append(pid == 0)
        elif event == "sched_switch":
            f = _SWITCH.search(rest)
            if f and int(f[1]) == tid:
                cols["run_t"].append(t)
                cols["run_cpu"].append(cpu)
        elif event == "cpu_idle":
            f = _IDLE.search(rest)
            if f:
                cols["idle_t"].append(t)
                cols["idle_state"].append(int(f[1]))
                cols["idle_cpu"].append(int(f[2]))
    dtypes = {"wake_from_idle": bool}
    return Trace(**{k: np.asarray(v, dtype=dtypes.get(k, np.int64)) for k, v in cols.items()})


@dataclass
class Cycles:
    arm: np.ndarray
    soft: np.ndarray
    expires: np.ndarray
    wake: np.ndarray        # float ns; NaN where not found
    run: np.ndarray
    read_enter: np.ndarray
    wake_index: np.ndarray  # index into the trace's wakeups, -1 where not found
    run_index: np.ndarray   # index into the trace's switch-ins, -1 where not found


def _first_in(times, lo, hi):
    """Index of the first value of sorted `times` in [lo, hi) for each window, or -1."""
    i = np.searchsorted(times, lo, side="left")
    ok = i < times.size
    ok[ok] = times[i[ok]] < hi[ok]
    return np.where(ok, i, -1)


def _pick(times, lo, hi, valid):
    idx = np.where(valid, _first_in(times, np.where(valid, lo, 0).astype(np.int64), hi), -1)
    val = np.full(idx.shape, np.nan)
    val[idx >= 0] = times[idx[idx >= 0]]
    return idx, val


def join_cycles(trace, read_enter):
    """Link each sleep to its wakeup, its switch-in and the probe's next read() entry.

    Each step must fall after the previous one and before the next sleep is armed, so a
    missing event stays unknown (NaN) instead of being taken from the following cycle.
    """
    arm = trace.sleep_arm
    end = np.append(arm[1:], np.iinfo(np.int64).max)
    read_enter = np.sort(np.asarray(read_enter, dtype=np.int64))
    wi, wake = _pick(trace.wake_t, arm, end, np.ones(arm.shape, bool))
    ri, run = _pick(trace.run_t, np.nan_to_num(wake), end, wi >= 0)
    _, rd = _pick(read_enter, np.nan_to_num(run), end, ~np.isnan(run))
    return Cycles(arm=arm, soft=trace.sleep_soft, expires=trace.sleep_expires,
                  wake=wake, run=run, read_enter=rd, wake_index=wi, run_index=ri)


def wake_idle_states(trace):
    """For each wakeup: the idle state its CPU last entered, if the CPU was idle; else -1."""
    out = np.full(trace.wake_t.size, -1, dtype=np.int64)
    entries = trace.idle_state != EXIT
    for cpu in np.unique(trace.wake_cpu):
        on = (trace.idle_cpu == cpu) & entries
        t, s = trace.idle_t[on], trace.idle_state[on]
        sel = np.flatnonzero((trace.wake_cpu == cpu) & trace.wake_from_idle)
        i = np.searchsorted(t, trace.wake_t[sel], side="right") - 1
        out[sel] = np.where(i >= 0, s[np.maximum(i, 0)] if s.size else -1, -1)
    return out
