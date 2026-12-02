# Study 001 — Results

**The Anatomy of a Millisecond: a 1 kHz ros2_control loop on one stock Ubuntu laptop.**

This is the technical record of the study. The article simplifies the story, but it must not contradict this file. Every number here is traceable to a run ID, a public source or an explicit label.

**Status:** data collection is closed, and this record has been reviewed against the raw data.

**Evidence labels** (protocol §6), used throughout:
- **[M]** independently measured, from the formal session;
- **[X]** exploratory development run, which is not a formal result;
- **[P]** public source;
- **[H]** working explanation, not verified.

| Identifier | Value |
|---|---|
| Formal session | `s20261127T091713`, 2026-11-27 09:17–18:44 (UTC−8), seed 3790712444 |
| Acquisition revision | `796aaa922563c0c3e9c9154845719b9742f62d4d` |
| Analysis revision (verdicts, `summary.json`) | `19139408d73c1f86db0d065cf2937a628a71cb89` |
| Reader package (tables, figures, cross-check) | The figure and table code changed after `1913940`, but the analysis did not (see "After the formal analysis"). |
| Protocol | `protocol.md`, frozen 2026-11-27 before the first formal run |
| Raw-data fingerprint | `344ee2b36a33f046d5144b68d8173f8638535f04a8c09f16f158609de2a1d345` (data/README.md) |
| Analysis environment | Python 3.10.12, numpy 2.2.6, matplotlib 3.10.9 |

