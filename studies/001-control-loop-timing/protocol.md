# Study 001 — Protocol
Status: FROZEN 2026-11-27 (content of v0.7, approved by the author before any formal run). After the freeze, change nothing silently: log every amendment in NOTES.md with date, reason and whether data had already been seen.

v0.7 changes: verdict rules (§5), including the author's definition of "the built-in diagnostics warn"; session procedure (blocked shuffle, preflight, 60 s gap between runs, stop and resume rules); automatic updates paused and kernel packages held for the formal session; every systemd timer's last trigger is recorded, and a run in which one fired inside the measured window is flagged, kept and reported. §4's statistics line corrected to match v0.6 (only `/diagnostics` is bagged; the full statistics are captured once at the end). Hypotheses and thresholds unchanged.

v0.6 changes: O1 compares V1-only measures, because release lag needs V2 and cannot be computed with V2 off. Default-policy runs lower the node's rtprio limit to 0, so they cannot silently become FIFO runs once E03's limit is granted. Runs are executed by `harness/run_case.py`. Hypotheses and thresholds unchanged.

v0.5 changes: the grid is reconstructed from `softexpires` (the requested wake time), never from `expires` (which adds the timer slack); only `hrtimer_start` events with `function=hrtimer_wakeup` count as the loop's sleep. Decided after a 30-second traced development run (NOTES.md, P4 entry); hypotheses and thresholds unchanged.

v0.4 changes: displaced timer expiries get no release value instead of failing the run; the origin estimate ignores them; percentiles are observed values (empirical inverse CDF). Decided while writing the analysis code; no data had been collected.

v0.3 changes: r[k] is now reconstructed as a grid from kernel timer expiries, because the loop's sleep reaches the kernel as a relative sleep (NOTES.md, 2026-11-27). No data had been collected.

v0.2 changes: added the test-machine findings (hybrid CPU, deep idle states), per-cycle CPU and idle-state records, and H1/H2 rewritten so that idle-exit cost and timer slack can be told apart.

## 1. Definitions
Contract: period T = 1 ms; deadline d[k] = r[k] + T. This is our experimental contract, not a claim about ros2_control's internal semantics.

| Symbol | Event | Source (primary / fallback) |
|---|---|---|
| r[k] | Scheduled release: the loop's target wake time for cycle k | Grid reconstructed from V2 `hrtimer_start` soft expiries (below) / none (not inferred) |
| w[k] | Wakeup: thread made runnable | V2 `sched_wakeup` |
| s[k] | Start: thread begins running | V2 `sched_switch` (switch in) / V1 read-entry proxy |
| f[k] | Completion | V1 write-exit |
| — | Stage boundaries | V1 read entry/exit, write entry/exit |
| c[k] | CPU that ran cycle k, and its type (performance / efficiency / low-power efficiency) | V2 `sched_switch` CPU / V1 CPU number at read entry; core type from the manifest |
| i[k] | Deepest idle state the waking CPU was in just before w[k] | V2 `power:cpu_idle` |

| Metric | Formula | Notes |
|---|---|---|
| Release lag | s − r | Split into wakeup latency (w − r) and scheduling delay (s − w) |
| Start interval | s[k] − s[k−1] | Available from V1 alone |
| Response time | f − r | Requires V2 |
| Execution time | f − s | From V1 alone, using the start proxy |
| Read / update / write | read exit − read entry; write entry − read exit; write exit − write entry | "Update" includes controller-manager bookkeeping between read and write |
| Deadline miss | f > d | Late completion of a cycle that ran |
| Dropped releases | round((r[k+1] − r[k]) / T) − 1 when r[k+1] − r[k] > 1.5T | Counted separately from misses. Without V2, the estimate from start intervals is labeled as an estimate |

