# Study 004 formal results — A and B

**What Is the State of a Robot?**

**Status.** Formal replay under [PROTOCOL.md](PROTOCOL.md) v1.0, frozen at `89e89604ab24530154ee8b26beafa55f392397bb`.
- Data: simulated SO-101, synthetic delivery schedules, ideal bearings. **Synthetic: not hardware evidence.**
- Scope: A and B only. C was not run; it is reserved for Study 005.
- A ROS 2 tf2 companion replays matched-A outside the formal verdicts: [companion-tf2/](companion-tf2/README.md).

## 1. Verification status
| Check | Result |
|---|---|
| Model | 26 files match `model.sha256` at `3abca2e`; fetched again in the run-B worktree |
| Tests | 28 formal tests pass at the freeze commit and again in the run-B worktree; 26 pilot tests pass at the freeze commit |
| Gate | Baseline repeat bitwise equal; equal to the pilot baseline `3d17c7380833…`; no stop; 12 000 ticks; no contact. Frozen trace file sha256 `f633a569…`, read back under its trace hash. |
| Frames | Exposed 360, delivered 360, valid 360, last index 359, final delivery tick 11 987 ms. The irregular schedule also gives 360/360/360. 95 phase-0 releases scored (rest 5, the others 15 each); 0 missing selections. |
| Arrival | Every selection asserts that each sample, each interpolation bracket and the selected frame had arrived; no assertion fired |
| Run A | From the clean freeze commit; 31.4 s |
| Run B | Separate `git worktree` of the same commit, fresh model fetch, fresh process, same locked environment |
| Repeat | All 9 numerical outputs **byte-identical** (`formal/results/repeat-verification.json`, passed). Only `argv` and `out` differ in provenance. |
| Verdicts | H1–H9 all **hold** |
| Prediction magnitudes | 680 compared cells with a non-null plan value: max relative deviation **0.65 %**, median 0.07–0.10 %. 82 flags were raised, all at cells whose planned value is near zero (≤ 2e-6) (§5.1). |

**Numerical tolerances.**
- *Bitwise:* the gate; sync latest = common; mixed common = reversed common; exposure selections identical across deliveries; coherent cases equal to the fresh floor at their represented tick.
- *Floors:*
  - locked-joint floor (measured locked joints against nominal): tool ≤ 3.3e-5 mm, ≤ 0.0018 mrad;
  - exposure interpolation floor (linear brackets against Hermite truth): mark ≤ 2.5e-4 mm in every view, threshold 1e-3;
  - joint-path floor: max 0.32 µrad;
  - exact-exposure reconstruction: 5.6e-17 m.
- *Disagreements:* none between runs. Against the plan model, see §5.1.

## 2. What each answer requires (the finding in one table)
| Question | Needs | Measured cost of the wrong choice (phase 0, RMS) |
|---|---|---|
| A: where is the tool now? | The newest coherent state. With fresh sync delivery, the newest sample of each joint is coherent and at the floor. | The image's exposure pose (33.3 ms old) scored against the current tool: **1.74–3.87 mm** and up to 20.8 mrad |
| B: where is the mark? | The joints **at the image's exposure time**, interpolated from arrived brackets: floor ~1e-4 mm under every delivery | Newest joints with sync delivery: **2.67–5.81 mm** in the moving segments other than the target-centred orbit, where it is 0.0017 mm; latest common time: up to 4.07 mm; incoherent newest samples: up to 5.78 mm |

**Two kinds of agreement.** The study keeps two properties apart:
- *Coherence:* the joints agree with one another. Sync latest and every common selection are coherent.
- *Alignment:* the joints agree with the image. Only the exposure selection is aligned.

A coherent state can still be wrong for the image: common at matched-A gives 2.08 mm. An incoherent state can happen to beat a coherent one: mixed latest at matched-A gives 0.80 mm.

**One shared history serves both questions.** Each query reads it at a different time. No single selection is best for both questions in any moving segment under any delivery (H6).

## 3. Results by experiment

### 3.1 A: reconstruct the arm (1 kHz diagnostic; replay)
Tool position RMS (mm) / orientation RMS (mrad), every tick of each segment:

