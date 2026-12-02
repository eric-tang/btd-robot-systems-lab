#!/usr/bin/env python3
"""Run one Study 001 measurement on the test machine (protocol.md §3 and §4).

Runs on the test machine as the ordinary user, standard library only. Start it from the
control station in a detached session (harness/remote.sh + tmux), then disconnect.

    python3 run_case.py --case e02 --repeat 3 --load [--policy fifo] [--delay-us 900]
                        [--trace [--trace-profile formal|explore|graph]] [--warmup-s 30]
                        [--duration-s 600] [--dev]

Output: $LAB_DATA_DIR/runs/<run id>/ with the probe files, a ros2 bag of /diagnostics, a final
snapshot of the built-in statistics,
start and end manifests, the kernel trace (if --trace), run.json and SHA256SUMS. A run that
cannot meet its conditions stops and says why; it never continues under different conditions.
"""
import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manifest  # noqa: E402

SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
TRACE_WRAPPER = "/usr/local/sbin/s001-trace"
# Exploratory recordings (EVIDENCE.md, section 6): system-wide events, and a function graph of
# the connector polling work. Never used by formal runs.
TRACE_WRAPPERS = {"formal": TRACE_WRAPPER, "explore": "/usr/local/sbin/s001-trace-x",
                  "graph": "/usr/local/sbin/s001-trace-g"}
TRACE_MAX_S_BY_PROFILE = {"formal": 1800, "explore": 900, "graph": 900}  # the wrappers' own limits
TRACE_DIR = Path("/var/lib/s001-trace")
LOAD_MARGIN_S = 60
# /diagnostics (about 1 Hz) is recorded for the whole run. The full statistics topic is published
# every cycle; recording it would add a competing process, so it is captured once at the end
# (the statistics are cumulative since activation).
BAG_TOPICS = ["/diagnostics"]
STATS_TOPIC = "/controller_manager/statistics/full"
STATS_TYPE = "pal_statistics_msgs/msg/Statistics"
SNAPSHOT_ATTEMPTS = 3
EXPECTED_POLICY = {"default": "SCHED_OTHER", "fifo": "SCHED_FIFO"}
FIFO_MIN_RTPRIO = 50  # ros2_control_node requests priority 50


class RunRefused(Exception):
    """The run cannot meet its stated conditions."""


# ---------- decisions (unit-tested) ----------

def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--case", required=True)
    ap.add_argument("--repeat", type=int, required=True)
    ap.add_argument("--policy", choices=sorted(EXPECTED_POLICY), default="default")
    ap.add_argument("--load", action="store_true")
    ap.add_argument("--delay-us", type=int, default=0)
    ap.add_argument("--delay-stage", choices=["read", "write"], default="read")
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--trace-profile", choices=sorted(TRACE_WRAPPERS), default="formal",
                    help="explore/graph: exploratory traces, development runs only")
    ap.add_argument("--warmup-s", type=int, default=30)
    ap.add_argument("--duration-s", type=int, default=600)
    ap.add_argument("--dev", action="store_true", help="development run: dirty tree allowed")
    c = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9]{1,16}", c.case):
        ap.error("case must be short lowercase letters/digits, e.g. e03a")
    if c.repeat < 1 or c.delay_us < 0 or c.warmup_s < 0 or c.duration_s < 1:
        ap.error("repeat >= 1, delay-us >= 0, warmup-s >= 0, duration-s >= 1")
    if c.trace_profile != "formal" and not (c.trace and c.dev):
        ap.error("exploratory trace profiles need --trace and --dev (never a formal run)")
    limit = TRACE_MAX_S_BY_PROFILE[c.trace_profile]
    if c.trace and c.duration_s > limit:
        ap.error(f"traced runs are limited to {limit} s by the trace wrapper")
    return c


def check_revision(text, dev):
    if not text:
        raise RunRefused("no REVISION file: sync the tree with harness/sync.sh first")
    if text.endswith("-dirty") and not dev:
        raise RunRefused(f"REVISION {text} is dirty; formal runs need a clean commit (or --dev)")


def run_id(cfg, stamp):
    return f"{'dev-' if cfg.dev else ''}{cfg.case}-r{cfg.repeat}-{stamp}"


def stress_cmd(ncpu, seconds):
    return ["stress-ng", "--cpu", str(ncpu), "--cpu-method", "matrixprod",
            "--timeout", f"{seconds + LOAD_MARGIN_S}s"]


