"""EXPLORATORY: cut the published stall excerpt from the function-graph run
(data/excerpts/README.md). Not unit-tested; instead it verifies its own output and refuses to write
anything that fails.

Usage: python exploratory/excerpt.py <run dir traced with s001-trace-g> <stalls-graph.json> <out dir>

Selection (fixed before looking at the excerpt): stalls come in episodes of three waits. Take the
episode whose first wait is the median of all episodes' first waits; ties go to the earliest.

Window: the trace report, every CPU, every line, unfiltered, from 1 ms before the
output_poll_execute work item that contains the episode starts on the loop's CPU to 1 ms after it
ends.

Sanitization: kernel pointer values (0xffff...) are replaced by sequential placeholders
0x0000000000000001, 0x...2, ... in order of first appearance, so the same pointer keeps the same
placeholder and the lines still parse (a non-hex placeholder broke the work-item match). Nothing
else is changed. The script then checks that the host name and login names recorded in the run's
manifest appear nowhere in the output, and stops if one does (without printing it).

Verification: study001_analysis.stalls.attribute, run on the excerpt alone, must find exactly
the selected episode's waits (same wakeup times and wait lengths, same work item).

Writes <out>/<name>.txt.gz (gzip mtime 0, so reruns are byte-identical), <name>-key.txt (a
filtered view, see KEY_FUNCS) and prints the SHA-256 of the source report and of both outputs.
"""
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from study001_analysis.stalls import attribute, parse_line  # noqa: E402

PTR = re.compile(r"0xffff[0-9a-f]{12}")
KEY_FUNCS = {"output_poll_execute", "drm_helper_probe_detect_ctx", "intel_hdmi_detect",
             "intel_display_power_get", "rpm_resume", "pci_pm_runtime_resume",
             "intel_runtime_resume", "intel_display_power_resume", "icl_display_core_init",
             "intel_dmc_load_program", "dmc_load_program"}
ENTRY = re.compile(r"\|\s*(\S+)\(\) \{$")
EXIT = re.compile(r"\|\s*\}$")
GENERIC = {"session", "uid", "user", "seat", "leader", "class", "tty", "idle", "since", "state",
           "active", "online", "manager", "greeter", "lingering", "no", "yes", "sessions",
           "listed", "seat0"}


def select_episode(stalls):
    eps = [stalls[i:i + 3] for i in range(0, len(stalls), 3)]
    if any(len(e) != 3 for e in eps):
        raise SystemExit("stalls do not group into episodes of three")
    firsts = sorted(e[0]["wait_us"] for e in eps)
    median = firsts[(len(firsts) - 1) // 2]
    k = min(i for i, e in enumerate(eps) if e[0]["wait_us"] == median)
    return k, eps[k]


def private_identifiers(run_dir):
    m = json.loads((Path(run_dir) / "manifest-start.json").read_text())
    ids = {m["platform"]["uname"].split()[1]}
    for s in m["condition"]["sessions"]:
        ids |= {t for t in s.split() if t.isalpha() and len(t) >= 3 and t.lower() not in GENERIC}
    return {i.lower() for i in ids}


def main(run_dir, stalls_json, out_dir):
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    stalls = list(json.loads(Path(stalls_json).read_text())["runs"].values())[0]["stalls"]
    k, ep = select_episode(stalls)
    cpu, t_wake = ep[0]["cpu"], ep[0]["t"]
    loop_tid = int(next(l.split("=")[1] for l in (run_dir / "probe-info.txt").read_text().splitlines()
                        if l.startswith("loop_tid=")))

    # Pass 1: the work item around the episode on the loop's CPU.
    start = end = None
    with gzip.open(run_dir / "trace-report.txt.gz", "rt", errors="replace") as f:
        for line in f:
            if "workqueue_execute" not in line:
                continue
            e = parse_line(line)
            if e is None or e.cpu != cpu:
                continue
            if e.event == "workqueue_execute_start" and "output_poll_execute" in e.rest and e.ts < t_wake:
                start, pid = e.ts, e.pid
            elif e.event == "workqueue_execute_end" and start is not None and e.pid == pid and e.ts > t_wake:
                end = e.ts
                break
    if start is None or end is None:
        raise SystemExit("work item around the episode not found")
    lo, hi = start - 1e-3, end + 1e-3

    # Pass 2: the unfiltered slice.
    out, ptrs = [], {}
    with gzip.open(run_dir / "trace-report.txt.gz", "rt", errors="replace") as f:
        for line in f:
            e = parse_line(line)
            if e is None:
                continue
            if e.ts > hi:
                break
            if e.ts >= lo:
                out.append(PTR.sub(lambda m: f"0x{ptrs.setdefault(m.group(0), len(ptrs) + 1):016x}", line))
    text = "".join(out)

    low = text.lower()
    if any(re.search(r"\b" + re.escape(i) + r"\b", low) for i in private_identifiers(run_dir)):
        raise SystemExit("a private identifier from the manifest appears in the excerpt; nothing written")

    found = attribute(out, loop_tid)["stalls"]
    got = [(round(s["t"], 9), round(s["wait_us"], 3), s["work_at_wakeup"]) for s in found]
    want = [(round(s["t"], 9), round(s["wait_us"], 3), s["work_at_wakeup"]) for s in ep]
    if got != want:
        raise SystemExit(f"verification failed: excerpt gives {got}, expected {want}")

    # Filtered view: the loop's wakeups and switches, the work item, and the key frames on its CPU.
    key, stack = [], {}
    for line in out:
        e = parse_line(line)
        if e.cpu != cpu:
            continue
        keep = (e.event in ("workqueue_execute_start", "workqueue_execute_end")
                or (e.event in ("sched_wakeup", "sched_switch") and f":{loop_tid} " in e.rest + " "))
        if e.event.startswith("funcgraph"):
            st = stack.setdefault(e.pid, [])
            m = ENTRY.search(line.rstrip())
            if m:
                st.append(m.group(1))
                keep = m.group(1) in KEY_FUNCS
            elif EXIT.search(line.rstrip()) and st:
                name = st.pop()
                if name in KEY_FUNCS:
                    keep, line = True, line.rstrip() + f"  /* {name} */\n"
        if keep:
            key.append(line)

    name = f"stall-{run_dir.name}-ep{k}"
    out_dir.mkdir(parents=True, exist_ok=True)
    gz = out_dir / f"{name}.txt.gz"
    with open(gz, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as g:
        g.write(text.encode())
    keyf = out_dir / f"{name}-key.txt"
    keyf.write_text("".join(key))

    src_sum = next(l.split()[0] for l in (run_dir / "SHA256SUMS").read_text().splitlines()
                   if l.split()[-1].endswith("trace-report.txt.gz"))
    print(json.dumps({
        "episode": k, "cpu": cpu, "waits_us": [round(s["wait_us"], 1) for s in ep],
        "first_waits_us": sorted(round(e[0]["wait_us"], 1) for e in
                                 [stalls[i:i + 3] for i in range(0, len(stalls), 3)]),
        "work_item": [round(start, 6), round(end, 6)], "window": [round(lo, 6), round(hi, 6)],
        "lines": len(out), "key_lines": len(key),
        "pointers_redacted": len(ptrs),
        "source_report_sha256": src_sum,
        "excerpt_sha256": hashlib.sha256(gz.read_bytes()).hexdigest(),
        "excerpt_text_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "key_sha256": hashlib.sha256(keyf.read_bytes()).hexdigest(),
    }, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
