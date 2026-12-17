# Study 004 formal protocol — v1.0

**What Is the State of a Robot?** · A and B only · Private lab · Publication HOLD

**Status.** Frozen when committed. The freeze commit is the one that adds this version; each run records its commit in `formal/results/*/provenance.json`. Scope: [FORMAL-HANDOFF.md](FORMAL-HANDOFF.md), which supersedes the [brief](BRIEF.md).

**Prior evidence.** The exploratory pilot at `289a43f` ([REPORT.md](REPORT.md), [PREDICTIONS.md](PREDICTIONS.md), [NOTES.md](NOTES.md), `results/`) stays unchanged and reproducible. It is prior evidence, not a preregistered formal result. Experiment C is reserved for Study 005 ([STUDY-005-NOTE.md](STUDY-005-NOTE.md)) and is not run here.

**Amendments.** After the freeze nothing changes silently. Amendments go in §12 with the reason, and each says whether it came before or after formal results were seen.

## 1. Question and scope
During one recorded movement, two questions are asked at the same instant:

1. **A.** Where is the tip of the arm now?
2. **B.** Where is the stationary mark that the wrist camera saw?

The study describes which time each answer requires. It keeps two kinds of agreement apart: joint measurements agreeing with one another (coherence), and joints agreeing with the image (alignment). One shared, timestamped history serves both queries.

**Out of scope:**
- closed loop (C);
- hardware;
- image processing (bearings are ideal);
- noise and random jitter;
- out-of-order delivery;
- prediction or extrapolation;
- other robots.

Conclusions are limited to temporal reconstruction on this simulated arm, this recording and this resolution.