def launch_cmd(out, delay_us, delay_stage):
    return ["ros2", "launch", "study001_bringup", "bringup.launch.py", "hardware:=probe",
            f"output_dir:={out}", f"delay_us:={delay_us}", f"delay_stage:={delay_stage}"]


def trace_wrapper(cfg):
    return TRACE_WRAPPERS[cfg.trace_profile]


def trace_cmd(name, tid, seconds, wrapper=TRACE_WRAPPER):
    return ["sudo", "-n", wrapper, "record", name, str(tid), str(seconds)]


def bag_cmd(out):
    return ["ros2", "bag", "record", "-o", str(Path(out) / "v3-bag"), *BAG_TOPICS]


def export_diagnostics_cmd(out):
    return [sys.executable, str(Path(__file__).resolve().parent / "export_diagnostics.py"),
            str(Path(out) / "v3-bag"), str(Path(out) / "v3-diagnostics.jsonl")]


def stats_snapshot_cmd():
    # The type is named so no type discovery is needed: under full CPU load, discovery within
    # the default spin time failed in a development run.
    return ["ros2", "topic", "echo", "--once", "--full-length", "--no-daemon", "--spin-time", "10",
            STATS_TOPIC, STATS_TYPE]


def snapshot_ok(text):
    """The snapshot holds the controller manager's statistics, not an error message."""
    return text.startswith("header:") and "/periodicity/sample_count" in text


def rtprio_limit_for(policy, current):
    """RLIMIT_RTPRIO to apply to the node, or None to leave it.

    ros2_control_node asks for SCHED_FIFO by itself, so a default-policy run must not have
    an rtprio limit, or it would silently become a FIFO run.
    """
    if policy == "default":
        return (0, 0)
    if current[0] < FIFO_MIN_RTPRIO:
        raise RunRefused(f"fifo needs an rtprio limit >= {FIFO_MIN_RTPRIO}; it is {current[0]}")
    return None


def check_policy(policy, info):
    got = info.get("loop_policy")
    if got != EXPECTED_POLICY[policy]:
        raise RunRefused(f"case needs {EXPECTED_POLICY[policy]} but the probe reports loop policy {got}")


def read_info(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k] = v
    return out


def wait_for_probe(path, timeout_s, poll_s=0.2):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if Path(path).exists():
            info = read_info(path)
            if "loop_tid" in info:
                return info
        time.sleep(poll_s)
    raise RunRefused(f"the probe did not report the loop thread within {timeout_s} s ({path})")


def checksums(root):
    root = Path(root)
    lines = []
    for p in sorted(q for q in root.rglob("*") if q.is_file() and q.name != "SHA256SUMS"):
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {p.relative_to(root).as_posix()}")
    return "\n".join(lines) + "\n"


# ---------- orchestration (exercised by development runs on the test machine) ----------

def _stop(proc, sig=signal.SIGINT, wait_s=20):
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, sig)
        proc.wait(timeout=wait_s)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except ProcessLookupError:
        pass


def _start(cmd, log, rtprio=None):
    def pre():
        if rtprio is not None:
            resource.setrlimit(resource.RLIMIT_RTPRIO, rtprio)
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                            preexec_fn=pre)