| Case (s/e/w ms) | Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|---|
| Fresh 0/0/0 | 1.9e-5 / 0.0015 | 2.0e-5 / 0.0015 | 1.8e-5 / 0.0015 | 2.3e-5 / 0.0016 | 2.6e-5 / 0.0017 | 2.1e-5 / 0.0014 |
| Uniform 5/5/5 | 0.5806 / 2.229 | 0.4921 / 2.230 | 0.4555 / 3.120 | **0.2616** / 1.868 | **0.4456** / 0.0037 | **0.4456** / 0.0036 |
| Mixed 0/5/10 | 0.5806 / 2.229 | **0.09547** / 0.7131 | 0.9179 / 5.882 | 0.7251 / 0.5461 | 1.208 / 7.095 | 1.013 / 6.018 |
| Reversed 10/5/0 | 0.5806 / 2.229 | 0.9707 / 5.172 | **0.04456** / 0.3563 | 0.8345 / 4.178 | 0.9891 / 7.099 | 0.7652 / 6.021 |
| Older 10/10/10 | 1.161 / 4.457 | 0.9841 / 4.459 | 0.9109 / 6.239 | 0.5231 / 3.735 | 0.8911 / 0.0065 | 0.8912 / 0.0064 |

**Single-joint control.** Only the elbow moves, so the three equal-mean cases differ by 6.1e-6 relative (F1).

**Equal-mean reversal** (F2):
- shoulder-dominant: mixed is best;
- wrist-dominant: reversed is best;
- target-centred and both matched paths: uniform is best.

Every plan-decided pair holds (H1). The older coherent case (10/10/10) beats mixed on both matched paths. The mixed and reversed cases also have the largest orientation errors there: 6–7 mrad against ≤ 0.007 mrad for the coherent cases.

**Coherence (H2).**
- Uniform and older equal the fresh floor at their represented tick, bitwise, in every segment.
- Common at every release equals the fresh floor bitwise.
- Exposure selections are within 7.7e-5 mm of Hermite exposure truth.

**Off the recorded path (H3).** Mixed and reversed states lie off the recorded path at 1 ms resolution. Floor max 0.32 µrad (220 coherent off-grid states).

| | Rest | Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|---|---|
| Mixed: distance RMS (mrad) / fraction > 10 × floor | 0 / 0 | 2.0e-4 / 0 | 1.468 / 0.789 | 0.719 / 0.782 | 4.688 / 0.815 | 4.829 / 0.817 | 4.000 / 0.814 |
| Reversed | 0 / 0 | 2.0e-4 / 0 | 1.419 / 0.783 | 0.788 / 0.793 | 4.672 / 0.811 | 4.814 / 0.813 | 3.980 / 0.811 |

These figures hold for this recording at a 1 ms path resolution. A discrete trace cannot show that a configuration never occurred, only that none of its recorded samples is close to it.

### 3.2 B: reconstruct the mark (phase-0 releases; replay)
Mark RMS / peak (mm):

| Delivery | Selection | Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|---|---|
| Sync | latest = common | 4.532 / 8.127 | 2.674 / 4.761 | 5.806 / 10.36 | 0.00174 / 0.00449 | 2.964 / 5.154 | 2.964 / 5.154 |
| Mixed | latest | 3.853 / 6.877 | 2.842 / 5.057 | 4.092 / 7.235 | 0.1492 / 0.3297 | **0.7955** / 1.573 | 1.024 / 1.885 |
| Mixed = reversed | common | 3.173 / 5.635 | 1.872 / 3.300 | 4.066 / 7.182 | 0.00093 / 0.00219 | **2.076** / 3.594 | 2.076 / 3.594 |
| Reversed | latest | 3.853 / 6.877 | 1.705 / 3.007 | 5.779 / 10.30 | 0.1497 / 0.3187 | **4.290** / 7.622 | 4.044 / 7.159 |
| Any | exposure | 9.1e-5 | 7.2e-5 | 1.0e-4 | 9.3e-5 | 9.6e-5 | 5.8e-5 |

