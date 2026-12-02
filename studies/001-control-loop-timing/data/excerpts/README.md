# One real stall: a sanitized kernel-trace excerpt (exploratory)

**What it supports:** the attribution of the idle real-time stalls to the i915 display driver's
firmware load (RESULTS.md, "The idle real-time loop that misses deadlines"; EVIDENCE.md, section 1,
"The traced chain"). It is the one piece of raw trace data published with Study 001. The rest
of the raw data is not published (data/README.md).

**Label:** exploratory, development data. Not a formal run, and not used for any formal number.

## The files
| File | Content |
|---|---|
| `stall-dev-e03a-r1-20261128T101659-ep3.txt.gz` | 37,988 lines of `trace-cmd report` text, every CPU and every event, unfiltered, 139171.994023–139172.037074 s (monotonic clock), i.e. 43.051 ms. 319,248 bytes compressed. |
| `stall-dev-e03a-r1-20261128T101659-ep3-key.txt` | A filtered view of the same excerpt, 197 lines: on the loop's CPU only, the loop thread's wakeups and switches, the work item's start and end, and the entry and exit of the main frames on the path to the firmware load. Each exit line is annotated `/* function */`. Derived for reading, not evidence on its own. |
| `SHA256SUMS` | Checksums of both files. |

## Where it comes from
- **Run:** `dev-e03a-r1-20261128T101659`, under E03a conditions (idle machine, loop under `SCHED_FIFO` priority 50), 300 s, revision `3c4f130` plus the function-graph wrapper `s001-trace-g` (`sha256=d27a225e…`). The trace had zero overruns and drops.
  - That wrapper records a function graph of `output_poll_execute` only, plus system-wide scheduling, workqueue and IRQ events.
- **Source:** the run's `trace-report.txt.gz`, SHA-256 `aa9aafde478f207ac19d6f7f73473fcc097f73816b008ede377e958028945633` (from the run's private `SHA256SUMS`).
- **Selection, fixed before the excerpt was cut:**
  - The run has 9 stall episodes of three waits each.
  - The excerpt is the episode whose first wait is the median of the nine first waits (3,669.0 µs), ties going to the earliest. That is episode 3, on CPU 4. Episode 0 (3,127 µs) is the only outlier; the others lie between 3,665 and 3,671 µs.
- **Window:** from 1 ms before the `output_poll_execute` work item containing the episode starts, to 1 ms after it ends (41.05 ms of work).
- **Made by:** `analysis/exploratory/excerpt.py`. Reruns produce byte-identical files.

## What was changed (sanitization)
- **Kernel pointer values** (`0xffff…`, 2 distinct values) were replaced by sequential placeholders `0x0000000000000001` and `0x0000000000000002`. The same pointer always gets the same placeholder, so the lines still parse.
- **Nothing else** was changed, removed or reordered.
- **Checked:**
  - the host name and login names recorded in the run's manifest appear nowhere in the excerpt;
  - the task names are kernel threads, the ROS 2 and DDS processes of the test, `python3`, `ros2` and `gmain`;
  - the only interrupt is `i915`.

## What it shows
At each of the three long waits:
1. The loop's timer fires while the kernel worker on its CPU is inside `dmc_load_program()`.
2. The loop is switched in just before that frame returns, i.e. at its `preempt_enable()`.

The waits are 3,669.0, 1,571.4 and 1,673.9 µs. Ordinary cycles in the same excerpt are switched in about 4.5 µs after their wakeup.

The call path, from the full excerpt:

`output_poll_execute → drm_helper_probe_detect_ctx → intel_hdmi_detect → intel_display_power_get → … → rpm_resume → pci_pm_runtime_resume → intel_runtime_resume → intel_display_power_resume → icl_display_core_init → intel_dmc_load_program → dmc_load_program`

**Timings are inflated.** Function-graph tracing slows every traced function. Here the five firmware loads last 4,041, 1,855, 2,046, 438 and 436 µs, and the whole poll 41.05 ms. Un-graphed exploratory runs measured the first three at about 3.1, 1.0 and 1.0 ms (EVIDENCE.md, section 1). Use the excerpt for *what* ran, not for *how long*.

**Scope.** This is one laptop: its GPU, display state (logged out, display off), firmware and kernel. The mechanism may not exist on another machine.

## Checking it yourself
The study's own stall detector, run on the excerpt alone, finds exactly these three waits:
```bash
cd studies/001-control-loop-timing/analysis
python - <<'PY'
import gzip
from study001_analysis.stalls import attribute
lines = gzip.open("../data/excerpts/stall-dev-e03a-r1-20261128T101659-ep3.txt.gz", "rt").readlines()
for s in attribute(lines, loop_tid=61530)["stalls"]:
    print(round(s["t"], 6), round(s["wait_us"], 1), s["running_at_wakeup"], s["work_at_wakeup"])
PY
# 139172.019407 3669.0 kworker/4:1 output_poll_execute
# 139172.023407 1571.4 kworker/4:1 output_poll_execute
# 139172.025406 1673.9 kworker/4:1 output_poll_execute
```
Verify the files with `sha256sum -c SHA256SUMS` in this directory.

License: CC BY 4.0 (`LICENSE-DATA.md` at the repository root).
