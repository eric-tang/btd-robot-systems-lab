#!/usr/bin/env python3
"""Run a Study 001 measurement session: every configuration, repeated, in a recorded order.

Runs on the test machine as the ordinary user, standard library only, inside a detached tmux
session started from the control station (harness/remote.sh); then the control station
disconnects. Each run is one call of run_case.py (protocol.md §4).

    python3 session.py [--seed N] [--repeats 5] [--gap-s 60] [--dev] [--configs e01,o1]
                       [--warmup-s 30] [--duration-s 600]
    python3 session.py --resume <session id>
    touch $LAB_DATA_DIR/sessions/<session id>/STOP     # stop cleanly after the current run

Order: blocked shuffle. Block b holds every configuration once, as repeat b, in an order drawn
from the recorded seed, so drift over the session is spread evenly over the configurations.

Before every run a preflight checks the session's conditions (AC power, no desktop session,
updates paused, no package manager running). If one fails, the session stops: it never
continues under different conditions. A failed run is recorded and the session goes on; two
failed runs in a row stop it. --resume runs every entry whose latest result is not complete,
and only on the commit the session started with.

Output: $LAB_DATA_DIR/sessions/<session id>/ with session.json (seed, plan, settings),
results.jsonl (one line per run attempt), events.jsonl and session.log (run_case output).
"""
import argparse
import datetime
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manifest  # noqa: E402
import run_case  # noqa: E402

CONFIGS = [
    {"name": "e00", "args": ["--delay-us", "300", "--trace"]},
    {"name": "e01", "args": ["--trace"]},
    {"name": "e02", "args": ["--load", "--trace"]},
    {"name": "e03a", "args": ["--policy", "fifo", "--trace"]},
    {"name": "e03b", "args": ["--policy", "fifo", "--load", "--trace"]},
    {"name": "e04d500", "args": ["--delay-us", "500", "--trace"]},
    {"name": "e04d900", "args": ["--delay-us", "900", "--trace"]},
    {"name": "e04d1500", "args": ["--delay-us", "1500", "--trace"]},
    {"name": "o1", "args": []},  # E01 conditions, kernel trace off (tracing overhead check)
]
UPDATER_TIMERS = manifest.UPDATER_TIMERS
# Matched on the program (or interpreted script) of each command line, not the 15-character
# process name: the idle helper unattended-upgrade-shutdown shares the name "unattended-upgr".
PACKAGE_MANAGERS = {"apt", "apt-get", "aptitude", "dpkg", "unattended-upgrade", "packagekitd", "fwupdmgr"}
GRAPHICAL = {"x11", "wayland", "mir"}


class SessionRefused(Exception):
    """The session cannot start or continue under its stated conditions."""


# ---------- decisions (unit-tested) ----------

def plan(seed, repeats, names):
    rng = random.Random(seed)
    entries = []
    for block in range(repeats):
        order = list(names)
        rng.shuffle(order)
        for name in order:
            entries.append({"index": len(entries), "config": name, "repeat": block + 1})
    return entries


def run_case_argv(cfg, repeat, dev, warmup_s, duration_s):
    argv = ["--case", cfg["name"], "--repeat", str(repeat), *cfg["args"],
            "--warmup-s", str(warmup_s), "--duration-s", str(duration_s)]
    return argv + ["--dev"] if dev else argv


def pending(plan_entries, results):
    latest = {}
    for r in results:
        latest[r["index"]] = r["status"]
    return [e for e in plan_entries if latest.get(e["index"]) != "complete"]


def too_many_failures(results):
    return len(results) >= 2 and all(r["status"] != "complete" for r in results[-2:])


def parse_run_case_output(out):
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    if lines:
        rid, sep, rest = lines[-1].partition(": ")
        status = rest.split(" ", 1)[0]
        if sep and run_case.SAFE_NAME.fullmatch(rid) and status in ("complete", "refused", "error"):
            return rid, status
    return None, "error"


def check_resume(meta, revision):
    if meta["revision"] != revision:
        raise SessionRefused(f"session started on {meta['revision']}, tree is now {revision}; "
                             "a session runs on one commit")


def preflight_problems(power, sessions, timers, processes, snap, dev):
    problems = []
    mains = [v for v in power.values() if v.get("type") == "Mains"]
    if not any(v.get("online") == "1" for v in mains):
        problems.append("not on AC power")
    if dev:
        return problems
    for s in sessions:
        if s.get("Class") == "user" and (s.get("Type") in GRAPHICAL or s.get("Seat")):
            problems.append(f"desktop session {s.get('Id')} is logged in ({s.get('Type')} on {s.get('Seat')})")
    for t in UPDATER_TIMERS:
        if timers.get(t) != "inactive":
            problems.append(f"updater timer {t} is {timers.get(t)}, not paused")
    running = sorted({os.path.basename(tok) for cmd in processes for tok in cmd.split()[:2]}
                     & PACKAGE_MANAGERS)
    if running:
        problems.append(f"package manager running: {', '.join(running)}")
    if not any(line.startswith("hold:") for line in snap):
        problems.append("snap refreshes are not held")
    return problems


# ---------- collection and orchestration (exercised by development sessions) ----------