- **Ages.**
  - Image age: 33.33 ms at every release.
  - Joint ages: newest selection 0/0/0, 0/5/10 or 10/5/0 ms (skew 0 or 10 ms); common 10/10/10 under mixed and reversed; exposure 33.33 ms on all joints.
- **Bias and apparent motion.**
  - Almost all of the error is apparent motion: bias is 0.01–2.3 % of motion RMS for newest and common selections in every cell above 0.01 mm. The near-null target-centred coherent cells are 6–11 %, of 0.001–0.002 mm.
  - That is a property of the out-and-back excursions, which put equal and opposite errors in the two halves. It is not a property of the selections.
  - A one-way motion would show the same error as bias.
- **Controls.**
  - Exact exposure pose: 5.6e-17 m.
  - Rest: B peak ≤ 1.0e-4 mm for every selection.
  - Validity: field of view, occlusion, limits and contact pass on all 360 frames.

**Nulls (H5).**
- Sync latest = common, bitwise.
- Mixed common = reversed common, bitwise. Both use the latest common time, t − 10 ms.
- Target-centred: coherent selections are nearly invisible (≤ 0.0017 mm); incoherent ones are not (0.149 mm).
- Matched-A against matched-B: coherent selections agree within 0.01 %; incoherent ones do not (mixed −22 %, reversed +6 %).

**Frame-delivery view** (diagnostic; each frame scored at its own delivery tick, image age 20–20.7 ms, 45 frames per segment):
- Sync latest: 1.63–3.54 mm in the joint and translation segments.
- Exposure: ~1e-4 mm.
- Same pattern as at the releases, with errors scaled by the shorter image age. Table: `frame_delivery.csv`.

### 3.3 Primary paired comparison (same records, phase 0)
Tool RMS (mm), from the same selected joint values as §3.2 (F3):

| Delivery | Selection | Single-elbow | Shoulder-dominant | Wrist-dominant | Target-centred | Matched-A | Matched-B |
|---|---|---|---|---|---|---|---|
| Sync | latest = common | 1.9e-5 | 2.0e-5 | 1.8e-5 | 2.3e-5 | 2.6e-5 | 2.1e-5 |
| Any | exposure (historical pose against current tool) | 3.865 | 3.276 | 3.032 | 1.741 | 2.966 | 2.967 |
| Mixed | latest | 0.5807 | 0.09549 | 0.9181 | 0.7253 | 1.208 | 1.013 |
| Mixed = reversed | common | 1.161 | 0.9843 | 0.9111 | 0.5232 | 0.8913 | 0.8914 |
| Reversed | latest | 0.5807 | 0.9708 | 0.04456 | 0.8346 | 0.9892 | 0.7653 |

**H6 holds in all 18 (delivery, moving segment) cells:**
- the best selection for A is never exposure;
- the best for B is exposure, uniquely, outside target-centred;
- every plan-decided latest-vs-common ranking holds for A and for B.

**Untested near ties** (< 2 % apart in the plan):
- A, mixed wrist-dominant: 0.918 against 0.911;
- A, reversed shoulder-dominant: 0.971 against 0.984;
- B, mixed wrist-dominant: 4.092 against 4.066.

**The choice between newest and common depends on the motion, and differs between the two questions.** Under mixed delivery:
- A prefers the newest samples in single-elbow and shoulder-dominant, and the common time in target-centred and on the matched paths;
- B prefers the common time in single-elbow and shoulder-dominant, and the newest samples on the matched paths.

**Why A can prefer different selections under skew.** Under mixed delivery the newest samples are 0, 5 and 10 ms old, and the common time is 10 ms old on every joint. Each newest sample is at least as fresh as its common-time counterpart, so the newest selection might be expected to win for A everywhere. It does not, because each joint's lag moves the tool in its own direction:
- When one joint dominates the motion, the tool error is mostly that joint's age times its contribution. Newest wins when the dominant joint is a fresh one: single-elbow (elbow 5 ms against 10 ms) and shoulder-dominant (shoulder 0 ms). In wrist-dominant the wrist is 10 ms old under both selections, hence the near tie.
- In coordinated motion (target-centred and the matched translations), the joints move against one another so the camera keeps its aim or orientation. Their individual contributions are large and largely cancel. A coherent lag scales all of them by the same age, so the cancellation survives and the error is just the tool's own velocity times 10 ms. Unequal ages scale them differently, the cancellation breaks, and a pose with large orientation error results (6–7 mrad on the matched paths, against ≤ 0.007 mrad for coherent cases). The older but coherent state wins.

