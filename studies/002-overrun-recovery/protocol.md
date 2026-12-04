# Study 002 protocol — v1.0, frozen 2026-11-30

Frozen after the pilot review (PILOT-REVIEW.md). The freeze commit is the commit that adds this version; `results/provenance.json` records the commit the formal run used. After the freeze, change nothing silently: log amendments in NOTES.md with the reason, and say whether they came before or after seeing formal results. The draft this replaces is in git history (commit 3a4e386).

## 1. System (fixed for every run)

| Item | Value |
|---|---|
| Simulator | MuJoCo 3.17.0, native Python API (`requirements.txt` pins every dependency) |
| Model | `model.xml`: one hinge about z, inertia 0.01 kg·m² about the axis (explicit `inertial`), viscous joint damping b = 0.02 N·m·s/rad, motor with gear 1, no gravity, contacts disabled, no geoms, no control or force limits |
| Integrator, step | `implicitfast`, physics step 100 µs |
| Control | PD, τ = Kp·(q_ref − q) − Kd·q̇, Kp = 9 N·m/rad, Kd = 0.4 N·m·s/rad; no feedforward, integral or reference-velocity term; no saturation (commanded torque = applied torque, both logged) |
| Control period | T = 1 ms = 10 physics steps |
| Initial state | q = 0, q̇ = 0 |
| Motion | q_d(t): hold 0 rad, quintic 0 → 1 rad from 0.1 s to 1.1 s (zero velocity and acceleration at both ends), hold 1 rad |
| Horizon | 2.0 s of physical time (20,000 ticks), every run |
| Gap | suppress releases k = 600 … 603 (a = 600, N = 4): last update k = 599, first resumed k = 604; 5 ms between executed updates |
| Recovery window | 0.2 s after resumption |

The gap is at mid-motion: plan velocity at its peak (1.875 rad/s) and plan acceleration near zero. That isolates reference semantics and is the most forgiving phase for a held torque. N = 4 is motivated by the stall lengths Study 001 measured (FIFO first waits, median 3.7 ms; loaded runs skipped 3–7 releases at a time). It is a scale, not an equivalence and not a general maximum.

## 2. Execution semantics
Integer physics ticks i; a release is scheduled every 10 ticks (k = i / 10). At an executed release: read the current q and q̇, evaluate the reference, compute and set the torque, then step physics. Between releases the last torque is held; the plant never pauses. A gap suppresses exactly releases a … a+N−1, with no catch-up calls. Reference clock: time-driven k·T; sample-driven j·T, where j counts previously executed updates. Every logged value is pre-step (the state before `mj_step` at tick i, and the command applied during that step). Time is the integer tick times the physics step; MuJoCo's accumulated `data.time` is logged separately. The gap flag is defined on integer ticks: a·10 ≤ i < (a+N)·10.

## 3. Cases
- **B0:** no gap, both policies. Bitwise equivalence check; B0 time-driven is the baseline for every comparison.
- **E1:** sample-driven with the gap.
- **E2:** time-driven with the same gap.

One deterministic run per case. No parameter sweep, no repeated runs beyond the repeatability check, no third policy.

## 4. Logs and metrics
Per-tick logs (gzip CSV, exact float round trip): tick, t, mj_time, plan q_d(t), unclipped reference clock, phase lag (at executed updates only), delivered q_ref, q, q̇, commanded and applied torque, scheduled, executed, gap flag.

Definitions (`analysis.py`). r is the resumption tick, (a+N)·10 = 6040.
- **Phase lag at resumption:** k·T − clock at r. Algorithmic: N·T (sample-driven) or 0 (time-driven).
- **Reference step:** q_ref[r] − q_ref[r−1], and its fixed-state proportional term Kp·step. Reported separately from the **measured torque change** τ[r] − τ[r−1].
- **Baseline comparisons, at matched physical time:** the baseline's one-period reference step at r, and its torque change over the same interval as the gap run's (from the last update before the gap to r).
- **Deviation from the baseline:** q − q_baseline at r, and its maximum magnitude from r to the end.
- **Shifted-baseline check (added at the freeze, after the pilot):** max |q(t) − q_baseline(t − lag)| from the end of the recovery window to the end of the run. It tests the pilot's description "follows the plan about 4 ms late" directly.
- **Errors:** local error = q_ref − q; plan error = q_d(t) − q. RMSE and peak magnitude over the window [a·T, r + 0.2 s) and over the whole run. RMSE is a time average over physics ticks. The baseline's own (absolute) errors are reported alongside, not only the excess over them.
- **Peaks:** peak |τ| and peak |q̇|, over the window and the whole run.

