#!/usr/bin/env python3
"""Record the test machine's conditions for one run (protocol.md §3) as JSON.

Runs on the test machine with the standard library only, as the ordinary user (no sudo).
Anything that cannot be read is recorded as "unavailable: <reason>", never guessed.

    python3 manifest.py --out run-manifest.json [--loop-tid TID] [--repo DIR]

The loop thread's timer slack is not readable from outside without privileges. The timing
probe reports it from inside the thread (view V1).
"""
import argparse
import datetime
import json
import os
import platform
import re
import resource
import subprocess
from pathlib import Path

SCHEMA_VERSION = 2  # 2: adds "scheduled"
# Timers that download or install updates; paused for formal sessions (protocol.md §3).
UPDATER_TIMERS = ["apt-daily.timer", "apt-daily-upgrade.timer", "update-notifier-download.timer",
                  "fwupd-refresh.timer"]


# ---------- parsing helpers (unit-tested) ----------

def parse_cpulist(text):
    """Expand a kernel CPU list such as '0-3,6,8-9' into [0, 1, 2, 3, 6, 8, 9]."""
    cpus = []
    for part in text.strip().split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        cpus.extend(range(int(lo), int(hi or lo) + 1))
    return cpus


def core_types(root):
    """Hybrid CPU core types from the PMU directories (empty on non-hybrid machines)."""
    out = {}
    for pmu in ("cpu_core", "cpu_atom"):
        f = Path(root, "sys/devices", pmu, "cpus")
        if f.exists():
            out[pmu] = parse_cpulist(f.read_text())
    return out


def idle_states(root, cpu):
    """CPU idle states for one CPU, in state order, with exit latency and target residency (µs)."""
    base = Path(root, f"sys/devices/system/cpu/cpu{cpu}/cpuidle")
    states = []
    for d in sorted(base.glob("state*"), key=lambda p: int(p.name[5:])):
        states.append({
            "state": int(d.name[5:]),
            "name": (d / "name").read_text().strip(),
            "latency_us": int((d / "latency").read_text()),
            "residency_us": int((d / "residency").read_text()),
            "disabled": (d / "disable").read_text().strip() != "0",
        })
    return states


def per_cpu_values(root, rel):
    """Distinct values of a per-CPU sysfs file, mapped to the CPUs that have each value."""
    out = {}
    cpus = Path(root, "sys/devices/system/cpu").glob("cpu[0-9]*")
    for d in sorted(cpus, key=lambda p: int(p.name[3:])):
        f = d / rel
        if f.exists():
            out.setdefault(f.read_text().strip(), []).append(int(d.name[3:]))
    return dict(sorted(out.items()))


def preempt_mode_from_log(text):
    """Preemption mode from the kernel log line 'Dynamic Preempt: <mode>', or None."""
    m = re.search(r"Dynamic Preempt:\s*(\S+)", text)
    return m.group(1) if m else None


_SPAN_US = {"w": 604_800_000_000, "d": 86_400_000_000, "h": 3_600_000_000, "min": 60_000_000,
            "s": 1_000_000, "ms": 1_000, "us": 1}


def parse_timespan_us(text):
    """A systemd time span such as '5min 4.482885s' in whole microseconds; '0' (never) is None."""
    text = text.strip()
    if text == "0":
        return None
    total = 0
    for part in text.split():
        m = re.fullmatch(r"(\d+(?:\.\d+)?)([a-z]+)", part)
        if not m or m.group(2) not in _SPAN_US:
            raise ValueError(f"unrecognised time span {text!r}")
        total += round(float(m.group(1)) * _SPAN_US[m.group(2)])
    return total


def parse_timer_triggers(text):
    """Last trigger (monotonic µs, or None) per timer, from `systemctl show -p Id,LastTriggerUSecMonotonic`."""
    out = {}
    for block in text.strip().split("\n\n"):
        fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        out[fields["Id"]] = parse_timespan_us(fields["LastTriggerUSecMonotonic"])
    return out


def timers_fired_between(triggers, t0_ns, t1_ns):
    """Timers whose last trigger (monotonic µs) lies in [t0, t1] (monotonic ns).

    Use the triggers read just after the window closes. A timer that fired in the window and
    again before that read shows only its later trigger; with the end read seconds after the
    window, that would take two firings seconds apart.
    """
    return sorted(u for u, last in triggers.items()
                  if last is not None and t0_ns <= last * 1000 <= t1_ns)


# ---------- collection (runs on the test machine) ----------

def _safe(fn):
    try:
        return fn()
    except Exception as exc:  # recorded, never guessed
        return f"unavailable: {type(exc).__name__}: {exc}"


def _run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=30).stdout.strip()


def _read(path):
    return Path(path).read_text().strip()


def _os_release():
    fields = dict(
        line.split("=", 1) for line in _read("/etc/os-release").splitlines() if "=" in line
    )
    return fields.get("PRETTY_NAME", "").strip('"')


