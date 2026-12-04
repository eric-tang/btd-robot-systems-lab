# Study 002 results — When the Robot Falls Behind

**Formal results, protocol v1.0.** Freeze commit `123b54c`. The run started from a clean study directory: `python analysis.py results`, MuJoCo 3.17.0, aarch64. Evidence is in `results/`, with `SHA256SUMS`. These are deterministic simulations of one idealized hinge, not hardware measurements.

Setup, in one line: a 0.01 kg·m² hinge with viscous damping; PD control, Kp 9, Kd 0.4 (ω_n 30 rad/s, ζ 0.7); a 1 rad quintic move from 0.1 to 1.1 s; control every 1 ms, physics every 100 µs; and four suppressed releases at mid-move (k = 600–603). B0 is the no-gap baseline, E1 is sample-driven with the gap, and E2 is time-driven with the gap.

![Delivered reference around the gap](results/figures/ref_around_gap.png)

## Answers
Each statement is labeled by what it depends on (protocol §7):
- **[algorithmic]:** the plan and the release schedule only;
- **[control law]:** PD on fresh state, no feedforward;
- **[this plant]:** the ideal torque actuator holding its last torque, viscous damping only, and no gravity, friction, load or saturation.

**A. What advances the reference decides whether phase is lost.** [algorithmic]
- **Sample-driven:** the clock resumes at 600 ms, where it stopped. The phase lag of 4.000 ms (N·T) is then permanent: the whole remaining trajectory, including its completion, runs 4 ms late.
- **Time-driven:** the clock resumes at 604 ms, with lag 0.
- Both policies held the same reference during the gap and delivered bitwise-identical runs without it.

**B. The smooth-looking reference produces the torque discontinuity, and the jumping reference does not.**
- **[algorithmic]** At resumption:
  - time-driven delivers one reference step of 9.375 mrad, q_d(604 ms) − q_d(599 ms), which is 5.0 normal steps;
  - sample-driven delivers an ordinary 1.875 mrad step.
- **[control law]** At fixed state, those steps would contribute +84.4 and +16.9 mN·m through Kp. The measured torque changes were instead:
  - **time-driven: −1.44 mN·m.** The baseline's own change over the same 5 ms was −1.33 mN·m.
  - **sample-driven: −68.9 mN·m,** 89 % of the move's peak torque (77.8 mN·m).
- **Why [control law]** (post-hoc split of P and D: see "Post-hoc" below): the PD acts on the current error. During the gap the joint advanced by about five normal steps, so −Kp·Δq nearly cancels time-driven's large reference step. Sample-driven's small step leaves that advance uncancelled, so the torque drops.
- **Condition [this plant]:** this depends on the joint having kept moving at close to the plan speed during the gap. Here it did: at resumption both gap runs were 0.41 µrad from the baseline.

**C. Good local tracking coexists with worse plan tracking.**
- **Sample-driven tracks its own delayed reference better than the baseline tracks the plan** [control law, this plant]:
  - local RMSE 79.3 vs 80.9 mrad in the gap-plus-recovery window;
  - 39.0 vs 39.2 mrad over the whole run.
- **Its plan tracking is worse:**
  - plan RMSE +5.2 mrad in the window and +1.6 mrad over the run;
  - up to 7.37 mrad (0.42°) behind the baseline.
- **After the recovery window, E1 is the baseline delayed by 4 ms,** to within 0.139 mrad (1.9 % of its maximum deviation) [this plant].
- **Time-driven stays within 4.3 µrad of the baseline** [this plant].

![Joint response and commanded torque](results/figures/response_torque.png)

## Results

| | B0 baseline | E1 sample-driven | E2 time-driven | Depends on |
|---|---|---|---|---|
| phase lag at resumption | 0 | 4.000 ms | 0 | algorithmic |
| reference step at resumption | 1.875 mrad (one period) | 1.875 mrad | 9.375 mrad | algorithmic |
| Kp × reference step (fixed state) | — | +16.9 mN·m | +84.4 mN·m | control law |
| measured torque change at resumption | −1.33 mN·m over the same 5 ms | −68.9 mN·m | −1.44 mN·m | control law, this plant |
| deviation from baseline at resumption | — | 0.41 µrad | 0.41 µrad | this plant |
| max deviation from baseline after resumption | — | 7.37 mrad (0.42°; 0.74 mm at a 0.1 m link) | 4.3 µrad | this plant |
| max deviation from baseline delayed by the lag, after recovery | — | 0.139 mrad † | 0.17 µrad | this plant |
| plan RMSE, window / whole run | 81.6 / 39.6 mrad | 86.8 / 41.2 mrad | 81.6 / 39.6 mrad | control law, this plant |
| local RMSE, window / whole run | 80.9 / 39.2 mrad | 79.3 / 39.0 mrad | 80.8 / 39.2 mrad | control law, this plant |
| peak plan error (whole run) | 87.9 mrad (5.0°) | 91.8 mrad | 87.9 mrad | control law |
| peak torque / peak speed (whole run) | 77.8 mN·m / 1.875 rad/s | 77.8 mN·m / 1.848 rad/s (−1.5 %) | 77.8 mN·m / 1.875 rad/s | this plant |