## 2. Fixed inputs
| Item | Value |
|---|---|
| Model | MuJoCo Menagerie `robotstudio_so101` at `3abca2e302625cec9429c49806121ea2855cef81` (tree `8b739c94…`, Apache-2.0). `fetch_model.py` fetches it and checks 26 files against `model.sha256`; the run refuses on any mismatch. Upstream files are not edited; local scene changes live in `scene.build_model` (the pilot's code). |
| Joints | Active: shoulder_lift, elbow_flex, wrist_flex. Held by their unchanged servos at LOCK: shoulder_pan 0, wrist_roll −1.5323062, gripper 0. Estimators use the nominal LOCK values, never the measured locked joints. |
| Motion | `motion.build_reference`, as in the pilot. 1 s warm-up, then segments rest, single-elbow, shoulder-dominant, wrist-dominant, target-centred, matched-A, reorient-to-B, matched-B, reorient-home, end; 12 000 ticks. The scored windows are the pilot's: `config.json` `scored_segments`, with the start and end ticks from the reference table. |
| Baseline | `sim.simulate(model, qref)`: fresh feedback, 1 kHz outer loop, KO = 0.3, 1 ms physics. Generated twice per run. **This is the only step that drives the simulated arm.** |
| Frozen trace | The gate (§8) requires: both baseline runs bitwise equal, equal to the pilot baseline `3d17c7380833…`, no stop, 12 000 ticks. The run then writes `baseline_trace.npy.gz` (gzip with mtime 0, float64 columns q[6] qd[6] ctrl[6] force[6] ncon) and reads it back under its trace hash. Every comparison replays that file. |
| Config | `formal/config.json` (frozen with this file). |
| Predictions | `formal/predictions.json`, from `formal/derive_predictions.py` (plan model, §7). |
| Environment | `formal/requirements.lock` (Python 3.10.12, aarch64; MuJoCo 3.17.0, numpy 2.2.6, matplotlib 3.10.9, pytest 9.2.0). MuJoCo reproduces exactly only within one version and one architecture. |

## 3. Time and event semantics
- **Clock.** Integer units of 1/3 µs (`obsbuf`): 1 ms = 3000.
  - Run: the half-open interval [0, 12 s).
  - Joint samples: every 1 ms tick.
  - Exposures: n · 100 000 units (30 Hz, ideal and instantaneous), n = 0 … 359.
  - No drift.
- **Joint delivery.** Sample k of joint j is captured at k ms and arrives a_j ms later. Delivery ages are listed in the table below. There is no pre-start history: the run starts at 0, and scoring starts at 1 s.

  | Delivery | Shoulder | Elbow | Wrist |
  |---|---|---|---|
  | Sync | 0 | 0 | 0 |
  | Mixed | 0 | 5 | 10 |
  | Reversed | 10 | 5 | 0 |

- **Camera delivery.** Frame n arrives at exposure + d_n, where d_n = delays[n mod len(delays)]. Primary: constant 20 ms. Irregular check: 16, 20, 24 ms (frame 0 gets 16). It becomes usable at the first tick at or after arrival. Delivery is in order (checked).
- **Frame counts, kept separate:**
  - exposed: exposure in [0, 12 s);
  - delivered: arrival tick < 12 s;
  - valid: in the field of view, not occluded, inside joint limits, no contact at either bracketing tick;
  - scored: selected at a scored release.

  The pilot enumerated 359 frames (`(n − 1)·3 // 100`) and missed the last one. Here the enumeration is half-open: 360 exposures, last index 359, final delivery tick 11 987 ms (tested).
- **Same-tick order:**
  1. the physics state at t is sampled;
  2. every observation with arrival ≤ t is delivered;
  3. the 10 Hz consumer runs if t is a release.
- **Releases.** phase + k · 100 ms within [1 s, 12 s): 110 releases. A release is scored in the segment containing it: rest has 5, every other scored segment 15. Primary phase: 0. Sensitivity phases: 50, 18 and 88 ms.
- **Frame selection.** The newest frame whose arrival ≤ t. The run asserts that its arrival ≤ t.
- **Selections** (`formal/core.py`). Every selection returns the arrival of each sample it used and asserts that arrival ≤ t.
  - `latest`: each joint's newest delivered sample (represented times may differ).
  - `common`: the latest represented time supported by every joint, min_j(newest capture_j). Each joint is evaluated there; on the 1 ms grid these are exact samples.
  - `exposure`: each joint at the selected frame's exposure time. Off-grid, this is linear interpolation between the two bracketing samples, and **both brackets must have arrived**.
  - Missing data: if a needed sample has not arrived, the joint is reported missing (NaN) and the release is counted under `missing`. Nothing is guessed.
- **Truth.**
  - Current truth at a release is the recorded state at that tick.
  - Exposure truth is the cubic Hermite interpolant of the recorded q and q̇ between the bracketing ticks. Its difference from linear interpolation is reported as a bound.
- **Mark estimator.**
  - The estimator receives the selected joint values (locked joints nominal), the ideal bearing, the camera calibration (the model's camera) and the table plane z = 0. It intersects the bearing ray from the estimated camera pose with the plane.
  - **The true mark location is not an input.** A test replaces it with NaN and the estimate is unchanged.
  - The bearing is generated once per frame, from the exposure-truth camera pose to the mark. This is the only use of the mark position besides scoring.

## 4. Experiments
### 4.1 A — reconstruct the arm (1 kHz diagnostic)
At every tick of each scored segment, five age cases are replayed (ms, shoulder/elbow/wrist):

| Case | Ages |
|---|---|
| Fresh | 0/0/0 |
| Uniform | 5/5/5 |
| Mixed | 0/5/10 |
| Reversed | 10/5/0 |
| Older common time | 10/10/10 |

Each case uses joint values q_j[k − a_j].

**Metrics.** Tool-point position error (mm) and orientation error (mrad, the angle of the relative rotation) against current truth.

**Coherent cases (uniform, older).** Each is also scored against its own historical truth q[k − a]. The tool-position error vector must equal the fresh case's vector at tick k − a bitwise: it is the locked-joint floor.

**Mixed and reversed.** For each state, the minimum Euclidean joint-space distance (rad) to the piecewise-linear path through the whole recorded active-joint trace.
- **Numerical floor:** the same distance for coherent off-grid states, Hermite truth at every off-grid exposure in [1 s, 12 s − 1 ms).
- **Off-path:** a state counts as off-path if its distance exceeds 10 × the floor's maximum.
- The nearest-match lag (ms) is reported.

### 4.2 B — reconstruct the mark
**Grid.** For each delivery (sync, mixed, reversed) and selection (latest, common, exposure), the mark is estimated from the selected frame's bearing.

**Metrics.** Planar error (mm), and its separation into:
- bias: the norm of the mean error vector;
- apparent motion: the RMS deviation from the mean.

**Controls:**
- exact exposure pose: Hermite truth into the estimator, every valid frame;
- the rest segment;
- the frame-delivery view (diagnostic): each valid frame scored at its own delivery tick, every delivery and selection.

**Validity.** Field of view (4:3, fovy 61°), occlusion (`mj_ray`), joint limits and contact are validated on every frame. An invalid frame selected at a release stops the run; feasibility found none.

### 4.3 Primary comparison: paired A and B on the same records
At each phase-0 release, for each delivery and each selection, the **same** selected joint values are scored as:
- A: the tool pose against current truth. The exposure selection is the *historical exposure pose scored against the current tool pose*.
- B: the mark estimate from the selected frame.

Reported by segment:
- sample counts (releases, scored, missing);
- image age;
- mean joint ages;
- maximum inter-joint skew;
- RMS, p95 and peak.

### 4.4 Mechanism check (matched-A, matched-B, phase 0)
For each pair (sync latest; mixed latest and common; reversed latest and common), the signed planar mark error is decomposed relative to the estimate from the true exposure pose:
- **combined:** estimated camera position and estimated orientation;
- **position part:** estimated position, true orientation;
- **orientation part:** true position, estimated orientation;
- **nonlinear residual:** combined − position − orientation.

Reported:
- the RMS of each part;
- the signed mean x of each part;
- the normalized inner product E[pos·rot] / (rms pos · rms rot). It is not a correlation (means are not removed), and it is undefined when either part's RMS is below 1e-6 mm.
- whether the parts cancel (combined < the larger part) or reinforce.

RMS magnitudes are never added.

The handoff's analytical expectations for matched-A are 0.80 mm (mixed latest), 2.08 mm (common) and 4.29 mm (reversed latest). They are context, not acceptance criteria.

### 4.5 Sensitivity (decided here; kept separate from the primary results)
1. **Consumer phase +50 ms.** The whole primary grid.
2. **Irregular camera delay 16/20/24 ms** against constant 20 ms, at phases **18 ms** and **88 ms**, the whole grid.

**Phase choice.** Feasibility (schedules only) found the selected frame differs between the two delay schedules only at phases 16–19 and 87–90 ms. The two frozen phases sit inside those ranges and go in opposite directions:
- at 18 ms the irregular schedule delivers a newer frame (image age 18 ms against 51.3 ms);
- at 88 ms an older one (54.7 ms against 21.3 ms).

**Disclosed design property.** The delay sequence has period 3 frames = 100 ms, the consumer's period. Each release therefore sees the same position in the sequence: at a fixed phase the irregularity acts as a constant offset in selected image age. This is not a test of jitter.

## 5. Exclusions
- **Frames:** invalid frames are counted and excluded; feasibility found 0 of 360.
- **Selections:** a selection with a missing sample is counted and not scored.
- **Segments:** warm-up, reorient-to-B, reorient-home and end are not scored. Frames exposed there are still counted.
- Nothing else is excluded.

## 6. Numerics and tolerances
- **Exact:** integers (ticks, counts, ages).
- **Bitwise:** the gate and the bitwise equalities in §9.
- **Exposure floor:** exposure-selection B error ≤ 1e-3 mm. Exact-exposure reconstruction ≤ 1e-9 m.
- **Locked-joint floor:** the fresh-case tool error is reported as a floor. It comes from the measured locked joints differing from nominal by ≤ 1.7 µrad.
- **Statistics:**
  - RMS: √(mean x²).
  - p95: nearest rank, sorted value number ⌈0.95 n⌉; for n = 15 this is the maximum.
  - Peak: the maximum.
  - No significance tests: the runs are deterministic.
- **Plan-model deviations:** relative, flagged above 10 %, never pass/fail. Values below 1e-3 mm are not compared relatively.
- **Rankings:** tested only for pairs that the plan model separates by ≥ 2 % (relative to the smaller value). Nearer pairs are reported as untested near ties.
- **Repeat:** every numerical output must be byte-identical (§10).
- **Report precision:** tables use 4 significant figures; machine-readable outputs keep full precision.

## 7. Predictions (written before any formal comparison)
`formal/derive_predictions.py` reads no trace. Its plan model:
- the arm is exactly at q_ref, with locked joints nominal;
- linear between ticks;
- schedules in closed-form integer arithmetic, independent of `core`'s buffers. A test checks that `core` selects the same frame at every tick and the same represented times.

It shares the scoring functions with the run. Full output: `formal/predictions.json`.

**Where these predictions come from.**
- The formal baseline is bitwise the pilot's baseline (feasibility). Conditions the pilot already ran are therefore **reproductions**: A at 1 kHz; B with sync and mixed delivery at phases 0 and 50 for all three selections.
- **Made after the pilot and not seen on the measured trace before this freeze:**
  - B and the paired A with reversed delivery;
  - A at the 10 Hz releases for all selections;
  - the mechanism decomposition;
  - the irregular-delay check;
  - frame 359;
  - the off-path distance prediction.
- Checks before the freeze ran only on the plan trace (`--smoke-plan`), never on the simulated baseline.

### 7.1 A at 1 kHz: tool position RMS (mm) / orientation RMS (mrad), plan model
| Case | Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|---|
| Uniform | 0.5801 / 2.227 | 0.4917 / 2.227 | 0.4553 / 3.118 | 0.2614 / 1.866 | 0.4454 / 0 | 0.4454 / 0 |
| Mixed | 0.5801 / 2.227 | 0.0954 / 0.7127 | 0.9174 / 5.879 | 0.7245 / 0.5446 | 1.207 / 7.091 | 1.012 / 6.014 |
| Reversed | 0.5801 / 2.227 | 0.9698 / 5.166 | 0.04458 / 0.3563 | 0.8339 / 4.172 | 0.9882 / 7.091 | 0.7645 / 6.014 |
| Older | 1.160 / 4.454 | 0.9832 / 4.454 | 0.9104 / 6.235 | 0.5228 / 3.731 | 0.8907 / 0 | 0.8907 / 0 |

Off-path distance, mixed and reversed (RMS, mrad):

| Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|
| 0 | 1.467 | 0.7875 | 4.685 | 4.825 | 3.997 |

### 7.2 Primary, phase 0: A tool position RMS (mm) and B mark RMS (mm), plan model
| Delivery | Selection | A single-elbow | A shoulder-dominant | A wrist-dominant | A target-centred | A matched-A | A matched-B | B single-elbow | B shoulder-dominant | B wrist-dominant | B target-centred | B matched-A | B matched-B |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Sync | latest = common | 0 | 0 | 0 | 0 | 0 | 0 | 4.527 | 2.669 | 5.804 | 2e-6 | 2.965 | 2.965 |
| Any | exposure | 3.862 | 3.273 | 3.031 | 1.740 | 2.965 | 2.965 | 0 | 0 | 0 | 0 | 0 | 0 |
| Mixed | latest | 0.5803 | 0.0954 | 0.9175 | 0.7247 | 1.207 | 1.012 | 3.849 | 2.838 | 4.090 | 0.149 | 0.7981 | 1.026 |
| Mixed, reversed | common | 1.160 | 0.9834 | 0.9106 | 0.5229 | 0.8909 | 0.8909 | 3.170 | 1.869 | 4.064 | 2e-6 | 2.077 | 2.077 |
| Reversed | latest | 0.5803 | 0.9700 | 0.04459 | 0.8341 | 0.9884 | 0.7646 | 3.849 | 1.702 | 5.777 | 0.149 | 4.290 | 4.044 |

Image age at every phase-0 release: 33.33 ms.

### 7.3 Mechanism, phase 0 (RMS mm; inner product)
| Segment | Pair | Combined | Position | Orientation | Residual | Inner product |
|---|---|---|---|---|---|---|
| Matched-A | mixed latest | 0.7981 | 2.380 | 1.629 | 0.01228 | −0.990 (cancel) |
| Matched-A | reversed latest | 4.290 | 2.664 | 1.630 | 0.01229 | +0.996 (reinforce) |
| Matched-A | common (mixed = reversed) | 2.077 | 2.077 | 0 | 0 | undefined |
| Matched-A | sync latest | 2.965 | 2.965 | 0 | 0 | undefined |
| Matched-B | mixed latest | 1.026 | 2.379 | 1.382 | 0.00867 | −0.991 (cancel) |
| Matched-B | reversed latest | 4.044 | 2.665 | 1.382 | 0.00867 | +0.996 (reinforce) |
| Matched-B | common, sync latest | as matched-A | | 0 | 0 | undefined |

Reference camera paths: the matched-A and matched-B centres agree within 1.1e-11 mm. The optical-axis depression is 75.96° and 85.96°.

### 7.4 Sensitivity: matched-A B RMS (mm) and wrist-dominant sync latest
| View | Image age (ms) | Matched-A sync latest | Matched-A mixed latest | Matched-A common | Matched-A reversed latest | Wrist-dominant sync latest |
|---|---|---|---|---|---|---|
| Phase 50 | 50 | 4.439 | 2.267 | 3.556 | 5.758 | 8.698 |
| Phase 18, constant | 51.33 | 4.557 | 2.385 | 3.674 | 5.877 | 8.930 |
| Phase 18, irregular | 18 | 1.603 | 0.6412 | 0.7128 | 2.931 | 3.136 |
| Phase 88, constant | 21.33 | 1.899 | 0.3753 | 1.009 | 3.227 | 3.716 |
| Phase 88, irregular | 54.67 | 4.849 | 2.680 | 3.968 | 6.167 | 9.505 |

Exposure-selection B error is 0 (plan) in every view.

## 8. Verification
**Before the freeze.**
- Tests in `formal/tests` on analytical fixtures:
  - half-open enumeration (360 frames, index 359, tick 11 987 ms);
  - a frame arriving after the run is exposed but not delivered;
  - cyclic delays;
  - no undelivered frame or sample is ever selected;
  - a missing bracket is reported, not guessed;
  - common is bitwise equal for mixed and reversed;
  - the estimator never reads the mark;
  - the decomposition closes;
  - Hermite truth matches the pilot's definition;
  - nearest-rank p95;
  - the robust rotation angle;
  - verdict rules;
  - the trace file is byte-deterministic and hash-checked;
  - `core` schedules equal the independent derivation.
- The pilot tests stay green.
- The runner was exercised end to end on the plan trace only.

**In the run (gate).**
- Model checksums.
- Baseline repeat bitwise; equal to the pilot baseline; no stop; 12 000 ticks; frozen trace read back under its hash.

**In the run (checks).**
- Frame counts.
- No missing selections at any release.
- Exact-exposure reconstruction.
- Locked-joint floor.
- Common against its represented truth.
- Exposure selection against Hermite truth.
- The bitwise equalities of §9.
- Measured matched-A and matched-B camera-path differences (reported).

## 9. Hypotheses and frozen verdict rules (`run_formal.verdicts_all`)
Each hypothesis has one verdict, *holds* or *fails*. A failed prediction is reported where its hypothesis is reported, with the same prominence.

- **H1 (equal mean age is not enough; pilot reproduction).**
  - At 1 kHz, for each moving segment, the measured tool-position RMS ranking of uniform, mixed and reversed matches every plan-decided pair of §7.1.
  - Single-elbow spread (max/min − 1) ≤ 1 %.
  - Older < mixed on matched-A and matched-B.
- **H2 (coherent configurations are true historical states).**
  - Uniform and older equal the fresh-case floor at their represented tick, bitwise, in every scored segment.
  - Common at every phase-0 release equals the fresh floor at its represented tick, bitwise.
  - Exposure selection against Hermite exposure truth ≤ 1e-3 mm.
- **H3 (incoherent states were never visited).**
  - For mixed and reversed, the fraction of states above 10 × floor is ≥ 0.5 in shoulder-dominant, wrist-dominant, target-centred, matched-A and matched-B.
  - It is < 0.5 in rest and single-elbow.
- **H4 (the image needs its exposure time).**
  - Exposure-selection B peak ≤ 1e-3 mm in every segment, delivery and view (primary, phase 50, both irregular phases, both schedules).
  - Rest B peak ≤ 1e-3 mm for every selection.
  - Exact-exposure reconstruction ≤ 1e-9 m.
  - Exposure selections are bitwise identical across the three deliveries.
- **H5 (nulls).**
  - Sync latest = sync common, bitwise.
  - Mixed common = reversed common, bitwise.
  - Target-centred B RMS ≤ 0.01 mm for coherent selections (sync latest, sync common, mixed common, reversed common), and > 0.05 mm for mixed and reversed latest.
  - |matched-A / matched-B − 1| ≤ 1 % for coherent selections, and > 1 % for mixed and reversed latest.
- **H6 (paired: no single selection answers both questions).** Checked in every (delivery, moving segment) cell, phase 0:
  - the A-best selection is not exposure;
  - the B-best selection is exposure. In target-centred, where coherent selections are invisible (H5), only exposure B ≤ 1e-3 mm is required.
  - for mixed and reversed delivery, the latest-vs-common rankings for A and for B match every plan-decided pair of §7.2.
- **H7 (mechanism).** On matched-A and matched-B:
  - mixed latest: the parts cancel (inner product < −0.5 and combined < the larger part), with residual ≤ 5 % of combined;
  - reversed latest: they reinforce (inner product > +0.5 and combined > the larger part), with residual ≤ 5 %;
  - coherent pairs: orientation part ≤ 5 % of position part.
- **H8 (phase 50).**
  - Every image age is exactly 50 ms.
  - B RMS at phase 50 > phase 0 for sync latest and for mixed common, in every moving segment except target-centred.
- **H9 (irregular delay).**
  - Image ages exactly: at 18 ms, 18 irregular and 51.33 constant; at 88 ms, 54.67 irregular and 21.33 constant.
  - In every moving segment except target-centred, sync-latest B RMS is lower under whichever schedule gives the younger image.

Magnitudes against §7 are reported with their deviations, with flags above 10 %. They are not part of the verdicts.

## 10. Execution and reproducibility
1. **Freeze commit:** this protocol; `formal/` (config, core, verdicts, derivation, predictions.json, feasibility.py and feasibility.json, runner, figures, verifier, tests, requirements.lock); NOTES entries; manifest rows. Push the private branch.
2. **Run A**, from the clean freeze commit: `.venv/bin/python formal/run_formal.py --out formal/results/run-A`. It refuses a dirty study tree and runs the gate first.
3. **Run B**, an independent repeat:
   - a separate `git worktree` checkout of the same commit;
   - its own model fetch, verified against `model.sha256`;
   - a fresh process and the same locked environment;
   - output to its own directory, then copied to `formal/results/run-B`.
4. **Verify:** `formal/verify_repeat.py formal/results/run-A formal/results/run-B --report formal/results/repeat-verification.json`. Every file in SHA256SUMS must be byte-identical. `provenance.json` is compared separately.
5. **Figures** from run A (`formal/figures_formal.py`), then RESULTS.md, the evidence commit and a push of the private branch only.

## 11. Reporting
Each finding carries a label:
- **schedule:** a function of event timing only;
- **geometry:** depends on this arm, camera and mark;
- **this recording:** depends on this motion and servo response.

The plan model and handoff expectations are labelled analytical. Replay results are labelled as simulation with synthetic delivery and ideal bearings. Nothing here is a claim about closed loop, hardware, image processing, noise or other robots.

---
## 12. Amendment log (after the freeze)
Everything above is frozen v1.0; appending here changes this file's hash by design.

| # | Date | Change | Before or after results | Does not change | Reason |
|---|---|---|---|---|---|