def main(argv=None):
    cfg = parse_args(sys.argv[1:] if argv is None else argv)
    here = Path(__file__).resolve()
    repo = here.parents[3]
    rev_file = repo / "REVISION"
    revision = rev_file.read_text().strip() if rev_file.exists() else None
    check_revision(revision, cfg.dev)
    rid = run_id(cfg, datetime.datetime.now().strftime("%Y%m%dT%H%M%S"))
    data = Path(os.environ.get("LAB_DATA_DIR", "lab-data"))
    if not data.is_absolute():
        data = Path.home() / data
    out = data / "runs" / rid
    out.mkdir(parents=True, exist_ok=False)
    run = {"run_id": rid, "revision": revision, "config": vars(cfg), "status": "started"}
    stress = node = bag = None
    logs = []

    def log(name):
        f = open(out / name, "w")
        logs.append(f)
        return f

    try:
        subprocess.run(["ros2", "daemon", "stop"], capture_output=True, timeout=30)
        rtprio = rtprio_limit_for(cfg.policy, resource.getrlimit(resource.RLIMIT_RTPRIO))
        if cfg.load:
            cmd = stress_cmd(os.cpu_count(), cfg.warmup_s + cfg.duration_s)
            run["load_command"] = cmd
            stress = _start(cmd, log("load.log"))
        node = _start(launch_cmd(out, cfg.delay_us, cfg.delay_stage), log("launch.log"), rtprio)
        info = wait_for_probe(out / "probe-info.txt", timeout_s=60)
        t_ready = time.monotonic()
        check_policy(cfg.policy, info)
        tid = int(info["loop_tid"])
        run["loop_tid"] = tid
        subprocess.run([sys.executable, str(here.parent / "manifest.py"), "--out",
                        str(out / "manifest-start.json"), "--loop-tid", str(tid), "--repo", str(repo)],
                       capture_output=True, timeout=120, check=True)
        bag = _start(bag_cmd(out), log("bag.log"))
        time.sleep(max(0.0, cfg.warmup_s - (time.monotonic() - t_ready)))
        run["measure_start_mono_ns"] = time.monotonic_ns()
        run["measure_start_real_ns"] = time.time_ns()  # the bag stamps messages in wall-clock time
        if cfg.trace:
            with log("trace-record.log") as tl:
                r = subprocess.run(trace_cmd(rid, tid, cfg.duration_s, trace_wrapper(cfg)), stdout=tl,
                                   stderr=subprocess.STDOUT, timeout=cfg.duration_s + 120)
            if r.returncode != 0:
                raise RunRefused(f"trace recording failed (exit {r.returncode}); see trace-record.log")
        else:
            time.sleep(cfg.duration_s)
        run["measure_end_mono_ns"] = time.monotonic_ns()
        run["measure_end_real_ns"] = time.time_ns()
        if node.poll() is not None:
            raise RunRefused(f"ros2_control_node exited during the run (code {node.returncode})")
        for attempt in range(1, SNAPSHOT_ATTEMPTS + 1):
            snap = subprocess.run(stats_snapshot_cmd(), capture_output=True, text=True, timeout=60)
            (out / "v3-stats-end.yaml").write_text(snap.stdout)
            if snapshot_ok(snap.stdout):
                break
            with log(f"v3-stats-attempt{attempt}.log") as sl:
                sl.write(snap.stdout + snap.stderr)
        else:
            raise RunRefused(f"no statistics snapshot after {SNAPSHOT_ATTEMPTS} attempts")
        run["v3_snapshot_attempts"] = attempt
        run["status"] = "complete"
    except RunRefused as e:
        run["status"] = "refused"
        run["reason"] = str(e)
    except Exception as e:  # recorded, never hidden
        run["status"] = "error"
        run["reason"] = f"{type(e).__name__}: {e}"
    finally:
        _stop(bag)
        _stop(node)
        _stop(stress, signal.SIGTERM)
        for f in logs:
            f.close()
    tid = run.get("loop_tid")
    subprocess.run([sys.executable, str(here.parent / "manifest.py"), "--out",
                    str(out / "manifest-end.json"), "--repo", str(repo)],
                   capture_output=True, timeout=120)
    if "measure_end_mono_ns" in run:
        try:
            end = json.loads((out / "manifest-end.json").read_text())
            run["timers_fired_in_window"] = manifest.timers_fired_between(
                end["scheduled"]["timer_last_trigger_mono_us"],
                run["measure_start_mono_ns"], run["measure_end_mono_ns"])
        except Exception as e:  # recorded, never hidden
            run["timers_fired_in_window"] = f"unavailable: {type(e).__name__}: {e}"
    if (out / "v3-bag").exists():
        exp = subprocess.run(export_diagnostics_cmd(out), capture_output=True, text=True, timeout=300)
        run["v3_diagnostics_export"] = (exp.stdout.strip() if exp.returncode == 0
                                        else f"failed (exit {exp.returncode}): {exp.stderr.strip()[-300:]}")
    if cfg.trace and (TRACE_DIR / f"{rid}.dat").exists():
        shutil.copyfile(TRACE_DIR / f"{rid}.dat", out / "trace.dat")
        rep = subprocess.run(["trace-cmd", "report", "-t", str(out / "trace.dat")],
                             capture_output=True, timeout=1800)
        with gzip.open(out / "trace-report.txt.gz", "wb") as g:
            g.write(rep.stdout)
        ver = subprocess.run(["sudo", "-n", trace_wrapper(cfg), "version"], capture_output=True, text=True)
        run["trace_wrapper"] = ver.stdout.strip()
        run["trace_profile"] = cfg.trace_profile
    if tid is not None and (out / "probe-info.txt").exists():
        run["probe_info"] = read_info(out / "probe-info.txt")
    (out / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    (out / "SHA256SUMS").write_text(checksums(out))
    print(f"{rid}: {run['status']}" + (f" ({run['reason']})" if "reason" in run else ""))
    return 0 if run["status"] == "complete" else 1


if __name__ == "__main__":
    sys.exit(main())