B ranks the same pairs differently because its error depends on how camera position and orientation errors combine along the ray (§3.4), not on the tool error.

### 3.4 Mechanism: matched paths (H7)
Signed planar mark error split into the camera-position part (true orientation) and the orientation part (true position). RMS in mm:

| Segment | Selection | Combined | Position | Orientation | Residual | Inner product | Effect |
|---|---|---|---|---|---|---|---|
| Matched-A | mixed latest | 0.7955 | 2.380 | 1.632 | 0.0124 (1.6 %) | −0.990 | **cancel** |
| Matched-A | reversed latest | 4.290 | 2.666 | 1.629 | 0.0123 (0.3 %) | +0.996 | **reinforce** |
| Matched-A | common (mixed = reversed) | 2.076 | 2.078 | 0.0023 | 2e-8 relative | (−0.82, see below) | position only |
| Matched-A | sync latest | 2.964 | 2.966 | 0.0035 | 3e-8 relative | (−0.76, see below) | position only |
| Matched-B | mixed latest | 1.024 | 2.379 | 1.385 | 0.0087 (0.9 %) | −0.991 | cancel |
| Matched-B | reversed latest | 4.044 | 2.667 | 1.381 | 0.0087 (0.2 %) | +0.996 | reinforce |

**One release, signed** (`releases_primary.csv`, matched-A, 7.8 s). With ages 0/5/10 ms, the horizontal mark error from the camera-position part is −4.19 mm and from the orientation part +2.81 mm; the combined error is −1.35 mm. With the ages reversed, the parts are −4.59 and −2.78 mm and the combined error is −7.35 mm. The nonlinear residual is 0.025 mm in both. These are signed errors at one instant; the segment RMS values follow below. A small combined error can hide two large ones.

**Agreement with the analytical expectations.** The expectations for matched-A computed before the formal run (0.80, 2.08, 4.29 mm) are reproduced: 0.7955, 2.076, 4.290.

**Why mixed beats a coherent state here.** On a pure translation the camera's orientation is constant, so a coherent but old state errs only in position. The mixed state's shoulder is fresh and its wrist is old. Its camera *position* error (2.38 mm) is larger than the common time's (2.08), but its spurious *orientation* error (1.63 mm) points the ray back toward the mark: the two parts cancel. Reversing the ages reverses the orientation part, and the parts reinforce (4.29 mm). The nonlinear residual is ≤ 1.6 % of the combined error.

**Coherent rows.** The inner product is defined there (orientation part 0.002–0.004 mm, above the 1e-6 guard), but that part is servo drift (§5.2) and carries no mechanism.

**Matched-B.** The 10° steeper view shrinks the orientation lever (1.38 against 1.63 mm) and leaves the position part unchanged. That is why mixed and reversed differ between the two translations, while coherent selections do not.

### 3.5 Sensitivity (kept separate from the primary results)
Mark RMS (mm):

| View | Image age (ms) | Matched-A sync latest | Matched-A mixed latest | Matched-A common | Matched-A reversed latest | Wrist-dominant sync latest | Exposure peak, all cells |
|---|---|---|---|---|---|---|---|
| Phase 0 (primary) | 33.33 | 2.964 | 0.7955 | 2.076 | 4.290 | 5.806 | 1.4e-4 |
| Phase 50 | 50 | 4.437 | 2.263 | 3.554 | 5.758 | 8.702 | 1.3e-4 |
| Phase 18, constant 20 ms | 51.33 | 4.555 | 2.381 | 3.672 | 5.876 | 8.934 | 1.4e-4 |
| Phase 18, 16/20/24 ms | 18 | 1.602 | 0.6435 | 0.7124 | 2.932 | 3.137 | 1.3e-4 |
| Phase 88, constant 20 ms | 21.33 | 1.898 | 0.3777 | 1.009 | 3.228 | 3.717 | 1.4e-4 |
| Phase 88, 16/20/24 ms | 54.67 | 4.847 | 2.676 | 3.965 | 6.166 | 9.510 | 2.5e-4 |