Three different things are kept apart: phase lag (a clock quantity), deviation from the no-gap baseline, and absolute plan error (which the baseline also has: the PD without feedforward lags the plan by about 88 mrad at peak speed).

## 5. Numerical checks and tolerances
- **Equivalence:** B0's two policies are bitwise identical (clock, q_ref, q, q̇, τ).
- **Repeatability:** all four runs repeated in the same process are bitwise identical.
- **Continuity with the pilot:** every metric the pilot reported is reproduced exactly. Dynamics and metric code are unchanged; only the gap flag's implementation changed (integer ticks), and it plays no part in the dynamics.
- **Step sensitivity (the formal check):** rerun all cases at 50 µs (20 steps per period; control schedule, gap and every other parameter unchanged). For each metric x, with x₁ at 100 µs and x₂ at 50 µs:

  **pass if |x₁ − x₂| ≤ atol(unit) + rtol · max(|x₁|, |x₂|)**, with rtol = 1e-3 and

  | Unit | atol | Why this floor |
  |---|---|---|
  | angle (rad) | 2e-8 (20 nrad) | 5 % of the smallest reported angle (deviation at resumption, about 0.4 µrad, which is interpreted only as an order of magnitude); 0.5 % of the time-driven post-gap deviation (about 4 µrad) |
  | torque (N·m) | 1e-6 (1 µN·m) | 1 % of the smallest torque difference interpreted (time-driven torque change vs the baseline's, about 0.1 mN·m) |
  | velocity (rad/s) | 1e-5 | 0.04 % of the smallest velocity difference interpreted (the 0.03 rad/s peak-velocity change) |
  | time (s) | 1e-12 | float rounding only; physical times must agree |

  Tick counts (resumption tick, window ticks) differ by design between steps and are not compared; the physical times derived from them are. The combined form keeps a relative test from becoming unstable for quantities near zero.

  **Pilot-informed, disclosed.** The pilot first claimed "every metric within 3.5e-4 relative"; that was wrong. Recomputed per metric (NOTES, 2026-11-30 freeze entry), the largest relative differences were 1.6 % (deviation at resumption, 6.6 nrad absolute) and 5.6e-4 (local RMSE). The floors above were set with those numbers in view, from the reasoning in the table, not tuned to them: the smallest margin in the pilot data is about 1.75× (local RMSE). Any formal violation is reported as a violation, with its size, and the affected metric is reported with the precision the check supports. Tolerances are not relaxed after the run.
- **Convergence order (supporting, no pass/fail):** a third run set at 25 µs. The ratio of the 100→50 µs change to the 50→25 µs change should be about 2 (first order). Then the 100 µs discretization error of a metric is about twice its 100→50 µs change, which sets the precision each metric is reported with.

## 6. Predictions
**Pilot predictions** (NOTES, "Pilot setup", written before the pilot metrics existed) are preserved verbatim and re-evaluated on the formal data, including prediction 5, which the pilot found partly wrong.

**Formal-run expectations, written before the formal run:**
- **F1:** the formal metrics reproduce the pilot's values exactly; B0 equivalence and repeatability hold bitwise.
- **F2:** every step-sensitivity comparison passes; convergence ratios are about 2.
- **F3 (shifted-baseline check):** after the recovery window, E1 equals the baseline delayed by 4 ms to about 0.15 mrad, i.e. a few percent of its 7.4 mrad maximum deviation. Reasoning: at resumption E1 sits about v·N·T ≈ 7.5 mrad ahead of the delayed baseline with nearly equal velocity; that offset decays with the closed loop (ζ = 0.7, ω_n = 30 rad/s), envelope about 1.4·e^(−21·0.2) ≈ 2 % after 0.2 s. For E2 (lag 0) the check equals its post-recovery deviation from the baseline, ≤ 4.3 µrad.

## 7. How results are reported
Each finding is labeled by what it depends on:
1. **Algorithmic (any controller, any plant):** phase lag, the clock at resumption, the delivered reference sequence and its steps, the delayed completion. Functions of the plan and the release schedule only.
2. **Control-law and state dependent:** how a reference step becomes a torque step (PD on fresh state: the joint moved during the gap, so the error changed), the excess local error from a delayed plan (no feedforward).
3. **Conditional physical outcome (this plant and actuator model):** how far the joint drifted during the gap, and how closely it returned to the baseline. These depend on an ideal torque actuator holding the last torque, viscous damping only, and no gravity, dry friction, contact, load, saturation or actuator-side loop. They are not claims about real actuators.

## 8. Acceptance and stop rule
Tests (`pytest`) must pass at the freeze commit: plant known answers, the gap and release schedule, held torque and continuous plant motion, resumption clocks, off-by-one boundaries, lag logged only at updates, integer-tick time and gap flag, repeatability, metric definitions on synthetic logs with known answers, tolerance logic and the log round trip. Then the formal run, from a clean study directory: `python analysis.py results` writes `results/` (per-tick logs, config, metrics, checks, provenance, figures, SHA256SUMS). Stop when questions A–C are answered by B0/E1/E2. Report null or surprising outcomes. This is not safety qualification, real-time performance evidence or a general statement about physical actuators.

## 9. Not evidence
The embedded article video replays logged data and is not evidence. Its 40 ms case is a synthetic illustration, run with the same parameters and kept with its own data and config, separately from `results/`. It is not evidence of how often such gaps occur, or of Study 001's stalls.

---

## Amendment log (after the freeze)
Everything above this line is frozen v1.0 and unchanged. Each later change is listed here: what changed, why, whether it came before or after the formal results were seen, and what it does not change. Details are in the NOTES entry named. **Main topic, unchanged:** questions A–C (PLAN.md) answered by B0/E1/E2 under §1–§8. Anything that does not serve A–C, or the article's explanation of them, is out of scope.

| # | Date | Change | Before or after results | Does not change | NOTES entry |
|---|---|---|---|---|---|
| A1 | 2026-11-30 | Embedded video drafts (2D replay of `results/logs`) plus a synthetic 40 ms illustration with its own logs and config (§9 anticipated both) | after | any metric, tolerance, check or verdict; `results/` | "Embedded video drafts" |
| A2 | 2026-11-30 | Release candidate inventory (`release/study-002.md`, MANIFEST rows), proposed and unreviewed | after | study content | same |
| A3 | 2026-11-30 | MuJoCo-rendered video view: render-only model from `model.xml`, GPU via EGL default display; `video/requirements.txt` | after | `model.xml` (hash checked by a test), the frozen `requirements.txt`, `results/` | "MuJoCo-rendered video view" |
| A4 | 2026-11-30 | Noted, not changed: `model.xml`'s header comment still says "PILOT … not frozen" | after | the file, so that its recorded hash stays valid | same |
| A5 | 2026-12-01 | **Post-hoc analysis:** split the commanded torque at the last pre-gap update and at resumption into P = Kp·(q_ref − q) and D = −Kd·q̇. Read from `results/logs` by a separate script; output in `posthoc/`; reported in RESULTS under a post-hoc heading | after (prompted by reading the logs while redesigning the video) | the frozen metrics, `analysis.py`, `results/`, any verdict. It explains question B's mechanism; it adds no new question | "Video redesign and post-hoc torque split" |
| A6 | 2026-12-01 | **Explanatory video clips** replace the draft cut as the proposed article video: (1) "rubber band", (2) "two clocks", (3) the rubber band with the 40 ms illustration. Earlier drafts kept | after | evidence; parameters; the 40 ms illustration data (reused, not rerun) | same |
| A7 | 2026-12-01 | Outcome of A5/A6 recorded, with four deviations from the A6 intent (camera follows the no-gap arm; lead gauge added; values cross-checked against, not read from, `posthoc/torque_terms.json`; acceptance values added during frame review) | after | same as A5/A6 | "Clips and post-hoc split: outcome" |
| A8 | 2026-12-01 | Editorial: article fact check (`ARTICLE-FACT-CHECK.md`), proposed article figures replotted from `results/logs` (`editorial/`), and one featured conceptual animation (`video/featured/`) per EDITORIAL-HANDOFF.md | after | `results/`, analysis and experiment code, `model.xml`, every metric and verdict; the article prose (not edited) | "Article fact check and featured animation: intent" |