**Reconstructing the release grid.** The controller manager's targets lie on a grid r0 + n·T with integer n, because overrun handling skips whole periods. The kernel does not see these targets. The C++ library issues each sleep as a *relative* `clock_nanosleep`, so each timer expiry e[k] equals the target plus a gap g[k] ≥ 0: the time between the library reading the clock and the kernel arming the timer. Here e[k] is the event's `softexpires`. The kernel may fire the timer anywhere up to `expires` = `softexpires` + timer slack, so that lateness belongs to the measured wakeup latency, not to the release. Only events with `function=hrtimer_wakeup` are the loop's sleeps; the thread also arms other kernel timers (seen: `dl_task_timer`), which are excluded.
- Assign n[k] = round((e[k] − e[0]) / T).
- Estimate r0 in two passes. First take the median of e[k] − n[k]·T. Then take the 0.1th percentile of only those values within T/4 of the median, so displaced expiries cannot pull the origin. Then r[k] = r0 + n[k]·T.
- This assumes the smallest conversion gaps are close to zero. A gap that was the same constant on every cycle could not be separated from r0; the reported gap distribution makes the assumption checkable.
- Report the distribution of g[k] = e[k] − r[k] per run as the conversion cost.
- An expiry more than T/4 from its grid point is *displaced*: the thread was delayed between reading the clock and arming the timer. Displaced cycles get no release value. They are counted as missing per run, never guessed.
- A run's reconstruction fails if two expiries map to the same grid point. Report the failure; don't patch it.
- A displacement larger than T/2 rounds to the wrong grid point and cannot be detected from expiries alone. P4 cross-check: replay the controller manager's overrun rule (PLAN.md, public-source fact 2) from measured completion times, and compare the grid indices it predicts with the reconstructed ones.
- Verify in P4 that the timer expiries are on the monotonic base. (Development run: yes. The kernel maps relative `CLOCK_REALTIME` sleeps to the monotonic base, and the reconstructed grid lines up with the probe's steady-clock timestamps.)

Clock domain: V1 uses `std::chrono::steady_clock` (CLOCK_MONOTONIC); V2 uses the ftrace `mono` clock. Verify in P4 that the two agree (median offset reported). V3 reports its own summaries; compare them as reported, without re-deriving.

Mock timestamps say nothing about physical sensor acquisition or actuator application. Feedback age is out of scope (Study 003).

## 2. Hypotheses
Recorded before any data. Each one is reported as supported, not supported or inconclusive. The numeric thresholds are the author's advance predictions; review them before freezing.

Background, test-machine facts recorded 2026-11-27 (independently observed on Ubuntu 22.04, and re-checked after the upgrade to 24.04.5 with kernel 7.0.0-44-generic, preemption mode "lazy"):
- The user's rtprio limit is 0; the shell's timer slack is 50,000 ns.
- The CPU idle states, with the exit latencies the kernel reports: POLL 0 µs, C1E 1 µs, C6 140 µs, C10 310 µs.
- Two different mechanisms can make a wakeup late on an idle machine:
  - **Timer slack** applies only to non-real-time threads.
  - **Idle-state exit** applies to every thread.
- These must be separated, not lumped together.

**H1 — The default user gets the default scheduler, and two separate costs delay its wakeups.**
- H1a. Without granted privileges, the `SCHED_FIFO` attempt fails and the loop thread runs under `SCHED_OTHER`.
  - Prediction: warning logged; `chrt -p <tid>` shows `SCHED_OTHER`.
  - Not supported if: any other policy is observed.
- H1b. Timer slack. Granting `SCHED_FIFO` removes timer slack, so median wakeup latency (w − r) at idle drops when real-time priority is granted.
  - Prediction: median(E01) − median(E03a) is between 20 and 60 µs.
  - Not supported if: the difference is outside that range.
- H1c. Idle-state exit. At idle, under either policy, wakeups preceded by a deep idle state (C6 or deeper) are later than wakeups preceded by a shallow one (C1E or shallower).
  - Prediction: the difference in median w − r is at least 50 µs, in both E01 and E03a.
  - Not supported if: the difference is below 20 µs.
  - Inconclusive if: fewer than 1% of cycles are preceded by either class.

**H2 — Under load, the median improves while the tail gets worse.** For the default scheduler, load has two opposite effects. It keeps CPUs out of deep idle states, which shortens wakeups. It also makes the loop compete for CPU time, which delays the start after wakeup.
- Prediction:
  - median wakeup latency (w − r) in E02 is lower than in E01
  - p99.9 scheduling delay (s − w) in E02 is at least 10× that in E01
  - mean start interval in E02 is within 1% of T
  - built-in periodicity mean error stays below the 5 Hz warning threshold in at least 4 of 5 runs, while at least one deadline miss occurs per run
- Not supported if:
  - the E02 median wakeup latency is not lower, or
  - the tail grows by less than 10×, or
  - the built-in diagnostics warn whenever misses occur

**H3 — Granted real-time priority removes most load sensitivity on a stock kernel.**
- Prediction: E03b p99.9 release lag ≤ 2× E03a's. No prediction for the maximum (stock kernel; PREEMPT_RT is out of scope).
- Not supported if: E03b p99.9 > 2× E03a's.

**H4 — A delay near the period causes occasional misses that the built-in summary hides. A delay above the period halves the rate, visibly.**
- Prediction (900 µs): occasional misses and dropped releases, with built-in periodicity mean error below 5 Hz.
- Prediction (1500 µs, positive control): every cycle overruns, every other release is dropped, the effective rate settles at 500 Hz, and the built-in diagnostics report an error.
- Prediction (500 µs): no misses beyond the E01 baseline rate.
- Not supported if: 900 µs misses are flagged by the built-in diagnostics, or 1500 µs does not settle at 500 Hz.

**Descriptive, with no prediction:** the share of cycles run on each core type, and how often the loop thread migrates between CPUs, per case. Results are also broken down by core type wherever the sample is large enough. A single cycle that migrates mid-run is attributed to the CPU it started on. Because the E00 development run suggested that a busy-wait shifts the loop onto performance cores, E04 results are always reported together with the core-type mix for each delay value.

**Instrument checks (not hypotheses; they must pass before results are interpreted):**
- E00 synthetic: analysis reproduces known answers exactly.
- E00 300 µs: read stage median within 10 µs of 300 µs in V1, and visible in V3 read execution time. The busy-wait's duration depends on core type only through clock reads; report it by core type.
- V1/V2 agreement: start-proxy minus kernel start, median and p99 reported; V1 and V2 CPU numbers agree on at least 99.9% of cycles.
- O1 overhead: O1 runs (E01 conditions, V2 off) are compared with E01 runs (V2 on) on V1-only measures: p99 and p99.9 of the start-interval deviation |s[k] − s[k−1] − T| (V1 start proxy), and of execution time. If V2 changes any of these p99 values by more than 10%, say so next to every V2 result. A constant extra delay added to every wakeup would cancel in start intervals and cannot be seen without V2; the article states this limit.
- Probe cost: read/write time with zero delay reported.
- Ring-buffer overflows: counted; any run with overflow is reported, and excluded only by a rule stated here before the freeze.

## 3. Fixed conditions
Recorded by `manifest.py` for every run:
- **Run:** date; git commit (`REVISION`, which must not be `-dirty` for formal runs); SHA-256 of every output file.
- **Platform and OS:** platform, CPU model and logical CPU count; RAM; kernel (`uname -a`), command line and preemption mode (kernel log line `Dynamic Preempt:`); Ubuntu release and upgrade history; ROS and package versions (`dpkg -l 'ros-jazzy-*'`); compiler version.
- **CPU topology:** core types (`/sys/devices/cpu_core/cpus`, `/sys/devices/cpu_atom/cpus`), maximum frequency per CPU.
- **Power state:** CPU frequency driver and governor; energy-performance preference; power profile (`powerprofilesctl get`); idle-state table with exit latencies and the cpuidle governor; AC status and battery state; lid position.
- **Loop thread:** timer slack, scheduler policy and priority (from `chrt -p`), rtprio limit, memory-lock status.
- **Load:** `stress-ng` version and command.
- **Machine condition:** CPU temperatures at start and end; running-process snapshot; logged-in sessions.
- **Scheduled work:** last trigger (monotonic clock) of every systemd timer, state of the updater timers, snap refresh schedule.

Same conditions for every run:
- No other user applications.
- On AC power.
- Same power profile and lid position.
- Power-management defaults left unchanged and recorded (tuning them is out of scope).
- No automatic updates during the formal session: the timers `apt-daily`, `apt-daily-upgrade`, `update-notifier-download` and `fwupd-refresh` are disabled, snap refreshes are held, and the kernel packages are held with `apt-mark hold`. All restored after P5. Other maintenance timers (log rotation, man-db, fstrim and the like) are left unchanged. A run in which any timer fired inside its measured window is flagged in `run.json` (`timers_fired_in_window`), kept, and listed in the results. Decided 2026-11-27.
- Login mode: SSH only, with no desktop session logged in; the graphical login screen may stay running. Decided 2026-11-27. The article states this in its reproduction notes and limitations, because a logged-in desktop is a different condition.

## 4. Procedure
- **Duration:** 30 s warmup (discarded) + 10 min measured, about 600,000 cycles.
- **Repeats:** 5 per configuration. Runs interleaved in a shuffled order with a recorded seed, so drift over the session does not line up with one configuration: a blocked shuffle, where block b runs every configuration once (as repeat b) in its own random order. Nine configurations (E00 300 µs, E01, E02, E03a, E03b, E04 at 500, 900 and 1500 µs, O1) × 5 = 45 runs, all traced except O1.
- **Session:** `harness/session.py`, started with `harness/start-session.sh` in a detached tmux session on the test machine. A fixed 60 s gap separates runs, so one run's heat and leftover activity do not run straight into the next warmup. Before every run a preflight checks AC power, no desktop or local console session, updater timers inactive, snap refreshes held, no package manager running, and an unchanged `REVISION`. A failed preflight stops the session; a failed run is recorded and the session continues; two failed runs in a row stop it. A stopped session is resumed on the same commit, rerunning every entry whose latest attempt is not complete. Every attempt, failed or not, stays in `results.jsonl` and is reported.
- **Load (E02, E03b):** `stress-ng --cpu <logical CPU count> --cpu-method matrixprod --timeout <run length>` at default nice level, started before the warmup. Exact command and version recorded.
- **Default policy (E01, E02, E04, O1):** the node is launched with its rtprio limit lowered to 0, because `ros2_control_node` requests `SCHED_FIFO` by itself whenever the limit allows it.
- **Granting `SCHED_FIFO` (E03):** an rtprio limit for the user, set in `/etc/security/limits.d/`. Every run compares the policy the probe reports with the case, and stops if they differ. Verified per run with `chrt -p` on the loop thread ID (the probe plugin captures its thread ID inside the first `read()` and reports it in `probe-info.txt`; it never logs from the loop thread). Never assume the policy from configuration or logs.
- **Delay (E00, E04):** busy-wait on `steady_clock` inside `read()` (simulation only). Busy-wait rather than sleep, so the delay does not itself depend on the scheduler.
- **Command input:** `forward_command_controller` driven by a constant command published at low rate. The command path is not measured. `joint_state_broadcaster` runs as the second, fixed controller.
- **Built-in statistics:** record `/diagnostics` (about 1 Hz) with `ros2 bag` for the whole run, and capture `/controller_manager/statistics/full` once at the end of the measured window (it is cumulative since activation). Recording the full topic, published every cycle, would add a competing process.
- **Kernel trace (V2):** `trace-cmd record -C mono` with these events:
  - `hrtimer_start`, `sched_wakeup` and `sched_switch`, filtered to the loop thread ID
  - `power:cpu_idle` on all CPUs
  - Started through `harness/s001-trace`, a fixed-argument wrapper installed root-owned as `/usr/local/sbin/s001-trace` and allowed by a single passwordless sudoers rule. Plain `trace-cmd` is not allowed through sudo, because it can run any command as root. The wrapper's sha256 (`s001-trace version`) is recorded with every run.

  Requires root; the ROS processes run as the ordinary user.
- **Launch:** each run is one call of `harness/run_case.py`, started from the control station with `harness/remote.sh` in a detached session on the test machine; the control station then disconnects until the run ends. The script stops the ROS 2 daemon, records start and end manifests, discards the warmup by recording the monotonic start and end of the measured window, and writes `run.json` and `SHA256SUMS`. A run that cannot meet its conditions stops with the reason recorded; it never continues under different conditions.

## 5. Analysis
- Per run: mean, p50, p99, p99.9, max, miss count, dropped-release count, missing count, for each metric. Percentiles use the empirical inverse CDF, so every reported percentile is a value that was actually observed.
- Across runs: median of the per-run statistics plus the min–max range over the 5 runs. Do not pool cycles across runs for percentiles.
- Plots:
  - a log-scale CCDF per configuration (one line per run)
  - wakeup latency split by preceding idle state (H1c)
  - a timeline of one overrun episode in E04 900 µs
  - a table comparing V3's summary with the measured distribution for each case
- A maximum from a finite run is an observation, never a bound.

**Verdict rules.** These operational definitions are fixed before the freeze and coded in `analysis/src/study001_analysis/hypotheses.py`. An *across-run value* is the median over usable runs of a per-run statistic. "All but at most one run" stands in for "4 of 5" when fewer than 5 runs are usable.
- **"The built-in diagnostics warn" / "flagged":** the `controller_manager: Controller Manager Activity` status reaches WARN or ERROR in at least one `/diagnostics` message inside the measured window. **"Report an error":** it reaches ERROR. Decided by the author on 2026-11-27, after one loaded development message was seen (NOTES.md).
- **"Built-in periodicity mean error":** |`periodicity.average` − `update_rate`| in that status. **"Below 5 Hz":** below 5 Hz in every message inside the window.
- **H1a:** supported if the probe reports `SCHED_OTHER` in every default-policy run (E00, E01, E02, E04, O1); not supported otherwise. The FIFO warning in the launch log is reported per run.
- **H1b:** the across-run median wakeup latency of E01 minus that of E03a.
- **H1c:** per case, the across-run median wakeup latency after deep idle minus that after shallow idle, with shares as across-run values.
  - Supported: at least 50 µs in both E01 and E03a.
  - Not supported: below 20 µs in either.
  - Otherwise inconclusive: a share below 1% in either case, or a difference between 20 and 50 µs.
- **H2:** a falsifier decides first; otherwise all predictions must hold for supported, else inconclusive.
  - Across-run medians: median wakeup latency, and p99.9 scheduling delay.
  - Mean start interval within 1% of T in every E02 run.
  - Mean error below 5 Hz in all but at most one E02 run, and at least one miss in every E02 run.
  - The falsifier "the built-in diagnostics warn whenever misses occur" holds if at least one E02 run has a miss and every such run is flagged.
- **H3:** across-run p99.9 release lag of E03b against E03a.
- **H4:**
  - 900 µs. "Occasional misses and dropped releases": at least one of each in every run, with misses in fewer than 1% of cycles. Mean error below 5 Hz in every run.
  - 1500 µs. "Every cycle overruns": misses equal the cycles with known status, in every run. "Every other release is dropped": dropped releases within 1% of the cycle count. "Settles at 500 Hz": V1 mean start interval within 1% of 2T, in every run. "Report an error": in every run.
  - 500 µs. "No misses beyond the E01 baseline": every run's miss count is at most the largest per-run miss count in E01.
  - Not supported if any 900 µs run with misses is flagged, or any 1500 µs run does not settle at 500 Hz. Supported if every prediction holds and no falsifier; otherwise inconclusive.
- **Instrument checks:**
  - E00: V1 read p50 within 10 µs of 300 µs in every E00 run, and V3's read execution-time average within 10 µs of 300 µs ("visible in V3").
  - CPU agreement at least 99.9% in every traced run.
  - O1: |E01 − O1| / O1 of the across-run p99 values of interval deviation and execution time; above 10% is flagged (p99.9 reported alongside).
- Missing or unparseable data: report the count per run; never interpolate timestamps.

## 6. Evidence labels
Every figure and number in the article carries one label: public source (URL, version, date) / independently measured (this protocol, run IDs) / illustrative / hypothesis.