**H8 holds.** Every phase-50 image age is exactly 50 ms. Sync-latest and common errors grow in every moving segment except target-centred.

**H9 holds.**
- Image ages: 18 against 51.33 ms at phase 18, and 54.67 against 21.33 ms at phase 88.
- Sync-latest error follows whichever schedule gives the younger image.
- The exposure selection stays at its floor under both schedules.

**What H9 does and does not show.**
- **Schedule:** an irregular delay changes *which* frame a consumer gets. The error follows the selected image's age, not the mean delay. Exposure-time selection is unaffected.
- **Not shown:** behaviour under jitter. The sequence's period equals the consumer's, so each release sees a fixed offset (disclosed before the run).

## 4. Predictions against results
- **Magnitudes.** The plan model is within 0.65 % in all 680 cells where it is non-null. This includes the three matched-A expectations and the predicted off-path distances: 1.468 against 1.467 mrad in shoulder-dominant, 4.829 against 4.825 in matched-A.
- **Rankings.** Every plan-decided pair holds.
- **Already seen in the pilot.** The formal baseline is bitwise the pilot's, so A at 1 kHz and B with sync and mixed delivery at phases 0 and 50 **reproduce** pilot values: for example matched-A mixed latest 0.795, common 2.076, sync 2.964. They are not independent tests.
- **New and confirmed:**
  - reversed delivery in B (4.290 mm, matched-A);
  - A at the releases for all selections;
  - the mechanism decomposition (cancel against reinforce);
  - the irregular-delay check;
  - frame 359 (valid, in the unscored end segment, so no score changes).
- **Predictions that failed:** none of the frozen verdicts. The one prediction-side failure is the frozen flag rule's (§5.1).

## 5. Unexpected findings and investigations (post-hoc)
1. **82 prediction flags, all artifacts of the frozen flag rule.**
   - Every flag sits at a cell whose planned value is tiny but nonzero, at most 2e-6: a null by design of the motion. The rule compares relatively whenever the measured value is ≥ 1e-3, so a near-zero plan makes the ratio explode.
   - The measured values at those nulls:
     - tool orientation on the matched paths, ≤ 0.026 mrad;
     - the coherent mark error in target-centred, ≤ 0.0051 mm.
   - The rule was not changed, and all 82 flags stay visible in `summary.json` and `formal/results/posthoc.json`. The flag rule was diagnostic: it never decided a verdict, and the nine frozen verdicts stand.
   - For future protocols: give each metric an absolute tolerance for cells predicted to be zero, and use a relative threshold only away from zero (§9).
2. **The orbit is not perfectly invisible to coherent selections, and the servo explains why.**
   - Plan: 2e-6 mm. Measured: 0.0017 mm at phase 0, and up to 0.0051 mm (phase 18, constant schedule).
   - Hypothesis: the servo leaves the camera aiming off the mark by up to 0.71 mrad (plan 3e-10), and that aim error changes during the image age.
   - Test: the model |Δaim| · range / sin(elevation) gives 0.001735 mm RMS against the measured 0.001738 mm. Correlation 0.9997 over 15 releases; worst release differs by 1.0e-4 mm.
   - The hypothesis holds. The orbit null is geometric, and the residual is "this recording" (servo response).
3. **The matched camera paths are not identical in the recording.**
   - Reference centres agree within 1e-11 mm; measured centres differ by up to 9.8 µm (RMS 9.0 µm), and travel is 50.009 against 50.012 mm.
   - Optical-axis depression: 75.98–76.00° on matched-A and 85.98–86.00° on matched-B, against 75.96° and 85.96° in the reference.
   - This drift is the source of the small orientation errors of coherent selections on the matched paths (RMS ≤ 0.015 mrad at phase 0).
