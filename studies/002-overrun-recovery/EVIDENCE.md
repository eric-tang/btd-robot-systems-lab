# Study 002 — Evidence behind the method and the illustrations

RESULTS.md reports the formal results. This file holds what they and the protocol rest on: how the simulator was checked, the pilot predictions as written, the corrections made at the freeze, an exploratory look at longer gaps, and the values fixed before the post-hoc split, the clips and the animation were built. It is condensed from the study's lab notebook, which stays private; nothing here is new, and quoted passages are verbatim.

Labels: **[pilot]** work before the freeze, exploratory, not evidence; **[post-hoc]** read from the formal logs after the formal run; **[illustration]** rendered from logs to explain, not evidence.

**Contents**
1. [The simulator: documented semantics and known-answer tests](#1-the-simulator-documented-semantics-and-known-answer-tests-pilot) [pilot]
2. [The pilot predictions, as written](#2-the-pilot-predictions-as-written-pilot) [pilot]
3. [Corrections at the freeze](#3-corrections-at-the-freeze)
4. [Longer gaps, exploratory](#4-longer-gaps-exploratory-pilot) [pilot]
5. [Values fixed before each later addition](#5-values-fixed-before-each-later-addition-post-hoc-illustration) [post-hoc], [illustration]
6. [The post-hoc torque split](#6-the-post-hoc-torque-split-amendment-a5-post-hoc) [post-hoc]
7. [Explanatory clips](#7-explanatory-clips-amendments-a6-a7-illustration) [illustration]
8. [The article figures and the featured animation](#8-the-article-figures-and-the-featured-animation-amendment-a8-illustration) [illustration]
9. [The protocol's amendment log, mapped to this file](#9-the-protocols-amendment-log-mapped-to-this-file)

## 1. The simulator: documented semantics and known-answer tests [pilot]
**Environment (control station).**
- Python 3.10.12 on aarch64.
- `mujoco==3.17.0`, `numpy==2.2.6`, `matplotlib==3.10.9`, `pytest==9.2.0`, pinned in `requirements.txt`.
- Native MuJoCo Python API; no ROS, no viewer.
- MuJoCo guarantees exact reproducibility only "within a single version, on the same architecture" (docs, Computation → Reproducibility). So bit-exact comparisons hold on this machine with this pin, and nowhere else.

**MuJoCo semantics: what the docs say, read 2026-11-30.** Pages read: https://mujoco.readthedocs.io/en/stable/computation/index.html, …/programming/simulation.html and …/XMLreference.html. They are labeled `stable`, not tied to 3.17.0, so the known-answer tests below check the pinned version directly.
- **Stepping:** `mj_step` runs forward dynamics with "the state and control at time mjData.time", then advances "the state and time to mjData.time + mjModel.opt.timestep". Setting `mjData.ctrl` directly before `mj_step` is the documented pattern.
- **Integrator:** `implicitfast` is "the recommended integrator". For this model it integrates joint damping implicitly, as Euler does. Joint damping is f = −b·v.
- **Limits:** none. With no `ctrlrange` or `forcerange`, nothing is clamped (`autolimits`).
- **Silent points, so tested instead:** the effective inertia about the hinge, and whether a direct `ctrl` acts over the whole step.

**Plant checks (known answers, `tests/test_experiment.py`).** Both match to a relative 1e-12, which confirms the inertia about the hinge (0.01 kg·m²), the damping units, the hold of `ctrl` over each step, and the semi-implicit update.
- **Constant torque, no damping:** q_n = (τ/I)·dt²·n(n+1)/2.
- **Free decay with damping:** v_n = v₀ / (1 + dt·b/I)ⁿ.

**Semantics tests.**
- no-gap equivalence of the two policies, bit for bit;
- identical to the baseline before the gap, bit for bit;
- torque held and the joint still moving during the gap;
- resumption clocks: sample-driven at a·T with lag N·T, time-driven at (a+N)·T with lag 0;
- the executed-update count and the off-by-one boundaries;
- lag logged only at executed updates;
- time taken from integer ticks;
- bitwise repeatability.

Five deliberate code mutations were each caught:
- the sample policy using physical time;
- `j` counting scheduled instead of executed updates;
- a gap one release too long;
- torque not held;
- inertia 10 % off on the hinge axis.

## 2. The pilot predictions, as written [pilot]
The protocol (§6) and RESULTS ("The pilot predictions, re-evaluated on the formal data") cite these. The notebook records them as written before the pilot metrics were computed. They were committed together with the pilot results (`a249bde`), so git cannot show the order; it rests on the notebook.

> **Predictions, written before the pilot metrics were computed.** These come from a linear analysis. At t = 0.6 s the plan has velocity v = 1.875 rad/s, zero acceleration, and jerk −30 rad/s³. The tracking error in steady motion is about (Kd+b)·v/Kp = 87.5 mrad, because the PD has no velocity feedforward. The baseline torque is close to I·q̈ + b·q̇ and changes at about I·jerk = −0.3 N·m/s.
> 1. **During the gap, both policies are identical and stay close to the baseline.** The held torque differs from the baseline's by at most ~1.2 mN·m over 4 ms, so |q − q_baseline| at resumption is ~1e-6 rad, far below the reference steps below.
> 2. **Time-driven reference step at resumption:** q_d(0.604) − q_d(0.599) ≈ v·5T = 9.4 mrad, five times a normal step (1.9 mrad). Kp·Δqref ≈ +84 mN·m. The **measured** torque change should nevertheless be small, on the order of the baseline's own 5 ms change (≈ −1.5 mN·m). The joint advanced by about v·5T during the gap, so the error, and hence the torque, barely changes. After the gap, the time-driven run should follow the baseline closely (max |q − q_baseline| ≲ 1e-5 rad).
> 3. **Sample-driven reference step at resumption:** q_d(0.600) − q_d(0.599) ≈ 1.9 mrad, an ordinary step. The **measured** torque should nevertheless drop by about Kp·v·N·T ≈ 68 mN·m (sign negative). The joint kept moving while the reference stood still, so the local error shrank by about v·N·T = 7.5 mrad. The smooth-looking reference produces the larger torque discontinuity.
> 4. **Sample-driven after the gap:** the joint slows into a trajectory about N·T = 4 ms late. Plan error grows by about v(t)·N·T (≈ 7.5 mrad at mid-move) and shrinks with v(t), vanishing once both settle at q1 (completion about 4 ms later). Local error returns to near the baseline after a transient. This is question C: good local tracking alongside a persistent plan-tracking deficit.
> 5. **Whole run:** no material change in peak |torque| or peak |velocity| for either policy, because the gap sits at zero plan acceleration.

Four held; the fifth was partly wrong (sample-driven peak velocity 1.5 % lower). RESULTS gives the values and why.

## 3. Corrections at the freeze
Written before the formal run, when protocol v1.0 was frozen (`123b54c`). Parameters, cases and gap are unchanged from the pilot.

**The pilot's step-sensitivity claim was wrong.** "Every reported metric within 3.5e-4 relative" does not hold. Recomputed per metric at 100, 50 and 25 µs (scratch script, same code as the pilot):

| metric (largest relative changes) | value at 100 µs | change 100→50 µs | relative | ratio of changes (100→50)/(50→25) |
|---|---|---|---|---|
| deviation at resumption, both policies | 0.4096 µrad | 6.6 nrad | 1.6e-2 | 2.00 |
| window local RMSE, E1 / E2 | 79.35 / 80.77 mrad | 45 / 45 µrad | 5.6e-4 | 2.00 |
| whole-run local RMSE, E1 / E2 | 38.99 / 39.17 mrad | 20 / 21 µrad | 5.2e-4 | 2.00 |
| E2 max deviation after resumption | 4.258 µrad | 1.5 nrad | 3.5e-4 | 2.00 |
| window peak torque | 51.00 mN·m | 6.1 µN·m | 1.2e-4 | 2.00 |
| E1 max deviation after resumption | 7.3704 mrad | 1.4 µrad | 1.9e-4 | 2.00 |
| every other metric | | | ≤ 6e-5 | 1.98–2.00 |

- My error: I quoted the largest relative change among the metrics I looked at, not across all of them.
- Every change halves when the step halves: first-order convergence, as expected for a semi-implicit integrator with zero-order-hold control. So each 100 µs value's discretization error is about twice its 100→50 µs change. For the deviation at resumption that is about 3 % (0.41 µrad; extrapolated about 0.40 µrad). Every conclusion that uses it treats it as an order of magnitude (about 1e-6 rad, four orders below the reference steps), so none changes.
- Local RMSE moves more than plan RMSE because it is a time average of a sawtooth: the held reference stands still within each 1 ms period while the joint moves about 1.9 mrad. Halving the step samples that sawtooth more finely, as well as integrating more finely.
- Reference steps don't change at all (they are plan samples on the 1 ms grid).

**Tolerances (protocol.md §5).** Combined absolute and relative, per physical unit: |x₁ − x₂| ≤ atol(unit) + 1e-3·max(|x₁|, |x₂|), atol 20 nrad, 1 µN·m, 1e-5 rad/s, 1e-12 s. The protocol gives the rationale for each floor. Tick counts are no longer compared, only physical times. The floors were set with the recomputed pilot numbers in view; the protocol discloses that. Smallest pilot margin: local RMSE, about 1.75×.

**Gap flag on integer ticks.** It compared float times (i·dt against a·T). At the study's parameters it was correct; sweeping 1,989 gap positions × 4 lengths × 4 steps found no mismatch. But dt = 30 µs with 10 steps per period puts 7,950 boundary ticks on the wrong side. Now a·spp ≤ i < (a+N)·spp. Test first: `test_gap_flag_covers_exactly_the_suppressed_release_ticks` failed on the float version (30 µs case), passes now. The flag is logged only; dynamics never read it.

**Analysis additions.** Phase lag at resumption and physical resumption and window times; the shifted-baseline check (max |q − q_baseline(t − lag)| after the recovery window, to test "about 4 ms late"; added after the pilot, labeled so); derived ratios computed in code, not by hand; per-tick logs as gzip CSV with exact round trip; provenance with commit and a clean-tree requirement. Tests 16 → 23.

**Figures.** The "PILOT" tag is replaced by "formal run · MuJoCo simulation of an idealized plant, not hardware". Added: the size of each resumption step in A; the maximum lag and the move's peak torque in B; the baseline's own plan error in C (88 mrad: the PD without feedforward is not an accurate tracker). C's 4 ms band was invisible on a 1.2 s axis and is now a dotted line. **Disclosure:** I rendered these figures twice from a pre-freeze dry run, for layout only. The values they show are the pilot's. No metric was printed, and the new shifted-baseline value was not seen.

## 4. Longer gaps, exploratory [pilot]
At N = 4, real-time video shows nothing: at most 0.4° (0.7 mm at the tip), and the gap is shorter than one 60 fps frame (16.7 ms). Longer gaps, from a scratch script at the pilot (exploratory, outside the protocol, not published):

| gap at | N (ms) | policy | max lag vs no-gap (deg) | at link tip (mm) | torque step at resumption (mN·m) | max accel / plan peak |
|---|---|---|---|---|---|---|
| mid-move | 4 | sample | 0.42 | 0.74 | -68.9 | 1.01 |
| mid-move | 4 | time | 0.00 | 0.00 | -1.4 | 1.01 |
| mid-move | 40 | sample | 4.12 | 7.18 | -695.1 | 11.81 |
| mid-move | 40 | time | 0.03 | 0.05 | -23.0 | 1.01 |
| mid-move | 100 | sample | 9.71 | 16.95 | -1769.1 | 30.44 |
| mid-move | 100 | time | 0.33 | 0.57 | -126.1 | 1.98 |
| peak accel. | 4 | sample | 0.43 | 0.75 | -29.2 | 1.07 |
| peak accel. | 4 | time | 0.00 | 0.00 | 1.2 | 1.01 |
| peak accel. | 40 | sample | 4.29 | 7.49 | -325.4 | 4.75 |
| peak accel. | 40 | time | 0.02 | 0.04 | 15.3 | 1.15 |
| peak accel. | 100 | sample | 10.66 | 18.61 | -937.9 | 15.46 |
| peak accel. | 100 | time | 0.18 | 0.32 | 63.0 | 1.88 |

- **Only sample-driven becomes visibly jumpy.** At 40–100 ms it lurches, braking at 12–30 times the planned peak acceleration. The time-driven run stays smooth even though its reference is the one that jumps.
- **Caveat 1:** time-driven looks smooth partly because the plant is idealized (no gravity, friction or load), so holding the last torque keeps the joint near the plan.
- **Caveat 2:** Study 001 measured no gaps of 40–100 ms.

The 40 ms case became the synthetic illustration in `video/illustration-40ms/`, with its own logs and config. 40 ms was enough to see the effect (sample-driven 4.12° behind, time-driven 0.031°), so no 100 ms case was made. It is labeled SYNTHETIC ILLUSTRATION wherever it appears, and is not evidence.

## 5. Values fixed before each later addition [post-hoc], [illustration]
Each addition after the formal run had its intent and acceptance values written down and committed before anything was built: the post-hoc split and the clips in `2ca1fff`, built in `8eb022a`; the article figures and the featured animation in `cb9ee72`, built in `9d167e9`. None of them changed `results/`, `analysis.py`, `experiment.py` or `model.xml`. Sections 6–8 give each one.

## 6. The post-hoc torque split (amendment A5) [post-hoc]
Found by reading the formal logs while redesigning the video, after the formal results. RESULTS reports it under "Post-hoc (after the formal run)", with the table of P, D and τ at 599 and 604 ms.
- The PD has no feedforward, so the reference leads the arm by about 5° at mid-move, and the torque is the **small difference of two large terms**.
- During the gap the reference is frozen while the joint keeps turning, so the lead shrinks by 7.4 mrad (8 %).
- Time-driven's resumption step restores the lead. Sample-driven's ordinary step leaves it short, so its P term falls by 66 mN·m and the net torque goes from +51 to −18.
- It changes no metric, tolerance or verdict.

**Outcome.** `posthoc/torque_terms.py` writes `posthoc/torque_terms.json`. P + D equals the logged τ bit for bit at every executed update of all four runs (`tests/test_posthoc.py`).

## 7. Explanatory clips (amendments A6, A7) [illustration]
This is the "intent entry" that `video/clips.py` and `video/clips/acceptance.json` cite. The rendered clips are not included in this release; `python video/clips.py` regenerates them.

**Rules for all clips:**
- The simulation clock, playback rate and field of view (or magnification) are always on screen.
- Every number shown comes from logs or from `posthoc/`.
- One idea per clip, one trace or one bar group per panel.
- Each clip gets a poster frame and WebVTT captions, and is reproducible byte for byte.

| Clip | Length | Acceptance (intent entry) | Result |
|---|---|---|---|
| 1 `rubber-band-4ms` | 16.2 s | 599/604 ms values of lead, P, D, τ; torque changes −1.4 and −68.9 mN·m stated | met; values equal `posthoc/torque_terms.json` exactly (asserted) |
| 2 `two-clocks-4ms` | 18.4 s | lag 4.000 / 0 ms at resumption; plan end reached at 1.104 / 1.100 s | met (asserted from the logs) |
| 3 `rubber-band-40ms` | 16.9 s | labeled SYNTHETIC ILLUSTRATION throughout | met: footer on every frame, intro, captions, VTT |

`video/clips.py: check_acceptance()` asserts every value before rendering; `tests/test_clips_acceptance.py` runs it without rendering. The values are also written to `video/clips/acceptance.json`.

**Deviations from the intent, with reasons:**
1. **Camera (clip 1).** It follows the *no-gap* arm, not each arm's own tip. Following each arm would hide its drift from the baseline, which is the outcome being shown. The grey no-gap arm is in every panel, and the key on screen says so. Still top-down and orthographic, so no stacking shift.
2. **Lead gauge added (clip 1).** One extra bar per panel: the live lead (q_ref − q), with the no-gap run's lead as a tick. The torque bars can only show the value at the last update, so without the gauge the lead's shrinking during the gap was invisible until resumption. This bends the rule "one bar group per panel": each panel now has the lead gauge plus the P/D/τ group.
3. **Source of on-screen values.** The intent named `posthoc/torque_terms.json`. The clips compute the values with the same `split()` from the same logs, and `check_acceptance()` asserts exact equality with the JSON.
4. **Acceptance extended during frame review** with the values the new captions state:
   - lead just before resumption: 78.43 mrad in both runs, 85.93 with no gap;
   - 40 ms: lead 11.03 before resumption, then 87.40 (time-driven) and 12.72 (sample-driven) after;
   - 40 ms torque at resumption: +28.0 and −644.1 mN·m;
   - 40 ms: maximum deviation 4.1°, lag 40 ms.

   Those values were read from the logs first and then fixed into the captions. They are checks against typos, not predictions.

**Errors caught in frame review, fixed before commit:**
- **"Just before resumption" hold.** It was placed at 0.60399 s, which rounds to tick 6040, so the frame showed the *post*-resumption leads (87.6 and 80.1) under a caption saying 78.4. Moved to 0.6039 s (tick 6039); same for 40 ms (0.6399 s).
- **Two clocks, lag readout.** It first showed physical time minus the held clock, which reads "time-driven 0.50 ms behind" between updates. That is a sample-and-hold artifact, not the protocol's lag. It now shows the protocol definition (lag at the last executed update), and "no update" during the gap.
- **First captions.** The first draft of clip 1's captions said the lead "has shrunk from 87.5 to 80.1 mrad" before resumption. 80.1 is the value *after* sample-driven's resumption step. Corrected to 78.4 before resumption, 80.1 after.

## 8. The article figures and the featured animation (amendment A8) [illustration]
This is the "A8 intent entry" that `video/featured.py` and `video/featured/acceptance.json` cite.

**Figures.** `editorial/figures.py` replots the article's figures from `results/logs` only, labeled as editorial renderings of the formal logs, not new evidence. The RMSEs recomputed for fig4 equal `metrics.json`. The evidence figures in `results/figures/` stay as they are.

**Animation design, fixed before building:**
- **Data, not a schematic.** Angles come from the formal logs E1/E2 (identical before 604 ms) through one uniform mapping, used everywhere: displayed angle = φ0 + 12·(logged angle − 0.5 rad). Time is slowed 1000× (1 ms = 1 s) in the moving segments, and shown as discrete steps of the reference every update. The frame says so: "conceptual illustration · angles ×12 · slowed ×1000 · simulated, not measured".
- **Geometry.** Render-only (MjSpec from `model.xml` plus display geoms, `mj_forward` only, never stepped).

**Acceptance (asserted from the logs before rendering):**
- E1 and E2 are bitwise identical before tick 6040 (so one joint before the split is the true state of both);
- lead q_ref − q: 87.47 mrad at 599 ms, 78.43 just before resumption, then 80.12 (sample) and 87.62 (time);
- net torque at 599 ms +51.0 mN·m; at 604 ms −17.9 (sample) and +49.6 (time). On screen: "+51 → −18" and "+51 → +50", labeled net commanded torque.
- `model.xml`'s hash is unchanged (existing test), and the render geometry never collides.

**Outcome.** Every intent value was asserted from the logs (`acceptance.json`, `tests/test_featured.py`); three consecutive renders are byte-identical.

**Deviations from the intent, with reasons:**
1. **"Before" arc added.** A thin outer arc, anchored to the joint, holding the displayed angle error of the last update before the interruption (same ×12 mapping). Without it, the two panels' arcs (55° vs 60° displayed; 80.1 vs 87.6 mrad) looked nearly equal, and that difference is the point. It appears from the first missed update on, so during the gap it also shows the joint passing the frozen reference.
2. **Direct labels and a "paused" marker.** "reference", "joint", "angle error" and "before" label the elements. "paused" shows on holds, so a held frame doesn't look like the joint stopping.
3. **Split transition.** The single joint fades out, then two identical copies fade in. A slide, and then a crossfade, both overlapped the copies.
4. **Rendering.** Arcs and torque arrows are drawn opaque, and the arrow fades in by color.

**Error found and fixed:**
- **Symptom:** the first reproducibility check failed. 1–16 pixels on the arcs differed by ±1–2 between runs.
- **Cause:** translucent arc segments at equal depth were blended in an unstable sort order.
- **Fix:** the arcs are opaque. Confirmed by three byte-identical renders.

## 9. The protocol's amendment log, mapped to this file
The amendment log in protocol.md names, for each amendment, the lab-notebook entry that holds its details. Where those details are public: <!-- private-ref: explained -->

| # | Details |
|---|---|
| A1 | `video/README.md`; the 40 ms illustration: section 4. The superseded drafts are not included; `video/replay.py` regenerates them. |
| A2 | Release tooling; not part of the study. |
| A3, A4 | `video/README.md`. |
| A5 | Section 6, and RESULTS, "Post-hoc". |
| A6, A7 | Section 7. |
| A8 | Section 8. The article fact check that A8 also names checked a draft that has since been revised; the public record of every claim is RESULTS.md. |