def _out(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout


def collect_preflight():
    power = {}
    for d in Path("/sys/class/power_supply").glob("*"):
        power[d.name] = {k: (d / k).read_text().strip() for k in ("type", "online", "status")
                         if (d / k).exists()}
    sessions = []
    for line in _out("loginctl", "list-sessions", "--no-legend").splitlines():
        if line.split():
            sid = line.split()[0]
            text = _out("loginctl", "show-session", sid, "-p", "Id", "-p", "Class", "-p", "Type",
                        "-p", "Seat", "-p", "Remote")
            sessions.append(dict(ln.split("=", 1) for ln in text.splitlines() if "=" in ln))
    timers = dict(zip(UPDATER_TIMERS, _out("systemctl", "is-active", *UPDATER_TIMERS).split()))
    processes = _out("ps", "-eo", "args", "--no-headers").splitlines()
    snap = _out("snap", "refresh", "--time").splitlines()
    return {"power": power, "sessions": sessions, "timers": timers, "processes": processes, "snap": snap}


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--resume", metavar="SESSION_ID")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--configs", help="comma-separated subset (development sessions only)")
    ap.add_argument("--gap-s", type=int, default=60)
    ap.add_argument("--warmup-s", type=int, default=30)
    ap.add_argument("--duration-s", type=int, default=600)
    ap.add_argument("--dev", action="store_true")
    a = ap.parse_args(argv)
    names = [c["name"] for c in CONFIGS]
    if a.configs:
        if not a.dev:
            ap.error("--configs is for development sessions; a formal session runs the whole matrix")
        a.configs = a.configs.split(",")
        unknown = set(a.configs) - set(names)
        if unknown:
            ap.error(f"unknown configurations: {sorted(unknown)}")
    else:
        a.configs = names
    if not a.dev and (a.repeats, a.warmup_s, a.duration_s) != (5, 30, 600):
        ap.error("a formal session uses the protocol's 5 repeats, 30 s warmup and 600 s duration")
    if a.repeats < 1 or a.gap_s < 0:
        ap.error("repeats >= 1, gap-s >= 0")
    return a


def _append(path, obj):
    with open(path, "a") as f:
        f.write(json.dumps(obj) + "\n")


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def main(argv=None):
    a = parse_args(sys.argv[1:] if argv is None else argv)
    here = Path(__file__).resolve()
    repo = here.parents[3]
    rev_file = repo / "REVISION"
    revision = rev_file.read_text().strip() if rev_file.exists() else None
    data = Path(os.environ.get("LAB_DATA_DIR", "lab-data"))
    if not data.is_absolute():
        data = Path.home() / data

    if a.resume:
        sdir = data / "sessions" / a.resume
        meta = json.loads((sdir / "session.json").read_text())
        check_resume(meta, revision)
    else:
        run_case.check_revision(revision, a.dev)
        seed = a.seed if a.seed is not None else random.SystemRandom().randrange(2**32)
        sid = f"{'dev-' if a.dev else ''}s{datetime.datetime.now().strftime('%Y%m%dT%H%M%S')}"
        sdir = data / "sessions" / sid
        sdir.mkdir(parents=True, exist_ok=False)
        meta = {"session_id": sid, "revision": revision, "seed": seed, "repeats": a.repeats,
                "configs": [c for c in CONFIGS if c["name"] in a.configs], "dev": a.dev,
                "warmup_s": a.warmup_s, "duration_s": a.duration_s, "gap_s": a.gap_s,
                "created": _now(), "plan": plan(seed, a.repeats, a.configs)}
        (sdir / "session.json").write_text(json.dumps(meta, indent=2) + "\n")

    configs = {c["name"]: c for c in meta["configs"]}
    results_path, events = sdir / "results.jsonl", sdir / "events.jsonl"
    results = ([json.loads(ln) for ln in results_path.read_text().splitlines()]
               if results_path.exists() else [])
    todo = pending(meta["plan"], results)
    if a.resume and (sdir / "STOP").exists():
        (sdir / "STOP").unlink()  # resuming means the operator chose to continue
        _append(events, {"t": _now(), "event": "STOP file cleared by --resume"})
    _append(events, {"t": _now(), "event": "resume" if a.resume else "start", "pending": len(todo)})
    stopped = None
    for n, entry in enumerate(todo):
        if (sdir / "STOP").exists():
            stopped = "STOP file"
            break
        current = rev_file.read_text().strip() if rev_file.exists() else None
        if current != meta["revision"]:
            stopped = f"REVISION changed to {current} during the session"
            break
        problems = preflight_problems(**collect_preflight(), dev=meta["dev"])
        if problems:
            stopped = "preflight: " + "; ".join(problems)
            break
        argv = run_case_argv(configs[entry["config"]], entry["repeat"], meta["dev"],
                             meta["warmup_s"], meta["duration_s"])
        started = _now()
        with open(sdir / "session.log", "a") as log:
            log.write(f"\n=== {started} entry {entry['index']}: run_case.py {' '.join(argv)}\n")
            log.flush()
            try:
                p = subprocess.run([sys.executable, str(here.parent / "run_case.py"), *argv],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   timeout=meta["warmup_s"] + meta["duration_s"] + 3600)
                out, code = p.stdout, p.returncode
            except subprocess.TimeoutExpired as e:
                out, code = (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout"
            log.write(out)
        rid, status = parse_run_case_output(out)
        result = {**entry, "run_id": rid, "status": status, "exit": code,
                  "started": started, "ended": _now()}
        results.append(result)
        _append(results_path, result)
        print(f"[{len(results)}] {entry['config']} r{entry['repeat']}: {rid} {status}", flush=True)
        if too_many_failures(results):
            stopped = "two failed runs in a row"
            break
        if n < len(todo) - 1:
            time.sleep(meta["gap_s"])
    left = len(pending(meta["plan"], results))
    _append(events, {"t": _now(), "event": "stop" if stopped else "end", "reason": stopped,
                     "pending": left})
    print(f"{meta['session_id']}: {'stopped (' + stopped + ')' if stopped else 'finished'}; "
          f"{left} of {len(meta['plan'])} entries not complete")
    return 0 if left == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