4. **The nearest real state of an incoherent observation sits near the dominant joint's sample time.**
   - Median nearest-match lag for mixed (0/5/10): 1.3 ms in shoulder-dominant and 9.7 ms in wrist-dominant.
   - Reversed (10/5/0): 9.3 and 0.2 ms.
   - The incoherent state resembles the moment the most-moving joint was sampled, but it still lies 0.7–4.8 mrad RMS off the path. This is a description, not a tested hypothesis.
5. **The exposure floor is the interpolation floor, not zero.** Exposure selections give 6e-5 to 2.5e-4 mm. That is the difference between linear interpolation of the 1 kHz samples and the Hermite exposure truth: 0.15 µm at the camera, amplified by the ray. It stays below the 1e-3 mm tolerance in every view.

## 6. Nulls, negative results and limitations
**Nulls kept:**
- target-centred invisibility for coherent selections;
- mixed common = reversed common;
- sync latest = common;
- matched-A = matched-B for coherent selections;
- equal-mean cases identical in single-elbow;
- 0 invalid frames and 0 missing selections. The missing-data path was exercised only by tests.

**Untested:**
- the three near-tie pairs (§3.3), which stay unranked;
- the H7 inner product for coherent pairs, which describes servo drift, not a mechanism.

**Limitations:**
- one simulated arm, one recorded motion, one servo, one mark and one plane;
- ideal instantaneous exposure and ideal bearings: no pixel noise, rolling shutter, calibration error or lens model;
- synthetic, deterministic delivery: no jitter, loss or reordering. The 16/20/24 ms sequence repeats at the consumer period, so it is a frame-selection sensitivity check, not a jitter test;
- the 1 ms sample resolution sets the off-path floor;
- RMS over 15 releases per segment, with p95 equal to the maximum at n = 15;
- out-and-back excursions make bias ≈ 0 by construction;
- MuJoCo exactness holds within one version and one architecture (aarch64, 3.17.0).

Nothing here is a claim about closed loop (C, Study 005), hardware or other robots.

## 7. Claim-to-evidence table
| # | Claim (label) | Evidence |
|---|---|---|
| 1 | Equal mean joint age does not fix the tool error; the ranking follows which joint moves most (this recording) | §3.1; `a_1khz.csv`; summary `verdicts.H1`; F1, F2 |
| 2 | With one joint moving, the three equal-mean cases coincide (geometry) | single-elbow spread 6.1e-6; F1 |
| 3 | Coherent selections are true historical states, bitwise (schedule) | `verdicts.H2`; `checks.common_equals_fresh_floor_bitwise` |
| 4 | Mixed and reversed states lie off the recorded path at 1 ms resolution, 0.7–4.8 mrad RMS, above 10× the 0.32 µrad floor in 78–82 % of ticks (this recording) | `a_1khz.csv`; `verdicts.H3` |
| 5 | The image needs the joints at its exposure time; interpolation from arrived brackets reaches the ~1e-4 mm floor under every delivery and schedule tested (schedule, geometry) | §3.2, §3.5; `verdicts.H4`; `primary.csv`, `sensitivity.csv` |
| 6 | The pose that answers B (exposure) costs 1.7–3.9 mm when used for A; no selection is best for both questions in any moving segment under any delivery (this recording) | §3.3; `verdicts.H6`; F3 |
| 7 | Under skewed delivery, the latest common time is coherent but not aligned; it can lose to incoherent newest samples (2.08 against 0.80 mm on matched-A) (geometry) | §3.2, §3.4; `mechanism.csv` |
| 8 | On the matched translations, the position and orientation parts cancel for mixed and reinforce for reversed; residual ≤ 1.6 % (geometry) | §3.4; `verdicts.H7`; `releases_primary.csv` (signed parts) |
| 9 | The target-centred orbit hides timing error from coherent selections; the remaining 0.0017 mm is servo aim drift (geometry; residual this recording; post-hoc) | §3.2, §5.2; `posthoc.json` |
| 10 | An irregular camera delay changes the selected frame; the error follows the selected image age (18 against 51.3 ms, 54.7 against 21.3 ms) (schedule) | §3.5; `verdicts.H9`; `sensitivity.csv` |
| 11 | Results are deterministic and byte-reproducible from the frozen commit | `repeat-verification.json`; SHA256SUMS in each run |