def _cpu_model():
    for line in _read("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return None


def _mem_total_kib():
    for line in _read("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            return int(line.split()[1])
    return None


def _upgrade_history():
    logs = sorted(Path("/var/log/dist-upgrade").glob("*.log"))
    return {"dist_upgrade_logs": [p.name for p in logs]} if logs else {"dist_upgrade_logs": []}


def _ros_packages():
    out = _run("dpkg-query", "-W", "-f=${Package} ${Version}\n", "ros-jazzy-*")
    return dict(line.split(" ", 1) for line in out.splitlines() if line)


def _temperatures():
    out = {}
    for z in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
        try:
            out[f"{z.name}:{_read(z / 'type')}"] = int(_read(z / "temp")) / 1000.0
        except OSError:
            continue
    return out


def _power_supply():
    out = {}
    for d in sorted(Path("/sys/class/power_supply").glob("*")):
        entry = {}
        for key in ("type", "online", "status", "capacity"):
            f = d / key
            if f.exists():
                entry[key] = _safe(lambda f=f: _read(f))
        out[d.name] = entry
    return out


def _lid():
    return {p.parent.name: _read(p).split(":", 1)[1].strip()
            for p in Path("/proc/acpi/button/lid").glob("*/state")}


def _max_freq_khz():
    return per_cpu_values("/", "cpufreq/cpuinfo_max_freq")


def _limits():
    rt_soft, rt_hard = resource.getrlimit(resource.RLIMIT_RTPRIO)
    ml_soft, ml_hard = resource.getrlimit(resource.RLIMIT_MEMLOCK)
    return {"rtprio": [rt_soft, rt_hard], "memlock_bytes": [ml_soft, ml_hard]}


_POLICY_NAMES = {
    os.SCHED_OTHER: "SCHED_OTHER", os.SCHED_FIFO: "SCHED_FIFO", os.SCHED_RR: "SCHED_RR",
    getattr(os, "SCHED_BATCH", -1): "SCHED_BATCH", getattr(os, "SCHED_IDLE", -1): "SCHED_IDLE",
}


def _loop_thread(tid):
    policy = os.sched_getscheduler(tid)
    return {
        "tid": tid,
        "policy": _POLICY_NAMES.get(policy, str(policy)),
        "priority": os.sched_getparam(tid).sched_priority,
        "timer_slack_ns": "reported by the timing probe (not readable from outside)",
    }


def collect(repo, loop_tid=None):
    rev_file = Path(repo, "REVISION")
    return {
        "schema_version": SCHEMA_VERSION,
        "run": {
            "date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "revision": _safe(lambda: _read(rev_file)),
        },
        "platform": {
            "uname": " ".join(platform.uname()),
            "kernel_cmdline": _safe(lambda: _read("/proc/cmdline")),
            "preempt_mode": _safe(lambda: preempt_mode_from_log(_run("journalctl", "-k", "-b", "--no-pager"))),
            "os": _safe(_os_release),
            "upgrade_history": _safe(_upgrade_history),
            "cpu_model": _safe(_cpu_model),
            "logical_cpus": os.cpu_count(),
            "mem_total_kib": _safe(_mem_total_kib),
            "compiler": _safe(lambda: _run("g++", "--version").splitlines()[0]),
            "ros_packages": _safe(_ros_packages),
        },
        "cpu_topology": {
            "core_types": _safe(lambda: core_types("/")),
            "max_freq_khz": _safe(_max_freq_khz),
        },
        "power": {
            "scaling_driver": _safe(lambda: per_cpu_values("/", "cpufreq/scaling_driver")),
            "governor": _safe(lambda: per_cpu_values("/", "cpufreq/scaling_governor")),
            "energy_performance_preference": _safe(
                lambda: per_cpu_values("/", "cpufreq/energy_performance_preference")),
            "power_profile": _safe(lambda: _run("powerprofilesctl", "get")),
            "cpuidle_governor": _safe(lambda: _read("/sys/devices/system/cpu/cpuidle/current_governor")),
            "idle_states_cpu0": _safe(lambda: idle_states("/", cpu=0)),
            "power_supply": _safe(_power_supply),
            "lid": _safe(_lid),
        },
        "limits": _safe(_limits),
        "loop_thread": _safe(lambda: _loop_thread(loop_tid)) if loop_tid else None,
        "load": {"stress_ng": _safe(lambda: _run("stress-ng", "--version"))},
        "scheduled": {
            "timer_last_trigger_mono_us": _safe(lambda: parse_timer_triggers(_run(
                "systemctl", "show", "--type=timer", "--all", "-p", "Id,LastTriggerUSecMonotonic",
                "*.timer"))),
            "updater_timers_active": _safe(lambda: dict(zip(UPDATER_TIMERS, subprocess.run(
                ["systemctl", "is-active", *UPDATER_TIMERS], capture_output=True, text=True,
                timeout=30).stdout.split()))),
            "snap_refresh": _safe(lambda: _run("snap", "refresh", "--time").splitlines()),
        },
        "condition": {
            "temperatures_c": _safe(_temperatures),
            "sessions": _safe(lambda: _run("loginctl", "list-sessions", "--no-legend").splitlines()),
            "processes": _safe(lambda: _run("ps", "-eo", "pid,cls,rtprio,psr,pcpu,comm",
                                            "--sort=-pcpu").splitlines()),
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="output JSON file")
    ap.add_argument("--loop-tid", type=int, help="control-loop thread ID, as logged by the probe")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[3]),
                    help="synced repository root (holds REVISION)")
    args = ap.parse_args()
    data = collect(args.repo, args.loop_tid)
    Path(args.out).write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