## In one paragraph
- Under the default policy, the median wakeup is 52.4 µs late (median across runs of each run's median). Most of that is timer slack, a kernel power-saving default of 50 µs for ordinary threads. `SCHED_FIFO` sets the slack to zero, and the median wakeup drops to 2.1 µs.
- Under full CPU load, the default-policy loop still has the same typical latency. Its tail, however, grows about 490-fold, and 1.1–1.8 % of the cycles with a known outcome missed their deadline (18–28 cycles per run have an unknown outcome).
- Real-time priority removes almost all of that load sensitivity.
- On an *idle* machine, though, the real-time loop missed 10–57 deadlines per 10-minute run, where the default-policy loop had zero observed misses (one cycle per run had an unknown outcome). Every miss fell in a 3-wait episode: 2.9–3.8 ms, then twice 0.8–1.9 ms. In 53 of the 54 episodes a kernel worker held the loop's CPU, in one gnome-shell. Follow-up (exploratory) tracing identified a non-preemptible graphics-driver firmware-loading path, reached from display-port polling, that reproduced the characteristic stalls. The formal traces cannot name the work item.
- A busy-waiting "slow read" of 500 µs missed deadlines in 3 of 5 runs. The likely cause is a kernel worker that preempted the loop for about 524 µs every 2 s, matched by signature in the formal traces; exploratory traces name the wired-Ethernet driver's watchdog.
- ros2_control's built-in statistics report a rate biased high under jitter, and their status warns on jitter since start-up, not on missed deadlines.

## Setup
The full fixed conditions are in protocol §3; every run's manifest records them.

| | |
|---|---|
| Machine | Intel Core Ultra 7 165U, 14 logical CPUs: 4 performance threads (2 cores), 8 efficiency cores, 2 low-power efficiency cores. 64 GB RAM. On AC power, lid position fixed. |
| OS | Ubuntu 24.04.5 LTS, stock HWE kernel `7.0.0-44-generic`, `PREEMPT_DYNAMIC` in "lazy" mode, HZ=1000. Not PREEMPT_RT. No isolation or pinning. Power settings at their defaults (cpuidle governor `menu`). |
| Software | ROS 2 Jazzy, ros2_control 4.50.0 (Debian packages, unmodified). g++ 13.3.0. stress-ng 0.17.06. |
| Loop | `ros2_control_node`, `update_rate: 1000`, one joint. The node requests `SCHED_FIFO` priority 50; if that fails, it logs a warning and the loop runs under the default policy. The mock hardware plugin `timing_probe_hardware` records V1. Two controllers: `forward_command_controller` and `joint_state_broadcaster`. |
| Session | Desktop logged out, display off, started over SSH. The GDM login screen (gnome-shell) kept running. Automatic updates paused; kernel packages held. |
| Run | 30 s warmup (discarded), then a 10-minute measured window, about 600,000 cycles. 60 s gap between runs, in a blocked shuffle. |
| Views | **V1:** probe timestamps at `read()`/`write()` entry and exit, plus the CPU. The loop writes each record into a preallocated in-memory ring; a separate writer thread at `SCHED_IDLE` (fallback `SCHED_BATCH`, nice 19) drains it to disk every 500 ms. A full ring would drop records rather than block the loop; the sequence numbers have no gaps in any run (`ros/timing_probe_hardware/FORMAT.md`). **V2:** kernel trace of the loop thread's `hrtimer_start`, `sched_wakeup` and `sched_switch`, and every CPU's `power:cpu_idle`. **V3:** ros2_control's `/diagnostics` and an end-of-window statistics snapshot. |

## Experiment matrix
45 runs: 9 configurations × 5 repeats. All 45 completed, and no attempt failed or was repeated.

| Case | Policy | Load | Read delay (busy-wait) | Traced | Usable runs |
|---|---|---|---|---|---|
| E00 | default | idle | 300 µs (calibration) | yes | 5 |
| E01 | default | idle | none | yes | 5 |
| E02 | default | `stress-ng --cpu 14 --cpu-method matrixprod` | none | yes | **3** (r1, r5: grid failed) |
| E03a | `SCHED_FIFO` 50 | idle | none | yes | 5 |
| E03b | `SCHED_FIFO` 50 | as E02 | none | yes | 5 |
| E04 500 / 900 / 1500 | default | idle | 500 / 900 / 1500 µs | yes | 5 each |
| O1 | default | idle | none | **no** (overhead check) | 5 (V1 and V3 only) |

## Verdicts
The rules were coded in `analysis/src/study001_analysis/hypotheses.py` before the freeze; the hypotheses are in protocol §2. Values are across-run medians of per-run statistics over usable runs, unless stated otherwise.

| | Verdict | Deciding values [M] |
|---|---|---|
| **H1a** default user gets `SCHED_OTHER` | **supported** | `SCHED_OTHER` in every default-policy run (checked with `chrt` on the loop thread); the FIFO warning was logged in every run |
| **H1b** FIFO removes timer slack: E01 − E03a median wakeup latency in [20, 60] µs | **supported** | E01 52.4 µs (runs 52.3–52.5), E03a 2.10 µs (1.38–3.67); difference 50.3 µs |
| **H1c** deep idle adds ≥ 50 µs | **inconclusive** | Share of wakeups after a "deep" request: E01 0.29 % (0.08–7.5 %), E03a 0.0003 % (0–46 %). Both are below the 1 % the rule needs. Differences: E01 1.5 µs, E03a 2.0 µs |
| **H2** under load the median improves, the tail worsens | **not supported** | Median wakeup latency 53.9 µs, not lower than E01's 52.4 (falsifier); every E02 run with misses was flagged by diagnostics (falsifier). The tail did grow: p99.9 scheduling delay 2,672 µs vs 5.45 µs, 490× |
| **H3** FIFO under load: E03b p99.9 release lag ≤ 2 × E03a's | **supported** | 15.5 µs vs 13.7 µs, 1.13× |
| **H4** a delay near the period causes misses the built-in summary hides | **not supported** | The 900 µs runs had misses, and all 5 were flagged (falsifier). The 1500 µs positive control held. 500 µs had misses in 3 of 5 runs (prediction failed) |

**Notes on the verdicts:**
- **H1c:** the code checks the 1 % share first, so too few samples gives "inconclusive". The measured differences, 1.5 and 2.0 µs, are below the rule's 20 µs "not supported" threshold. Under the other reading of protocol §5's order, the verdict would be "not supported". Either way, this instrument cannot test H1c. The idle event records the state the kernel *requested*, not the state the hardware entered (`drivers/cpuidle/cpuidle.c` [P]; EVIDENCE.md, section 4). The data fits that reading:
  - in E01 r2 and r3, 6.7 % and 7.5 % of wakeups followed a "deep" request, with medians 52.7 and 54.0 µs vs 52.5 and 52.3 µs after shallow ones;
  - in E03a r3, 46 % did, at 3.7 µs, the same as shallow.
- **H2, the other predictions:**
  - *Mean start interval within 1 % of T:* failed. It was 1,019–1,031 µs, i.e. 970–981 Hz.
  - *Mean error below 5 Hz in all but one run:* failed. It was 12.5–18.6 Hz in the usable runs.
  - *At least one miss per run:* held.
  - *The tail growing ≥ 10×:* held.
- **H4 in detail:**
  - *900 µs:* at least one miss and one dropped release in every run, misses under 1 % of cycles, and mean error ≤ 0.49 Hz in every run. All held. But every run warned, because the standard-deviation check fired.
  - *1500 µs:* misses equal known outcomes in every run; drops within 1 % of the cycle count; 500.0 Hz; ERROR in every run. All held.
  - *500 µs:* misses 58, 4, 0, 0, 48, against an E01 maximum of 0. Failed.

## Instrument checks [M]
| Check | Result | Values |
|---|---|---|
| E00: 300 µs busy-wait visible in V1 | pass | read p50 300.16–300.46 µs |
| E00: visible in V3 | pass | V3 read execution-time average 300.28–300.58 µs |
| V1/V2 CPU agreement ≥ 99.9 % | pass | lowest 99.9977 % (E01 r4: 14 of 600,000 cycles disagree) |
| O1 overhead: \|E01 − O1\| / O1 of across-run p99 ≤ 10 % | **flag** | Interval-deviation p99: E01 (traced) 7.95 µs vs O1 (untraced) 6.20 µs, +28 %. Also reported: interval-deviation p99.9 34.1 vs 17.1 µs; execution p99 14.7 vs 16.1 µs (lower when traced); execution p99.9 26.1 vs 19.0 µs |
| Ring-buffer overflows | none | No `LOST` events. The ring-buffer statistics in all 40 `trace.dat` show zero overruns, commit overruns and dropped events on all 14 CPUs |

- **The O1 flag means every V2 result carries a tracing-overhead caveat.** The comparison is coarse:
  - it compares medians over runs;
  - O1 r1 and r2 contain periodic late starts that the other runs don't (see "Unresolved observations"). That is why O1's range reaches 37 µs;
  - the traced and untraced runs had different background disturbances, so +28 % is not an isolated estimate of what tracing costs;
  - a constant delay added to every wakeup would cancel in start intervals and cannot be seen by this check (protocol §2). Whether one exists is unknown, not shown to be zero.

## The idle real-time loop that misses deadlines (unpredicted; formal [M], explanation [X])
**Formal runs [M]:**
- E03a missed 10, 18, 24, 45 and 57 deadlines per run. E01 had zero observed misses, with 1 unknown outcome per run. E03b missed 0–4.
- **Every miss belongs to a 3-wait episode.** A wait here is wakeup to switch-in above 500 µs; an episode groups waits within 20 cycles of each other.
  - E03a: 162 waits in 54 episodes, every episode exactly 3 waits, and 154 misses. E03b: 9 waits in 3 episodes, in r1 and r5, and 7 misses. Waits, episodes and misses are different counts: not every long wait ends in a miss.
  - The first wait was 2.88–3.80 ms (median 3.61); the next two were 0.77–1.88 ms (median 1.51).
  - The loop was woken on time and then not switched in.
  - Its own work in those cycles took at most 16.9 µs in E03a and 23.0 µs in E03b (f − s).
- **Who held the CPU:** at the loop's wakeup, the task running on its CPU was a `kworker` in 53 of 54 idle episodes. In the other one it was gnome-shell, the login screen. The loaded episodes: 2 `kworker`, 1 gnome-shell.
- **Timing:** the gap between episodes was about 23 s or 37 s, or a sum of those (60, 83, 120, 183 s). That gives 5–19 episodes per run.
- **Counted two ways:** from the stored per-cycle arrays and from the raw traces, which agree (`analysis/exploratory/waits.py`).
- **Core type, per run:** each FIFO run stayed on one core type the whole time.
  - E03a ran on efficiency cores in r1, r2 and r4, and on performance cores in r3 and r5. Episodes occurred in all five.
  - In E03b, the two runs with episodes (r1, r5) are the two on performance cores. Two runs with episodes are too few to say whether core type matters.

**Exploratory explanation [X]:** development runs on 2026-11-28, revision `3c4f130`, traced all CPUs or traced call graphs. Run IDs and code excerpts [P] are in EVIDENCE.md, sections 1 and 6.
1. The i915 driver polls its display ports every 10 s while the display is off (`drm_probe_helper.c`). The poll is unpinned delayed work.
2. Idle CPUs hand their unpinned timers to an awake CPU. The loop's CPU stays awake, because its sleep is shorter than a tick. In two idle FIFO runs it handled 80 % and 82 % of remote timer expiries.
3. A poll that finds the GPU powered down resumes it. The resume reloads the display microcontroller's firmware with preemption disabled (`intel_dmc.c`, `preempt_disable()` around the per-word write loop).
4. A woken FIFO thread looks for another CPU only if the task running on its CPU is itself real-time with equal or higher priority, or if the CPU's capacity doesn't fit the task (`kernel/sched/rt.c`, `select_task_rq_rt`). Here the running task was a non-real-time `kworker`, and every CPU reports capacity 1024, so the loop waits for `preempt_enable()`. This describes the tested configuration (one `SCHED_FIFO` thread at priority 50, no affinity set). It is the scheduler's placement rule, not CPU affinity.
   - In the call-graph run, 27 of 27 waits woke inside `dmc_load_program` and ran at its end. Call-graph tracing slows the traced code, so that run gives location only, not duration.
   - One of its episodes is published as a sanitized, unfiltered trace excerpt, chosen by a fixed rule (median first wait): `data/excerpts/`. The study's stall detector, run on the excerpt alone, finds the same three waits.
5. Under the default policy the wakeup goes elsewhere: 335 of 335 times when the last CPU was busy (dev E01). FIFO stayed on the busy CPU 1,019 of 1,019 times (two dev E03a runs).

**What the formal data can't show:** the formal trace records no workqueue events, so it cannot name the work item. The link from formal episodes to the DMC firmware load rests on the matching signature. That includes the gnome-shell episodes [H].

## The 2-second, 524 µs preemption (H4 500 µs) [M], [X]
- **In the formal data [M]:**
  - In E04 500 µs r1, r2 and r5, and in E00 r2, reads were stretched by more than 300 µs, every 1.98–2.05 s, on CPUs 0–3.
  - V2 shows the loop switched out while runnable in favour of a per-CPU `kworker`, for a median 524 µs: E04 500 µs r1 59 of 60 such preemptions, r5 50 of 50, E00 r2 34 of 34.
  - These account for the 500 µs misses: r1 59 stretched reads and 58 misses, r5 50 and 48. In r2, shorter stretches gave 4 misses.
  - There are no long waits (> 500 µs from wakeup to switch-in) in E00, E01 or E04. These misses come from preemption during the cycle, not from a late wakeup.
- **Exploratory [X]:** system-wide traces name one work item with this signature, `e1000_watchdog_task`. It ran 150 times in 300 s, median 524 µs, every 1.98 s. Its timer re-arms every `2 * HZ` (`e1000e/netdev.c` [P]). The wired port had no cable; the machine was on Wi-Fi.
- **Limits:** the attribution in the formal runs is by signature (duration, period, `kworker`). It explains the 2 s preemptions. It does not prove the cause of every miss. E04 500 µs r3 and r4, and E00 r1, r3 and r4, show no stretches; why runs differ is not known.

## What ros2_control reports (V3) [M], [P]
- **Rate:**
  - Under load, the loop ran at 970.0–981.2 Hz (1 / mean interval, usable E02 runs).
  - The built-in statistics reported 1,004.2–1,013.3 Hz: the controller manager's `periodicity.average` and the hardware read-cycle statistic.
  - Both are means of 1/interval (`controller_manager.cpp` line 3295, `hardware_component.cpp` lines 399–400 [P]), which jitter biases upward.
  - The mean of 1/interval over the measured window alone gives 1,003.6–1,013.0 Hz. So the bias is the formula, not warmup.
- **Accumulation:** the statistics accumulate from node start (libstatistics_collector `AddMeasurement` [P]). E01 r5 entered its window already at WARN, from warmup events.
- **Status:**
  - WARN fires when the mean is more than 5 Hz off, or the standard deviation exceeds 5 Hz; ERROR at 10 Hz (`controller_manager.cpp` lines 4815–4833 [P]).
  - In all 45 runs, the mean check never fired alone: 0 of 15,169 in-window messages at WARN or ERROR. Both checks fired only in E02 and E04 1500 µs; every other warning came from the standard deviation alone.
- **Warnings against misses, in traced runs:**
  - Zero observed misses but warned: E01 r1, E01 r5, E04 500 µs r3.
  - Misses but never warned: E04 500 µs r2 (4 misses), E00 r2 and E00 r4 (1 each).
  - O1 r1 and r2 reached ERROR, but their misses are unknown, because they were untraced.
- **Reading:** the status is a health signal for irregular timing since start-up. It is not a deadline monitor.

## Core types and migration (descriptive, no prediction) [M]
Share of cycles on performance cores, per run (table "Per-run latency and worst cases", column "P-core %"):
- **E04:** 67–100 % in every run. The busy-wait keeps the loop on performance cores.
- **E01:** mostly efficiency cores in 3 of 5 runs (r2 0.002 %, r3 4.0 %, r5 13.5 %).
- **FIFO runs:** each stayed on one core type, performance in 4 of 10 and efficiency in 6.
- **E02:** 56–77 % in the usable runs (46–84 % with r1 and r5).

Core type was not controlled, so comparisons between cases mix core types.

## Exclusions, unknowns and denominators
- **Unusable runs:** E02 r1 and r5. In each, two timer expiries mapped to one grid point, after cycles so late that the next sleep was armed more than T/2 late. The rule was stated before the data (protocol §1), and the failure is reported, not patched. Their rows stay in every per-run table and file.
  - Sensitivity: with all five E02 runs, the median wakeup latency (53.93 µs) and median p99.9 scheduling delay (2,672.1 µs) are unchanged, and every run reached ERROR, so H2's verdict is the same.
  - Their miss and drop counts come from a failed grid and are not results.
- **Miss fractions use known outcomes as the denominator.** Known outcomes are sleeps in the window minus cycles whose release or completion is missing. In the frozen analysis, unknown outcomes are 0–2 per run, or 6 in unusable E02 r1; every count is in the per-run table. Amendment A1 adds the cycles that ran without sleeping and whose outcome can't be decided: 18–28 unknowns per usable E02 run, 2 in E03a r2, 1 in E04 900 µs r1 (section "Cycle accounting").
- **Dropped releases are counted separately from misses.**
  - Under load, the count is slightly high. In 17–26 cycles per usable E02 run (and 4 more across E03a r2 and E04 900 µs r1 and r5; A1), the thread was preempted after a cycle and called `sleep_until` after its target had passed. libstdc++ then returns without sleeping (`this_thread_sleep.h`, GCC 13.2, lines 95–101 [P]; that the binaries used this header is an assumption).
  - Those cycles ran, but V2 sees no sleep. So they count as dropped, and their outcome is neither a miss nor an unknown.
  - Effect: E02 drops are overcounted by at most 0.15 % in the usable runs. Amendment A1 (below) counts these cycles in every traced run, subtracts them from the skips and adds them to the unknowns.
- **Silent aliasing.** A sleep armed about one period late can map to the wrong grid point unnoticed. The drop total stays right, but one late start or miss can be lost. Expected at about the rate of displaced expiries: 0–5 per loaded run, about 0 elsewhere. This is an inference; expiries alone cannot show it (tests: `analysis/tests/test_grid.py`).
- **Close calls at 900 µs.** A typical cycle finishes at 956 µs, leaving a 44 µs margin. The median overshoot is 6.4–24.6 µs per run, and 87–125 misses per run overshoot by under 10 µs. Measuring from the timer's soft expiry instead of the reconstructed release gives 3–14 fewer misses per run (139–224 vs 145–227). The H4 verdict needs only one miss per run.
- **Flagged runs, kept:** `anacron.timer` fired inside the measured window of 6 runs: E00 r4, E01 r4, E02 r5, E03a r2, E03a r3 and E04 1500 µs r2.

## Cycle accounting (amendment A1) [M]
Added 2026-11-29, after the formal analysis had been reviewed. It changes no frozen output.
- **Method:** `analysis/src/study001_analysis/accounting.py` re-derives the frozen selection of every traced run. It stops unless its sleep, join, drop, miss and unknown counts equal the frozen per-run output; they did, in all 40 runs. Then it counts what the frozen analysis can't see.
- **Output:** `data/accounting.csv` and `data/accounting.json`, all 40 traced runs. The table below is checked against `data/accounting.json` like the generated tables (`accounting --from-json … --check RESULTS.md`).

**Three different things, kept apart:**
- **Observed miss:** a cycle with a known release and completion that completed after release + 1 ms.
- **Unknown outcome** (a missing observation): a cycle that ran, but whose outcome can't be determined.
  - Frozen analysis: a sleep whose release or completion is missing, at a trace edge or a displaced expiry; 0–2 per usable run.
  - A1 adds cycles that ran without sleeping and whose release can't be pinned down closely enough.
- **Inferred skip:** a release on the reconstructed grid with no executed cycle.
  - The frozen "dropped releases" counts grid points without a sleep, so it includes the cycles that ran without sleeping.
  - A1 subtracts them.

**How a cycle without a sleep is found and placed:**
- **Finding it:** between two joined sleeps, every V1 record with no sleep timer armed since the previous record is a cycle that ran without sleeping.
  - A record between joined sleeps that *did* have a timer armed would be a different anomaly; there were none.
  - V1 has no sequence gaps in any run.
- **Placing it:** ros2_control's target only moves forward, by one period per cycle or by whole periods when it jumps (`sleeping_policies.cpp` 70–88 [P]).
  - So with k such cycles between sleeps at grid points a and c, the j-th was released at one of the slots a+j … c−(k+1−j).
  - Its outcome counts as known only if it completed by the earliest candidate deadline (met for any release) or after the latest (missed for any release). Otherwise it is unknown.
  - No release is guessed.
- **Not examined:**
  - cycles before the first or after the last joined sleep (trace edges);
  - displaced expiries, which keep their frozen treatment;
  - the grid's silent aliasing (above), which applies unchanged.

**Result:**
- **Where they occur:** cycles that ran without sleeping appear in 8 of 40 traced runs: every E02 run, E03a r2 (1) and E04 900 µs r1 (2) and r5 (1). There are no anomalies and no slot conflicts.
- **E02, usable runs:**
  - 18, 17 and 26 such cycles. None has a determinable outcome: each completed after the earliest deadline it could have had and before the latest. So the unknowns grow from 1, 1, 2 to 19, 18, 28.
  - Inferred skips: 11,290, 16,047 and 17,910, against frozen drop counts of 11,308, 16,064 and 17,936.
  - The miss fraction of known outcomes is unchanged: 1.12, 1.60 and 1.78 %. Had every unknown missed: 1.12, 1.61 and 1.78 %.
- **E04 900 µs:** 2 of the 3 such cycles met their deadline for any release.
- **E03a r2:** the one such cycle has an unknown outcome.
- **No verdict changes:**
  - H2 rests on medians, tails and the diagnostics;
  - H3 rests on FIFO tails;
  - H4's 900 µs clause needs at least one miss and one skip per run, and there are 170–261 skips;
  - the 1500 µs runs had no such cycles.

<!-- accounting table: generated, do not edit by hand -->
| Run | Usable | Dropped (frozen) | Ran without sleeping | Skipped (inferred) | Without sleep: outcome known | Without sleep: missed | Misses | Unknown (frozen) | Unknown (A1) | Miss % of known (A1) | Miss % if every unknown missed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| e02-r1-20261127T104619 | no | 13,964 | 76 | 13,888 | 0 | 0 | 8,104 | 6 | 82 | 1.38 | 1.40 |
| e02-r2-20261127T123909 | yes | 11,308 | 18 | 11,290 | 0 | 0 | 6,567 | 1 | 19 | 1.12 | 1.12 |
| e02-r3-20261127T140818 | yes | 16,064 | 17 | 16,047 | 0 | 0 | 9,369 | 1 | 18 | 1.60 | 1.61 |
| e02-r4-20261127T151101 | yes | 17,936 | 26 | 17,910 | 0 | 0 | 10,347 | 2 | 28 | 1.78 | 1.78 |
| e02-r5-20261127T172833 | no | 8,160 | 5 | 8,155 | 0 | 0 | 4,726 | 2 | 7 | 0.80 | 0.80 |
| e03a-r2-20261127T112345 | yes | 34 | 1 | 33 | 0 | 0 | 24 | 1 | 2 | 0.004 | 0.00433 |
| e04d900-r1-20261127T093008 | yes | 252 | 2 | 250 | 1 | 0 | 194 | 0 | 1 | 0.0323 | 0.0325 |
| e04d900-r5-20261127T183231 | yes | 190 | 1 | 189 | 1 | 0 | 167 | 0 | 0 | 0.0278 | 0.0278 |
<!-- end of accounting table -->

## How far to trust these numbers
- **The raw data is intact.** All 45 runs verify against their `SHA256SUMS`, with no unlisted files (data/README.md).
- **The analysis is reproducible.** The pinned analysis (`1913940`), re-run from a clean checkout, regenerated all 91 outputs byte-for-byte. The figure and table code here is also deterministic: a re-run is byte-identical.
- **The analysis has been checked separately.** `analysis/crosscheck.py` imports nothing from the analysis package and recomputes per-run numbers from the raw files (`data/crosscheck.json`). It uses the soft expiry as the release, so small, expected differences arise.
  - Across all 40 traced runs, sleep counts and V1 read medians are identical. Scheduling-delay p50 is identical, and p99.9 agrees within 0.02 µs (the quantile method differs).
  - Misses are identical in 32 runs. In the other 8, the differences are explained: E04 900 µs close calls, one displaced expiry in E04 1500 µs r3, and a few cycles in E02 r3 and r4.
- **Tests:** `analysis/tests` holds 171 tests on synthetic inputs, including a synthetic run with known answers (protocol "E00 synthetic"). The harness has its own suite (`harness/tests`).
- **What is not established:**
  - that the results hold on any other machine. They are specific to this laptop, and the procedure was not re-run on a fresh install (REPRODUCE.md);
  - accuracy beyond the instrument checks: a constant offset common to V1 and V2 would not be detected.

## Unresolved observations
Stated, not discarded:
- **O1 r1 and r2 (untraced)** show 138 and 101 start intervals above 1.5 ms. 92–94 % of them are a single start about 530 µs late, every ~2.0 s, which matches the e1000e watchdog signature. Traced E01 runs show at most one such interval per run. Why the untraced runs show it and the traced runs don't is unexplained. O1 has no trace, so their misses are unknown.
- **E00 r4's single miss** has no stretched reads and no identified cause. E00 r2's single miss fits the 2 s pattern.
- **Episode spacing.** Why the 3-wait episodes come 23 s or 37 s apart, when the poll period is 10 s, is not explained.
- **gnome-shell episodes** (1 idle, 1 loaded) have the same 3-wait signature. That gnome-shell triggers the same firmware load is a hypothesis.

## Figures
Captions, selection rules, caveats and provenance are in `figures/README.md`.

| Figure | Content | Label |
|---|---|---|
| `figures/ccdf_release_lag.svg` | release-lag tails, E01 / E02 / E03a / E03b, one line per run | [M] |
| `figures/ccdf_response_e04.svg` | response-time tails, E01 and the three delays, deadline marked | [M] |
| `figures/timeline_e04d900.svg` | first miss of E04 900 µs r1, cycle by cycle (selection rule fixed in code) | [M] |
| `figures/ccdf_execution_o1.svg` | execution time, traced E01 vs untraced O1 (instrument check; repository only) | [M] |
| `figures/v3_table.md` | V3 next to the measured equivalents | [M] |

## Tables
Generated by `python -m study001_analysis.report <analysis dir> --out data/ --check RESULTS.md`. The check fails if this section no longer matches the data. All times are in µs. "Median (min–max)" means across usable runs; "max per run" lists every run's worst case. Each run is 10 minutes, about 600,000 cycles (300,000 at 1500 µs). A maximum from a finite run is an observation, not a bound.

<!-- generated tables: do not edit by hand -->

### Per-run deadline outcomes (traced runs)

| Run | Usable | Sleeps | Known outcomes | Misses | Unknown | Miss % of known | Dropped releases | Displaced expiries | Trace covers % of window |
|---|---|---|---|---|---|---|---|---|---|
| e00-r1-20261127T100727 | yes | 600,001 | 600,001 | 0 | 0 | 0 | 0 | 0 | 99.8 |
| e00-r2-20261127T125132 | yes | 600,001 | 600,000 | 1 | 1 | 0.000167 | 1 | 0 | 99.8 |
| e00-r3-20261127T143327 | yes | 600,001 | 600,001 | 0 | 0 | 0 | 0 | 0 | 99.8 |
| e00-r4-20261127T162705 | yes | 600,000 | 599,999 | 1 | 1 | 0.000167 | 1 | 0 | 99.9 |
| e00-r5-20261127T165143 | yes | 600,002 | 600,001 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e01-r1-20261127T091713 | yes | 600,002 | 600,001 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e01-r2-20261127T113641 | yes | 600,002 | 600,001 | 0 | 1 | 0 | 0 | 0 | 99.9 |
| e01-r3-20261127T142034 | yes | 600,001 | 600,000 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e01-r4-20261127T152318 | yes | 600,001 | 600,000 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e01-r5-20261127T174058 | yes | 600,001 | 600,000 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e02-r1-20261127T104619 | no | 586,045 | 586,039 | 8,104 | 6 | 1.38 | 13,964 | 5 | 99.7 |
| e02-r2-20261127T123909 | yes | 588,697 | 588,696 | 6,567 | 1 | 1.12 | 11,308 | 0 | 99.7 |
| e02-r3-20261127T140818 | yes | 583,938 | 583,937 | 9,369 | 1 | 1.60 | 16,064 | 0 | 99.5 |
| e02-r4-20261127T151101 | yes | 582,065 | 582,063 | 10,347 | 2 | 1.78 | 17,936 | 1 | 99.8 |
| e02-r5-20261127T172833 | no | 591,843 | 591,841 | 4,726 | 2 | 0.80 | 8,160 | 1 | 99.7 |
| e03a-r1-20261127T103324 | yes | 599,926 | 599,925 | 45 | 1 | 0.0075 | 75 | 0 | 99.8 |
| e03a-r2-20261127T112345 | yes | 599,967 | 599,966 | 24 | 1 | 0.004 | 34 | 0 | 99.8 |
| e03a-r3-20261127T133022 | yes | 599,981 | 599,980 | 10 | 1 | 0.00167 | 20 | 0 | 99.8 |
| e03a-r4-20261127T145809 | yes | 599,906 | 599,905 | 57 | 1 | 0.0095 | 95 | 0 | 99.8 |
| e03a-r5-20261127T175356 | yes | 599,971 | 599,970 | 18 | 1 | 0.003 | 30 | 0 | 99.8 |
| e03b-r1-20261127T105837 | yes | 599,999 | 599,998 | 3 | 1 | 0.0005 | 5 | 0 | 99.6 |
| e03b-r2-20261127T121416 | yes | 600,003 | 600,002 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e03b-r3-20261127T134323 | yes | 600,002 | 600,001 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e03b-r4-20261127T153616 | yes | 600,006 | 600,005 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e03b-r5-20261127T170438 | yes | 599,996 | 599,995 | 4 | 1 | 0.000667 | 8 | 0 | 99.8 |
| e04d1500-r1-20261127T095445 | yes | 299,998 | 299,998 | 299,998 | 0 | 100.0 | 300,001 | 0 | 99.9 |
| e04d1500-r2-20261127T122630 | yes | 299,999 | 299,999 | 299,999 | 0 | 100.0 | 300,000 | 0 | 99.9 |
| e04d1500-r3-20261127T135536 | yes | 300,000 | 299,999 | 299,999 | 1 | 100.0 | 299,999 | 1 | 99.9 |
| e04d1500-r4-20261127T161425 | yes | 299,998 | 299,998 | 299,998 | 0 | 100.0 | 300,001 | 0 | 99.9 |
| e04d1500-r5-20261127T181951 | yes | 300,000 | 300,000 | 300,000 | 0 | 100.0 | 300,000 | 0 | 99.9 |
| e04d500-r1-20261127T102027 | yes | 599,943 | 599,942 | 58 | 1 | 0.00967 | 58 | 0 | 99.8 |
| e04d500-r2-20261127T111052 | yes | 599,995 | 599,995 | 4 | 0 | 0.000667 | 6 | 0 | 99.8 |
| e04d500-r3-20261127T131724 | yes | 600,001 | 600,001 | 0 | 0 | 0 | 0 | 0 | 99.8 |
| e04d500-r4-20261127T160126 | yes | 600,001 | 600,000 | 0 | 1 | 0 | 0 | 0 | 99.8 |
| e04d500-r5-20261127T180654 | yes | 599,953 | 599,953 | 48 | 0 | 0.008 | 48 | 0 | 99.8 |
| e04d900-r1-20261127T093008 | yes | 599,749 | 599,749 | 194 | 0 | 0.0323 | 252 | 0 | 99.8 |
| e04d900-r2-20261127T114935 | yes | 599,831 | 599,831 | 145 | 0 | 0.0242 | 170 | 0 | 99.8 |
| e04d900-r3-20261127T130430 | yes | 599,740 | 599,740 | 227 | 0 | 0.0378 | 261 | 0 | 99.8 |
| e04d900-r4-20261127T154828 | yes | 599,790 | 599,790 | 149 | 0 | 0.0248 | 211 | 0 | 99.8 |
| e04d900-r5-20261127T183231 | yes | 599,811 | 599,811 | 167 | 0 | 0.0278 | 190 | 0 | 99.8 |

### Per-run latency and worst cases (traced runs, µs)

| Run | Wakeup p50 | Sched. delay p99.9 | Sched. delay max | Waits > 500 µs | Episodes | Release lag p99.9 | Release lag max | Response p50 | Response max | P-core % |
|---|---|---|---|---|---|---|---|---|---|---|
| e00-r1-20261127T100727 | 53.6 | 6.03 | 14.0 | 0 | 0 | 66.5 | 180.5 | 362.3 | 629.3 | 92.0 |
| e00-r2-20261127T125132 | 53.7 | 6.10 | 130.2 | 0 | 0 | 66.6 | 301.5 | 362.2 | 1,253.9 | 100.0 |
| e00-r3-20261127T143327 | 52.4 | 3.83 | 16.8 | 0 | 0 | 61.4 | 159.4 | 360.6 | 507.4 | 4.23 |
| e00-r4-20261127T162705 | 52.2 | 3.99 | 45.5 | 0 | 0 | 63.4 | 846.8 | 360.1 | 1,168.7 | 46.0 |
| e00-r5-20261127T165143 | 53.6 | 6.34 | 57.7 | 0 | 0 | 68.9 | 180.5 | 362.0 | 873.8 | 99.9 |
| e01-r1-20261127T091713 | 52.4 | 5.54 | 26.5 | 0 | 0 | 67.5 | 380.4 | 60.0 | 415.4 | 62.1 |
| e01-r2-20261127T113641 | 52.5 | 4.46 | 65.7 | 0 | 0 | 64.0 | 162.4 | 61.2 | 183.7 | 0.00233 |
| e01-r3-20261127T142034 | 52.3 | 3.66 | 14.2 | 0 | 0 | 60.9 | 160.4 | 60.6 | 218.2 | 3.99 |
| e01-r4-20261127T152318 | 52.4 | 5.45 | 82.5 | 0 | 0 | 67.8 | 374.2 | 60.4 | 491.0 | 49.6 |
| e01-r5-20261127T174058 | 52.4 | 7.59 | 84.1 | 0 | 0 | 67.4 | 468.4 | 60.2 | 862.4 | 13.5 |
| e02-r1-20261127T104619 | 54.2 | 2,765.2 | 12,588.8 | 6,125 | 4,161 | 2,821.3 | 12,664.3 | 92.9 | 17,382.6 | 45.7 |
| e02-r2-20261127T123909 | 52.4 | 2,605.1 | 9,059.3 | 4,253 | 2,736 | 2,659.3 | 9,121.6 | 75.9 | 9,446.1 | 76.5 |
| e02-r3-20261127T140818 | 53.9 | 2,672.1 | 9,107.3 | 6,084 | 4,257 | 2,727.7 | 9,172.5 | 88.2 | 9,202.4 | 59.8 |
| e02-r4-20261127T151101 | 54.1 | 2,730.1 | 6,390.5 | 5,726 | 4,034 | 2,785.8 | 6,442.5 | 86.6 | 14,820.8 | 55.9 |
| e02-r5-20261127T172833 | 52.2 | 2,421.9 | 9,176.4 | 1,323 | 924 | 2,476.5 | 9,231.2 | 71.9 | 9,299.3 | 84.2 |
| e03a-r1-20261127T103324 | 2.10 | 5.37 | 3,645.8 | 45 | 15 | 14.7 | 3,655.2 | 10.7 | 3,662.2 | 0 |
| e03a-r2-20261127T112345 | 3.08 | 4.31 | 2,924.0 | 27 | 9 | 13.7 | 2,933.4 | 14.8 | 2,942.4 | 0 |
| e03a-r3-20261127T133022 | 3.67 | 6.03 | 3,092.0 | 15 | 5 | 15.8 | 3,111.9 | 20.6 | 3,118.4 | 100.0 |
| e03a-r4-20261127T145809 | 1.91 | 4.16 | 3,618.5 | 57 | 19 | 9.99 | 3,627.9 | 10.2 | 3,635.6 | 0 |
| e03a-r5-20261127T175356 | 1.38 | 4.98 | 3,799.0 | 18 | 6 | 12.2 | 3,819.1 | 6.13 | 3,824.5 | 100.0 |
| e03b-r1-20261127T105837 | 1.64 | 6.90 | 3,799.3 | 3 | 1 | 13.4 | 3,809.9 | 12.4 | 3,818.5 | 100.0 |
| e03b-r2-20261127T121416 | 2.39 | 7.41 | 22.0 | 0 | 0 | 15.5 | 56.2 | 22.8 | 234.4 | 0 |
| e03b-r3-20261127T134323 | 2.98 | 8.97 | 32.6 | 0 | 0 | 17.1 | 63.8 | 27.0 | 303.2 | 0 |
| e03b-r4-20261127T153616 | 2.58 | 8.31 | 27.9 | 0 | 0 | 15.6 | 52.1 | 23.8 | 230.1 | 0 |
| e03b-r5-20261127T170438 | 1.70 | 7.82 | 3,799.5 | 6 | 2 | 14.9 | 3,812.6 | 12.9 | 3,835.6 | 100.0 |
| e04d1500-r1-20261127T095445 | 54.1 | 9.88 | 89.7 | 0 | 0 | 98.7 | 182.9 | 1,563.6 | 2,083.3 | 100.0 |
| e04d1500-r2-20261127T122630 | 54.7 | 9.20 | 29.3 | 0 | 0 | 91.1 | 167.8 | 1,564.3 | 2,059.8 | 100.0 |
| e04d1500-r3-20261127T135536 | 51.4 | 5.53 | 32.4 | 0 | 0 | 66.8 | 409.7 | 1,558.0 | 1,937.8 | 100.0 |
| e04d1500-r4-20261127T161425 | 54.3 | 9.87 | 77.1 | 0 | 0 | 101.7 | 194.9 | 1,563.7 | 3,301.1 | 100.0 |
| e04d1500-r5-20261127T181951 | 54.5 | 9.27 | 38.3 | 0 | 0 | 99.4 | 163.7 | 1,564.2 | 2,371.2 | 100.0 |
| e04d500-r1-20261127T102027 | 53.6 | 4.78 | 42.3 | 0 | 0 | 61.2 | 179.8 | 562.0 | 1,076.7 | 100.0 |
| e04d500-r2-20261127T111052 | 53.5 | 4.89 | 55.9 | 0 | 0 | 63.2 | 196.8 | 561.6 | 3,511.2 | 100.0 |
| e04d500-r3-20261127T131724 | 53.4 | 6.07 | 58.7 | 0 | 0 | 68.7 | 404.8 | 561.8 | 936.1 | 89.6 |
| e04d500-r4-20261127T160126 | 52.4 | 5.24 | 14.4 | 0 | 0 | 67.9 | 270.9 | 560.9 | 801.6 | 67.2 |
| e04d500-r5-20261127T180654 | 53.6 | 4.84 | 14.2 | 0 | 0 | 60.9 | 171.9 | 561.8 | 1,020.3 | 99.8 |
| e04d900-r1-20261127T093008 | 51.1 | 2.15 | 41.8 | 0 | 0 | 57.1 | 214.1 | 956.7 | 3,328.6 | 100.0 |
| e04d900-r2-20261127T114935 | 51.1 | 2.60 | 122.5 | 0 | 0 | 58.4 | 252.4 | 956.2 | 2,258.2 | 100.0 |
| e04d900-r3-20261127T130430 | 51.1 | 2.20 | 51.3 | 0 | 0 | 57.0 | 212.1 | 956.6 | 1,277.3 | 100.0 |
| e04d900-r4-20261127T154828 | 51.1 | 2.43 | 167.9 | 0 | 0 | 57.9 | 218.9 | 956.1 | 1,173.3 | 99.9 |
| e04d900-r5-20261127T183231 | 51.1 | 2.11 | 43.9 | 0 | 0 | 56.9 | 253.4 | 956.3 | 3,575.1 | 100.0 |

### Per-run loop rate and diagnostics (all runs)

| Run | Traced | Usable | Cycles (V1) | Cycles per second | V3 reported rate | Read p50 (µs) | Execution p99.9 (µs) | Execution max (µs) | Diagnostics max level |
|---|---|---|---|---|---|---|---|---|---|
| e00-r1-20261127T100727 | yes | yes | 600,966 | 1,000.0 | 1,000.0 | 300.2 | 311.1 | 545.1 | 0 |
| e00-r2-20261127T125132 | yes | yes | 600,985 | 1,000.0 | 1,000.0 | 300.2 | 311.1 | 1,195.1 | 0 |
| e00-r3-20261127T143327 | yes | yes | 600,976 | 1,000.0 | 1,000.0 | 300.5 | 313.0 | 362.0 | 0 |
| e00-r4-20261127T162705 | yes | yes | 600,898 | 1,000.0 | 1,000.0 | 300.4 | 313.2 | 425.4 | 0 |
| e00-r5-20261127T165143 | yes | yes | 600,979 | 1,000.0 | 1,000.0 | 300.2 | 312.8 | 815.0 | 0 |
| e01-r1-20261127T091713 | yes | yes | 600,954 | 1,000.0 | 1,000.0 | 0.48 | 26.1 | 122.6 | 1 |
| e01-r2-20261127T113641 | yes | yes | 600,899 | 1,000.0 | 1,000.0 | 0.59 | 17.2 | 59.5 | 0 |
| e01-r3-20261127T142034 | yes | yes | 600,930 | 1,000.0 | 1,000.0 | 0.60 | 17.3 | 54.4 | 0 |
| e01-r4-20261127T152318 | yes | yes | 600,950 | 1,000.0 | 1,000.0 | 0.53 | 28.3 | 398.4 | 0 |
| e01-r5-20261127T174058 | yes | yes | 600,937 | 1,000.0 | 1,000.0 | 0.49 | 31.7 | 790.7 | 1 |
| e02-r1-20261127T104619 | yes | no | 587,805 | 976.9 | 1,024.9 | 1.17 | 3,768.7 | 16,955.2 | 2 |
| e02-r2-20261127T123909 | yes | yes | 590,249 | 981.2 | 1,004.3 | 0.43 | 3,603.8 | 4,605.7 | 2 |
| e02-r3-20261127T140818 | yes | yes | 586,629 | 973.2 | 1,011.9 | 0.53 | 3,678.1 | 3,940.4 | 2 |
| e02-r4-20261127T151101 | yes | yes | 583,210 | 970.0 | 1,013.3 | 0.53 | 3,735.9 | 14,464.0 | 2 |
| e02-r5-20261127T172833 | yes | no | 593,582 | 986.4 | 998.0 | 0.39 | 2,487.7 | 4,435.2 | 2 |
| e03a-r1-20261127T103324 | yes | yes | 600,883 | 999.9 | 1,000.0 | 0.65 | 17.9 | 54.0 | 1 |
| e03a-r2-20261127T112345 | yes | yes | 600,931 | 999.9 | 1,000.1 | 0.68 | 20.2 | 70.8 | 2 |
| e03a-r3-20261127T133022 | yes | yes | 600,946 | 1,000.0 | 1,000.1 | 0.70 | 17.3 | 50.0 | 2 |
| e03a-r4-20261127T145809 | yes | yes | 600,835 | 999.8 | 1,000.0 | 0.58 | 18.8 | 55.6 | 2 |
| e03a-r5-20261127T175356 | yes | yes | 600,966 | 1,000.0 | 1,000.0 | 0.14 | 14.5 | 42.8 | 1 |
| e03b-r1-20261127T105837 | yes | yes | 602,148 | 1,000.0 | 1,000.0 | 0.32 | 19.1 | 170.2 | 2 |
| e03b-r2-20261127T121416 | yes | yes | 601,001 | 1,000.0 | 1,000.0 | 1.74 | 28.9 | 150.0 | 0 |
| e03b-r3-20261127T134323 | yes | yes | 601,080 | 1,000.0 | 1,000.0 | 1.70 | 31.1 | 191.0 | 0 |
| e03b-r4-20261127T153616 | yes | yes | 600,963 | 1,000.0 | 1,000.0 | 1.55 | 31.2 | 151.2 | 0 |
| e03b-r5-20261127T170438 | yes | yes | 600,931 | 1,000.0 | 1,000.0 | 0.37 | 21.7 | 117.3 | 2 |
| e04d1500-r1-20261127T095445 | yes | yes | 300,404 | 500.0 | 500.0 | 1,500.2 | 1,517.8 | 2,024.7 | 2 |
| e04d1500-r2-20261127T122630 | yes | yes | 300,434 | 500.0 | 500.0 | 1,500.2 | 1,513.8 | 1,967.2 | 2 |
| e04d1500-r3-20261127T135536 | yes | yes | 300,389 | 500.0 | 500.0 | 1,500.2 | 1,514.0 | 1,874.2 | 2 |
| e04d1500-r4-20261127T161425 | yes | yes | 300,416 | 500.0 | 500.0 | 1,500.2 | 1,514.1 | 3,242.9 | 2 |
| e04d1500-r5-20261127T181951 | yes | yes | 300,383 | 500.0 | 500.0 | 1,500.2 | 1,514.2 | 2,309.7 | 2 |
| e04d500-r1-20261127T102027 | yes | yes | 600,951 | 999.9 | 999.9 | 500.2 | 517.6 | 1,017.7 | 2 |
| e04d500-r2-20261127T111052 | yes | yes | 600,934 | 1,000.0 | 1,000.0 | 500.2 | 511.2 | 3,453.2 | 0 |
| e04d500-r3-20261127T131724 | yes | yes | 600,966 | 1,000.0 | 1,000.0 | 500.2 | 514.4 | 681.8 | 1 |
| e04d500-r4-20261127T160126 | yes | yes | 600,977 | 1,000.0 | 1,000.0 | 500.2 | 514.4 | 633.5 | 0 |
| e04d500-r5-20261127T180654 | yes | yes | 600,996 | 999.9 | 1,000.0 | 500.2 | 516.0 | 961.8 | 2 |
| e04d900-r1-20261127T093008 | yes | yes | 601,115 | 999.6 | 999.8 | 900.2 | 911.6 | 3,212.2 | 2 |
| e04d900-r2-20261127T114935 | yes | yes | 600,833 | 999.7 | 999.8 | 900.2 | 911.1 | 2,206.0 | 2 |
| e04d900-r3-20261127T130430 | yes | yes | 600,746 | 999.6 | 999.8 | 900.2 | 911.6 | 1,224.9 | 2 |
| e04d900-r4-20261127T154828 | yes | yes | 600,831 | 999.6 | 999.8 | 900.2 | 911.9 | 1,120.9 | 2 |
| e04d900-r5-20261127T183231 | yes | yes | 600,795 | 999.7 | 999.8 | 900.2 | 910.3 | 3,522.8 | 2 |
| o1-r1-20261127T094302 | no | yes | 599,992 | 1,000.0 | 1,000.2 | 0.60 | 27.3 | 291.4 | 2 |
| o1-r2-20261127T120234 | no | yes | 599,993 | 1,000.0 | 1,000.3 | 0.58 | 32.1 | 286.8 | 2 |
| o1-r3-20261127T144627 | no | yes | 600,000 | 1,000.0 | 1,000.0 | 0.58 | 19.0 | 275.0 | 0 |
| o1-r4-20261127T164000 | no | yes | 600,000 | 1,000.0 | 1,000.0 | 0.57 | 17.2 | 52.6 | 0 |
| o1-r5-20261127T171650 | no | yes | 600,000 | 1,000.0 | 1,000.0 | 1.17 | 19.0 | 65.9 | 0 |

### Per configuration (usable runs; median and range across runs; worst case of every run)

| Case | Runs | Usable | Wakeup p50 (µs) | Sched. delay p99.9 (µs) | Release lag p99.9 (µs) | Release lag max per run (µs) | Misses (sum) | Known outcomes (sum) | Runs with misses | Dropped releases (sum) | Waits > 500 µs (sum) | Episodes (sum) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| e00 | 5 | 5 | 53.6 (52.2–53.7) | 6.03 (3.83–6.34) | 66.5 (61.4–68.9) | 180.5, 301.5, 159.4, 846.8, 180.5 | 2 | 3,000,002 | 2 | 2 | 0 | 0 |
| e01 | 5 | 5 | 52.4 (52.3–52.5) | 5.45 (3.66–7.59) | 67.4 (60.9–67.8) | 380.4, 162.4, 160.4, 374.2, 468.4 | 0 | 3,000,002 | 0 | 0 | 0 | 0 |
| e02 | 5 | 3 | 53.9 (52.4–54.1) | 2,672.1 (2,605.1–2,730.1) | 2,727.7 (2,659.3–2,785.8) | 9,121.6, 9,172.5, 6,442.5 | 26,283 | 1,754,696 | 3 | 45,308 | 16,063 | 11,027 |
| e03a | 5 | 5 | 2.10 (1.38–3.67) | 4.98 (4.16–6.03) | 13.7 (9.99–15.8) | 3,655.2, 2,933.4, 3,111.9, 3,627.9, 3,819.1 | 154 | 2,999,746 | 5 | 254 | 162 | 54 |
| e03b | 5 | 5 | 2.39 (1.64–2.98) | 7.82 (6.90–8.97) | 15.5 (13.4–17.1) | 3,809.9, 56.2, 63.8, 52.1, 3,812.6 | 7 | 3,000,001 | 2 | 13 | 9 | 3 |
| e04d500 | 5 | 5 | 53.5 (52.4–53.6) | 4.89 (4.78–6.07) | 63.2 (60.9–68.7) | 179.8, 196.8, 404.8, 270.9, 171.9 | 110 | 2,999,891 | 3 | 112 | 0 | 0 |
| e04d900 | 5 | 5 | 51.1 (51.1–51.1) | 2.20 (2.11–2.60) | 57.1 (56.9–58.4) | 214.1, 252.4, 212.1, 218.9, 253.4 | 882 | 2,998,921 | 5 | 1,084 | 0 | 0 |
| e04d1500 | 5 | 5 | 54.3 (51.4–54.7) | 9.27 (5.53–9.88) | 98.7 (66.8–101.7) | 182.9, 167.8, 409.7, 194.9, 163.7 | 1,499,994 | 1,499,994 | 5 | 1,500,001 | 0 | 0 |
| o1 | 5 | 5 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |

<!-- end of generated tables -->

## Limits
- **One machine, under the conditions above.** Nothing here transfers to other machines, PREEMPT_RT, isolated or pinned CPUs, a logged-in desktop, a connected display or cable, or embedded boards.
- **Mock hardware, one joint.** The read delay is a CPU busy-wait, not bus I/O. A real driver may sleep or poll instead, which gives up the CPU and changes the scheduling picture. Nothing here says anything about sensors, buses or actuation.
- **Core type was not controlled** (see above).
- **Pre-freeze observations.** Development runs had already shown the wakeup offset of about 50 µs from timer slack, mostly shallow idle requests, drops under load, and ERROR on jitter alone. The thresholds were left as first written.
- **Exploratory findings** come from development runs taken after the formal session, to explain it. They were not part of the protocol.
- **Kernel source.** Kernel excerpts are from Ubuntu's tag `Ubuntu-7.0.0-44.44`. The test machine runs the noble HWE build `7.0.0-44.44~24.04.1`, whose own source tree could not be read (HTTP 403). It is assumed to be built from the same source, as HWE kernels are. Where Ubuntu's changes touch the files quoted, they don't affect the quoted logic (EVIDENCE.md, "Sources").
- **Finite runs.** Every worst case is an observation.

## After the formal analysis
The hypotheses, definitions and verdict rules (protocol.md) were fixed before the first formal run and were not changed. Since then:
- **Added:** the cycle accounting (section "Cycle accounting"), which counts cycles the original analysis could not see. No verdict changed.
- **Explained:** exploratory runs after the formal session, labelled [X] and never used for a formal number (EVIDENCE.md).
- **Corrected:** reported values and wording, re-checked against the raw data. No verdict changed.
- **Figures:** the figure code changed for presentation only; the analysis outputs it reads did not (figures/README.md).