## 8. Reproduce
The runner in this directory is the frozen runner: every file it uses is unchanged since the protocol was frozen. Two files were added or changed after the results, and neither feeds the formal run: `formal/figures_formal.py` (the F3 annotation, which the figure labels "amendment A1"; the frozen script's renders are kept in `formal/results/figures/v1.0-frozen-script-render/`) and `formal/posthoc_analyses.py` (§5).

From this study directory:
```bash
WORK=$(mktemp -d)
python3 -m venv .venv && .venv/bin/pip install -q -r formal/requirements.lock
.venv/bin/python fetch_model.py                                  # 26 files checked
(cd formal && ../.venv/bin/python -m pytest -q)                  # 28 formal tests
.venv/bin/python -m pytest -q                                    # 26 foundation tests
.venv/bin/python formal/run_formal.py --out "$WORK/run-X"        # refuses a dirty tree; about 30 s
.venv/bin/python formal/verify_repeat.py formal/results/run-A "$WORK/run-X"
mkdir "$WORK/copy" && cp -r formal/results/run-A "$WORK/copy/run-A"
.venv/bin/python formal/figures_formal.py "$WORK/copy/run-A"
.venv/bin/python formal/posthoc_analyses.py "$WORK/copy/run-A" > /dev/null
cmp formal/results/posthoc.json "$WORK/copy/posthoc.json"
(cd formal/results && sha256sum -c --quiet SHA256SUMS)
(cd formal/results/run-A && sha256sum -c --quiet SHA256SUMS)
```
`verify_repeat.py` should report all 9 numerical files byte-identical, and then exit 1 by design: it also requires both runs to name the same commit, and your run names this repository's commit rather than the freeze. The F1–F3 renders in `$WORK/copy/figures/` should match `formal/results/figures/`.

**Environment:**
- Python 3.10.12, Linux aarch64;
- MuJoCo 3.17.0, numpy 2.2.6, matplotlib 3.10.9;
- full freeze in `formal/requirements.lock`.

**Inputs:**
- `formal/config.json` sha256 `a98ba566…` (`provenance.json`);
- `formal/predictions.json`;
- model `3abca2e`.

**Exact repeat and cross-platform comparison are different checks.** The byte-identical result holds on the pinned platform: MuJoCo 3.17.0 on aarch64. MuJoCo guarantees bitwise reproducibility only within one version on one architecture. On another platform, `verify_repeat.py` is expected to fail its byte comparison, and the gate's bitwise comparison with the pilot baseline may refuse to run. A cross-platform check would compare values against the protocol's tolerances. No such comparison has been run, and no tool for it is provided.

**Run B.** The independent repeat ran in a separate worktree of the freeze commit with a fresh model fetch. Its numerical files are byte-identical to run A's (`formal/results/repeat-verification.json`), so only its `SHA256SUMS` and `provenance.json` are published. In both `provenance.json` files the machine paths in `argv` and `out` read `[path removed]`, and the host kernel string is omitted; nothing else differs from the run's own record.

## 9. Decisions after the results
1. **Prediction flags.** All 82 flags stay visible, the frozen rule stays as written, and the nine verdicts stand (§5.1). **For future protocols**, which is guidance only and leaves PROTOCOL.md v1.0 unchanged:
   - give each metric its own absolute tolerance for cells predicted to be zero (for example, mm for mark and tool position, mrad for orientation, chosen from that metric's numerical floor);
   - apply a relative threshold only where the prediction is well away from zero;
   - classify each cell once, from the prediction, before results exist.
2. **Near ties.** The three pairs stay unranked.
3. **Irregular delay.** Reported as a frame-selection sensitivity check only. No jitter sweep.
4. **Canonical replay input.** Run A is the canonical replay input, including its baseline trace.
5. **ROS 2 companion.** [companion-tf2/](companion-tf2/README.md) replays matched-A through tf2, outside the formal verdicts.
6. **Kept outside Study 004:** prediction, noisy state estimation, hardware accuracy and closed-loop behaviour (C, Study 005).
