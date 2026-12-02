# Study 001 — The Anatomy of a Millisecond

**What actually happens inside a 1 kHz ROS 2 control loop on an ordinary laptop?**

**Status:** complete. Data collection is closed, and the results have been reviewed against the raw data. The raw captures stay private; this directory holds the method, the code, per-run summaries, figures and one sanitized trace excerpt of a stall.

## The question
Setting `update_rate: 1000` in ros2_control asks for a 1 kHz loop. It doesn't say how late each cycle starts, whether it finishes within its millisecond, or what the built-in statistics would tell you if it didn't. This study measures every cycle of an unmodified ros2_control loop. The setup is one stock Ubuntu laptop, one mock joint, and three variables: CPU load, scheduling policy, and a slow hardware read.

## Takeaway
A configured rate is a request, and a real-time priority is a request too. On this laptop:
- under the default policy, the median wakeup is 52.4 µs late, mostly the kernel's 50 µs default timer slack;
- under load with the default policy, 1.1–1.8 % of the cycles with a known outcome missed their deadline (18–28 per run unknown);
- with real-time priority on an idle machine, the loop still missed 10–57 deadlines per 10 minutes, where the default-policy loop had zero observed misses. Follow-up tracing identified a non-preemptible graphics-driver firmware-loading path that reproduced the characteristic multi-millisecond stalls.

The built-in diagnostics warn on jitter since start-up, not on missed deadlines.

## Findings
All findings are from the formal session (45 runs of 10 minutes), unless marked exploratory. Values are medians across runs, with per-run ranges.

| | Result |
|---|---|
| **Timer slack** (H1b, supported) | Median wakeup latency at idle: 52.4 µs under the default policy, 2.1 µs with `SCHED_FIFO`. Ordinary threads get 50 µs of timer slack; real-time threads get none. |
| **Load, default policy** (H2, not supported) | The median did not improve (53.9 µs). The p99.9 scheduling delay grew 490× (5.4 → 2,672 µs). 1.1–1.8 % of the cycles with a known outcome missed (18–28 per run unknown), and about 11,300–17,900 releases per run were skipped (RESULTS, "Cycle accounting"). The loop ran at 970–981 Hz while ros2_control reported 1,004–1,013 Hz. |
| **Load, real-time priority** (H3, supported) | p99.9 release lag of 15.5 µs loaded vs 13.7 µs idle. But two loaded runs had single 3.8 ms stalls. |
| **Idle real-time loop** (unpredicted) | Under `SCHED_FIFO` on an idle machine, the loop missed 10–57 deadlines per run (154 in total); the default-policy loop had zero observed misses (one cycle per run had an unknown outcome). Every miss fell in a 3-wait episode: 54 episodes, 162 long waits. A kernel worker held the loop's CPU in 53 episodes, gnome-shell in one. Follow-up (exploratory) tracing identified the i915 driver reloading display firmware with preemption disabled, which reproduced the stalls; the formal traces cannot name the work item. |
| **Slow read** (H4, not supported) | At 1500 µs, everything is visible: every known outcome was a miss, 500 Hz, and ERROR. At 900 µs, the misses are close calls (0.03 % of cycles), yet the status warned anyway, on jitter. At 500 µs, 3 of 5 runs missed. The likely cause is a kernel worker every 2 s, matched by signature; exploratory traces name the Ethernet driver's watchdog, on a port with no cable. |
| **Built-in diagnostics** | The rate is a mean of 1/interval, biased high by jitter. The statistics accumulate since start-up. The status warns on rate standard deviation. Three runs with misses never warned; three runs without misses did. |

![Release-lag tails, one line per run](figures/ccdf_release_lag.svg)

*Release lag (start minus scheduled release), one line per run, log–log. Default-policy lines start near 52 µs, mostly timer slack. The loaded default-policy runs leave the idle ones at 2–4 % of cycles. FIFO lines start within a few µs, but every idle FIFO run ends in multi-millisecond stalls. Captions and caveats: `figures/README.md`.*

## Limits
- One laptop (Intel Core Ultra 7 165U), Ubuntu 24.04.5 with its stock kernel `7.0.0-44-generic`, not PREEMPT_RT.
- Desktop logged out, display off, on AC power.
- Mock hardware; the slow read is a CPU busy-wait.
- Core type was not controlled.
- Traced runs showed 28 % higher p99 start-interval jitter than untraced runs. Their background disturbances differed, so this is an observed difference, not an isolated estimate of tracing's cost; every kernel-trace result carries that flag.
- Each worst case is an observation from a finite run, not a bound.
- Nothing here transfers to other machines, kernels, session states or embedded boards.

The full list is in [RESULTS.md](RESULTS.md#limits).

## Where to look
| File | What it answers |
|---|---|
| [RESULTS.md](RESULTS.md) | The technical record: setup, matrix, verdicts with their rules, instrument checks, per-run tables, exclusions, unresolved observations, amendments. |
| [EVIDENCE.md](EVIDENCE.md) | Why: the public source code behind each explanation, with versions and line numbers, and the exploratory runs that tested it. |
| [protocol.md](protocol.md) | The hypotheses, definitions and verdict rules, frozen on 2026-11-27 before the first formal run. |
| [REPRODUCE.md](REPRODUCE.md) | How the study was run, step by step, with the system changes it needs and their rollback. Your machine will differ; expect different numbers. |
| [data/](data/README.md) | Per-run and per-configuration tables (CSV/JSON), the cycle accounting, the separate cross-check, the raw-data inventory with checksums, and [one real stall](data/excerpts/README.md) as a sanitized kernel-trace excerpt. |
| [figures/](figures/README.md) | The figures, with captions, selection rules and caveats. |

**About protocol.md:** it is published exactly as frozen, so its hash still matches. Where it cites NOTES.md or PLAN.md, those are the study's private lab notebook and plan; the evidence they hold for the protocol (how the loop sleeps, the controller manager's overrun rule) is in EVIDENCE.md, sections 3 and 5. <!-- private-ref: explained --> The exploratory trace wrappers `harness/s001-trace-x` and `harness/s001-trace-g` are also published byte-identical, because each exploratory run recorded their SHA-256; the notebook they cite is summarized in EVIDENCE.md, section 6.

## Code
| Path | Content |
|---|---|
| `ros/timing_probe_hardware` | the mock hardware plugin that records V1 (record format: `FORMAT.md`) |
| `ros/study001_bringup` | launch files, controller and URDF configuration |
| `harness/` | run and session scripts, the manifest, the root-owned trace wrappers, their tests |
| `analysis/` | the analysis package (`study001_analysis`), tests, the separate cross-check, the inventory script, exploratory scripts |

## The article
The reader-facing article is published on *[Beyond the Demo](https://beyond-the-demo.com)*, separately from this repository, and will be linked here when it is published. It may simplify, but it must not contradict RESULTS.md.