Window: from the first suppressed release to 0.2 s after resumption. Precision: each value carries no more digits than its step sensitivity supports. The 100 µs discretization error is about twice the 100→50 µs change, and that is at most about 0.1 % for every entry (local RMSE is the largest, at 0.11 %), except: the deviation at resumption, about 3 %; †, 0.25 %; E2's 0.17 µrad, 0.6 %. Full values: `results/metrics.json`. Every ratio quoted here is computed in `metrics.json` → `derived`.

**The baseline is not an accurate tracker.** Without feedforward, the PD lags the plan by up to 87.9 mrad (5.0°) at peak speed: about (Kd+b)·v/Kp. The gap effects (mrad and below) are small next to that. They are measured as differences from the baseline at matched physical time, never as absolute accuracy.

![Plan error and local error](results/figures/plan_vs_local_error.png)

## Checks

| Check | Expected (protocol §5, §6) | Result |
|---|---|---|
| Tests at the freeze commit | pass | 23 passed |
| B0 policies bitwise identical | yes | yes |
| Repeatability, all four runs | bitwise | bitwise |
| F1: pilot metrics reproduced | exactly | exactly, every metric of all three cases |
| F2: step sensitivity, 100 vs 50 µs | all within tolerance | **71 of 72 pass. One violation (†)** |
| F2: convergence ratio (100→50)/(50→25) | about 2 | 1.985–2.003 over 48 metrics; the other 24 don't change (plan samples, physical times) |
| F3: E1 vs baseline delayed 4 ms, after recovery | about 0.15 mrad, a few % of 7.4 mrad | 0.139 mrad, 1.9 % |
| F3: E2 same check | ≤ 4.3 µrad | 0.17 µrad |

**† Violation.**
- **The failing row:** E1's shifted-baseline deviation, the metric added at the freeze. It is 0.13936 mrad at 100 µs and 0.13953 mrad at 50 µs, a difference of 0.174 µrad against an allowance of 0.160 µrad (1.09×, or 1.25e-3 relative).
- **Its convergence ratio is 2.003,** so the 100 µs value's discretization error is about 0.35 µrad (0.25 %). It is reported to three significant figures, which that supports.
- **Why it is the one row that fails:** it is a difference between two trajectories evaluated at different times, so their discretization errors don't cancel. Relative to the small difference, the error is larger than the 1e-3 relative term allows.
- **Unchanged:** the tolerance, and every conclusion; F3 needs only the order of magnitude.
- **Closest passing rows:** local RMSE, at 0.52–0.56 of its allowance.

## Post-hoc (after the formal run; protocol amendment A5)
Not a frozen metric, and it changes no result above. I found it by reading the formal logs while redesigning the video. `posthoc/torque_terms.py` reads `results/logs` and writes `posthoc/torque_terms.json`. A test confirms that P + D equals the logged torque exactly, at every executed update of all four runs.

**Torque is the small difference of two large terms** [control law]. At each update τ = P + D, where P = Kp·(q_ref − q) and D = −Kd·q̇. Without feedforward, the reference leads the arm by about 5° at mid-move, so P and D are both large and nearly cancel.

| | lead q_ref − q | P | D | τ |
|---|---|---|---|---|
| last update before the gap, 599 ms (every run) | 87.47 mrad | +787.2 | −736.2 | +51.0 mN·m |
| E2 time-driven, at resumption (604 ms) | 87.62 mrad | +788.6 | −739.1 | +49.6 mN·m |
| E1 sample-driven, at resumption (604 ms) | 80.12 mrad | +721.1 | −739.1 | −17.9 mN·m |

