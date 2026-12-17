# Study 004 — What Is the State of a Robot?

**Which joint measurements belong together, and which should each consumer use?**

**Status:** complete. The protocol was frozen on 2026-12-16, before the formal run, and an independent repeat matched the formal run byte for byte. The arm, its motion, the delivery schedules and the camera observations are simulated and synthetic: these are not measurements of hardware, a network or a middleware. Every formal result regenerates from the code in this directory. The directory keeps the study's earlier working title, *One Robot, Multiple Frequencies*, which now belongs to Study 005.

## The question
A simulated SO-101 arm (MuJoCo Menagerie) has three active joints sampled at 1 kHz and a wrist camera that takes 30 pictures a second, each delivered 20 ms after exposure and consumed by a program that checks at 10 Hz. The joints reach the consumer with different delays. The study replays one recorded motion and asks two questions of the same joint history:
- **A:** where is the tip of the arm now?
- **B:** where is a stationary mark on the table, seen by the moving camera?

Each question is answered with three selections from the history: the newest sample of each joint, the latest time all joints share, and the joints interpolated at the image's exposure time.

## Takeaway
In this replay:
- **Equal mean age does not fix the error.** With joint ages 0/5/10, 5/5/5 and 10/5/0 ms, the ranking of tip errors follows which joint moves most.
- **Coherent is not the same as aligned.** The latest common time gives joint values that belong together, but on the matched-A translation it still misses the mark by 2.08 mm; the incoherent newest samples miss by 0.80 mm, because their camera position and orientation errors cancel. With the ages reversed the errors reinforce: 4.29 mm.
- **The two questions need two times.** The image needs the joints at its exposure time, which interpolation from samples that have already arrived reaches to about 1e-4 mm. The same pose used for the tip now costs 1.7–3.9 mm. No selection is best for both questions in any moving segment under any delivery.

## Findings
All from the formal run (run A), phase-0 releases unless stated. Hypotheses H1–H9 are in [PROTOCOL.md](PROTOCOL.md) §9; all nine hold.

| | Result |
|---|---|
| **A: tip** | Uniform, mixed and reversed delivery have the same mean age and different errors: on shoulder-dominant motion mixed is best (0.09547 mm RMS), on wrist-dominant motion reversed is best (0.04456 mm). With only the elbow moving the three coincide (6.1e-6 relative). |
| **B: mark** | Sync newest: 2.67–5.81 mm RMS in the moving segments other than the target-centred orbit. Exposure selection: ~1e-4 mm under every delivery and schedule tested. |
| **Mechanism** | On matched-A, the camera-position and orientation parts of the mark error cancel for mixed delivery (inner product −0.990) and reinforce for reversed (+0.996); the nonlinear residual is at most 1.6 %. |
| **Checks** | Gate bitwise; 360 of 360 frames valid; 0 missing selections; the plan model within 0.65 % in all 680 non-null cells; independent repeat byte-identical in all 9 numerical files. |

## Limits
- One simulated arm, one recorded motion, one servo, one mark and one plane.
- Ideal instantaneous exposure and ideal bearings: no pixel noise, rolling shutter, calibration error or lens model.
- Synthetic, deterministic delivery: no jitter, loss or reordering.
- Replay only: nothing here is a claim about closed loop (Study 005), hardware or other robots.

The full list is in [RESULTS.md](RESULTS.md#6-nulls-negative-results-and-limitations).

## Where to look
| File | What it answers |
|---|---|
| [RESULTS.md](RESULTS.md) | The technical record: verification, results by experiment, mechanism, sensitivity, predictions against results, post-hoc findings, limitations, reproduction. |
| [PROTOCOL.md](PROTOCOL.md) | Inputs, time and event semantics, experiments, predictions and hypotheses, as frozen on 2026-12-16 before the formal run. |
| `formal/` | The core, runner, verdicts, verifier, figures, post-hoc analyses, the prediction derivation, `predictions.json`, tests and the locked environment. |
| `formal/results/run-A/` | Formal evidence: the baseline trace, per-tick and per-release tables, frames, mechanism and sensitivity tables, summary, provenance, `SHA256SUMS`. |
| `formal/results/run-B/` | The independent repeat's `SHA256SUMS` and `provenance.json`. Its numerical files are byte-identical to run A's and are not published again. |
| `formal/results/repeat-verification.json` | Run B compared with run A byte for byte. |
| `formal/results/figures/` | F1–F3, and the frozen script's renders before the F3 annotation was corrected (`v1.0-frozen-script-render/`). |
| `formal/results/posthoc.json` | The post-hoc analyses in RESULTS §5. |
| [companion-tf2/](companion-tf2/README.md) | The matched-A replay through a ROS 2 tf2 buffer, offline. Not formal evidence. |
| `editorial/` | The article's three figures, rendered from run A and the companion; illustrations, not evidence. |
| `scene.py`, `obsbuf.py`, `motion.py`, `sim.py`, `evaluate.py`, `fetch_model.py`, `tests/` | The simulation foundation the formal code imports: scene and kinematics, the clock and selections, the reference motion, the tracking loop, scoring, and the pinned model fetch. |

**About PROTOCOL.md:** the protocol is published exactly as frozen, so `sha256sum PROTOCOL.md` prints the hash recorded in each run's `provenance.json`. It was written before release, so its header says "Publication HOLD" and links to the study's scope and the exploratory pilot's brief, report, predictions, notebook and planning note, which stay private; the formal gate checks the pilot baseline by its hash in `formal/config.json`. <!-- private-ref: explained -->

## Reproduce
See [RESULTS.md §8](RESULTS.md#8-reproduce). MuJoCo reproduces bit for bit only within one version on one architecture; the formal run and its repeat ran with MuJoCo 3.17.0 on aarch64.

## Provenance
- Model: MuJoCo Menagerie `robotstudio_so101`, commit `3abca2e302625cec9429c49806121ea2855cef81`, Apache License 2.0, derived upstream from The Robot Studio's public SO-ARM100 MJCF. `fetch_model.py` downloads it into `third_party/` and checks 26 files against `model.sha256`; upstream files are never edited.
- All motion, delivery schedules and the mark are synthetic. No hardware or external data was used.
