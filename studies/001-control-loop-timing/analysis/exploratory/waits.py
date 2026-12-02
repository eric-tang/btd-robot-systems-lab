"""EXPLORATORY (not unit-tested): long waits of the loop thread in formal traces, per run (RESULTS.md, "The idle real-time loop").

    python waits.py <analysis runs dir> <raw runs dir> [run-name-prefix ...]

Two independent counts of waits from wakeup to switch-in above 500 us:
  - from the stored per-cycle arrays (<analysis>/<run>.npz, scheduling_delay);
  - from the raw trace (<raw>/<run>/trace-report.txt.gz), matching the loop by thread id, with the
    task that was switched out for it.
An episode is a group of such waits whose cycles lie within EPISODE_GAP_CYCLES of each other.
Also prints misses and dropped releases from <run>.json.
"""
import gzip
import json
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np

THRESHOLD_NS = 500e3
EPISODE_GAP_CYCLES = 20
_LINE = re.compile(r"^\s*(.+?)-(\d+)\s+\[(\d+)\]\s+(\d+\.\d+):\s+(\w+):\s*(.*)$")


def episodes(idx, gap=EPISODE_GAP_CYCLES):
    return int(np.sum(np.diff(idx) > gap) + 1) if len(idx) else 0


def trace_waits(run_dir):
    info = (run_dir / "probe-info.txt").read_text().splitlines()
    tid = int(next(l for l in info if l.startswith("loop_tid=")).split("=", 1)[1])
    pending, out = None, []
    with gzip.open(run_dir / "trace-report.txt.gz", "rt", errors="replace") as f:
        for line in f:
            m = _LINE.match(line)
            if not m:
                continue
            _, _, cpu, ts, ev, rest = m.groups()
            if ev == "sched_wakeup" and rest.split(" [", 1)[0].endswith(f":{tid}"):
                pending = float(ts)
            elif ev == "sched_switch" and pending is not None and "==> " in rest:
                nxt = rest.split("==> ", 1)[1].split(" [", 1)[0]
                if nxt.endswith(f":{tid}"):
                    wait = (float(ts) - pending) * 1e9
                    if wait > THRESHOLD_NS:
                        prev = rest.split(" [", 1)[0].rsplit(":", 1)[0]
                        out.append((wait, int(cpu), re.sub(r"/\d+:\d+$", "", prev)))
                    pending = None
    return out


def main(analysis, raw, prefixes):
    for npz in sorted(Path(analysis).glob("*.npz")):
        name = npz.stem
        if prefixes and not name.startswith(tuple(prefixes)):
            continue
        sd = np.load(npz)["scheduling_delay"]
        idx = np.where(sd > THRESHOLD_NS)[0]
        c = json.loads(npz.with_suffix(".json").read_text())["counts"]
        row = (f"{name[:12]:12} arrays: {len(idx):5} waits {episodes(idx):5} episodes "
               f"worst {np.nanmax(sd) / 1e6:5.2f} ms | misses {c['misses']} (unknown {c['miss_unknown']}) "
               f"dropped {c['dropped_releases']}")
        rd = Path(raw) / name
        if (rd / "trace-report.txt.gz").exists() and len(idx) < 1000:
            tw = trace_waits(rd)
            row += (f" | trace: {len(tw)} waits, worst {max((w for w, _, _ in tw), default=0) / 1e6:.2f} ms, "
                    f"switched out: {dict(Counter(p for _, _, p in tw))}")
        print(row)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