- **During the gap the reference is frozen while the joint keeps turning.** For sample-driven, that shrinks the lead by 7.35 mrad (8 %), which takes 66.1 mN·m off P. D barely changes (−2.8 mN·m), so the net torque falls by 68.9 mN·m and changes sign.
- **Time-driven's resumption step restores the lead.** Its P and D changes (+1.4 and −2.8 mN·m) match the baseline's over the same 5 ms.
- **How far this generalizes.** That an 8 % change in the lead flips the torque depends on this PD having no feedforward. With velocity feedforward, the lead and P would be small; whether the jump then shows up in torque the same way was not tested. [control law, this plant]

## The pilot predictions, re-evaluated on the formal data
Written before the pilot metrics existed ([EVIDENCE.md](EVIDENCE.md), section 2); the formal values are identical to the pilot's.

| # | Prediction | Formal result | Held? |
|---|---|---|---|
| 1 | \|q − q_baseline\| at resumption ~1e-6 rad | 0.41 µrad | yes |
| 2 | time-driven step ≈ 9.4 mrad, Kp·Δ ≈ +84 mN·m, measured change ≈ the baseline's (≈ −1.5 mN·m), post-gap deviation ≲ 1e-5 rad | 9.375 mrad, +84.4, −1.44 (baseline −1.33), 4.3 µrad | yes |
| 3 | sample-driven step ≈ 1.9 mrad, measured drop ≈ 68 mN·m | 1.875 mrad, −68.9 mN·m | yes |
| 4 | sample-driven plan error grows ≈ 7.5 mrad and fades; local error near the baseline after a transient | 7.37 mrad max; local RMSE at or below the baseline | yes |
| 5 | no material change in peak torque or peak speed | peak torque unchanged; **sample-driven peak speed 1.5 % lower** | **partly wrong** |

- **Why prediction 5 missed:** the −69 mN·m step comes at peak speed and brakes the joint.
- **An unpredicted feature, explained after the pilot:** from 750 to 1050 ms, E1's local error runs about 1 mrad above the baseline's. A PD without feedforward lags by about (Kd+b)·v/Kp. A plan 4 ms late is about |q̈|·4 ms ≈ 0.023 rad/s faster during deceleration, which gives about 1.1 mrad [control law].

## Limitations
- **Idealized plant:**
  - one rigid hinge with an ideal torque actuator that holds its last torque;
  - viscous damping only;
  - no gravity, dry friction, contact, load, saturation, actuator-side loop, transport delay or stale feedback.

  The [this plant] results, in particular how little the joint drifted during the gap and how closely E2 returned to the baseline, depend on that. These are not claims about real actuators, and not a ranking of the policies.
- **Untested reasoning, stated only to bound the result:** if the joint had not kept moving during the gap (a held-position actuator, a load, or a gap in the acceleration phase), time-driven's large reference step would no longer be cancelled by the joint's advance.
- **One gap, at the most forgiving phase.** Mid-move, plan acceleration is near zero, so the held torque is close to what the plant needs. One length, N = 4: a scale motivated by Study 001's stalls, not an equivalence with them and not a general maximum.
- **One controller.** Questions A and the reference half of B hold for any controller. The torque mechanism, the excess local error and every number are specific to this PD and its gains.
- **Bit-exact agreement only on aarch64 with MuJoCo 3.17.0.** Elsewhere, expect agreement within the tolerances.
- **Numerical precision as stated in Checks:** one tolerance violation, reported, not relaxed.
- **The question of recovering lost phase (D)** is discussion only. No recovery policy was implemented.

## Evidence
- **`results/logs/{B0-time,B0-sample,E1-sample,E2-time}.csv.gz`:** per-tick logs, 20,000 ticks each, columns as protocol §4, with an exact float round trip.
- **`results/metrics.json`:** every metric per case, plus the derived ratios.
- **`results/checks.json`:**
  - equivalence, repeatability and pilot reproduction;
  - every step-sensitivity row (values, difference, allowance, pass);
  - convergence ratios;
  - the 25 µs metrics.
- **`results/config.json`:** parameters, cases, finer steps, and the model's sha256.
- **`results/provenance.json`:** commit, clean flag, versions.
- **`results/figures/`:** three figures, PNG and SVG; reruns are byte-identical.
- **`results/SHA256SUMS`.**
- **`posthoc/torque_terms.json`:** post-hoc torque split (amendment A5); not formal evidence.
