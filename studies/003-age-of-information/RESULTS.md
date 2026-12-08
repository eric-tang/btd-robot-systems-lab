# Study 003 formal results — The Age of Information

**Status:** formal engineering return, 2026-12-03, protocol [PROTOCOL.md](PROTOCOL.md) v1.0. Synthetic delivery conditions applied to a simulated recording; shadow commands never applied to a plant. Labels: **[schedule]** = a function of event timing only; **[estimator]** = depends on the PD law and the estimator; **[recording]** = depends on this plant and motion.

## 1. Provenance and reproducibility

| Item | Value |
|---|---|
| Freeze and execution commit | `f4751856e3ad0fd20aecda8f215b7743edfb81e0` (clean tree; nothing in it touched the recording) |
| Protocol at freeze | sha256 `d1c5006705bae60a548148347ed1d61902951742bb77743a70de855519b22a23` (the published PROTOCOL.md; `sha256sum PROTOCOL.md` checks it) |
| Predictions | `formal/predictions.json`, sha256 `e0bbbb6e4604f5956751d25a64afa98439eaf555765d6e0ac15c3ce8a3bdb877`, frozen with the protocol |
| Inputs | recording blob `37502405…`, sha256 `d3006e37…`; config blob `44d733e6…`, sha256 `f39b2591…` at `9d167e9`; verified on load |
| Environment | `formal/requirements.lock`: Python 3.10.12, numpy 2.2.6, matplotlib 3.10.9, aarch64 |
| Run A | `cd formal && ../.venv/bin/python run_formal.py --out results/run-A`, from the main checkout |
| Run B | the same command in a separate `git worktree` of the same commit, fresh process, same environment. Not published: its numerical files are identical to run A's (below) |
| Repeat | `verify_repeat.py`: **all 39 numerical files byte-identical** and matching their `SHA256SUMS`. Only run metadata differs (branch name, since the worktree is detached; output path; times). Report: `formal/results/repeat-verification.json` |
| Checks | gate passed; **1608 of 1608** checks passed (`run-A/checks.json`) |

**Gate.** At all 2000 releases: derived q_ref bitwise equal to the recorded value; fresh-replay τ bitwise equal (max |Δ| = 0); zero-delay, phase-aligned pipeline τ bitwise equal to fresh. The recording gate tests (4) passed after the freeze.

**Verification.**
- Count conservation holds on every window, phase, offset and order.
- Causal order holds (capture ≤ start ≤ arrival ≤ first use), with no future samples, in-order delivery, latest-only waiting ≤ 1, no preemption, and a held observation at every release in W.
- P/D identity: per-sample residual ≤ 2.7e-15 N·m; squared-identity residual ≤ 3.3e-16 N²·m².
- II-100-fifo-s80 and III-100-d8 have identical delivery timelines and bitwise-equal raw τ.
- e_D is identical across estimators; nominal = timestamp bitwise on d8.
- The independent formal implementation reproduces the pilot's values for the seven original configurations to a **maximum relative deviation of 1.6e-16**.
- Schedule predictions are **exact in all 152 configuration/variant rows**.
- The plan-model error predictions are within 2.7 % in all 192 comparisons; none was flagged at 10 %.

## 2. Primary results (offset 0, spec order, W = [100, 1100) ms, 1000 releases)

| ID | age mean / sd / max / p95 (ms) | continuous mean | captured / delivered / discarded | waiting max | q̂ − q mean / rms (mrad) | τ err mean / rms / max (N·m) | e_P rms | e_D rms | 2E[e_P·e_D] (N²·m²) | norm. inner product |
|---|---|---|---|---|---|---|---|---|---|---|
| I-1k-d0 | 0 / 0 / 0 / 0 | 0.5 | 1000 / 1000 / 0 | 0 | 0 / 0 | 0 (bitwise) | 0 | 0 | 0 | — |
| I-1k-d4 | 4 / 0 / 4 / 4 | 4.5 | 1000 / 1000 / 0 | 0 | −4.00 / 4.78 | +0.0361 / 0.0435 / 0.0686 | 0.0430 | 0.0066 | +3.8e-7 | 0.001 |
| II-100-fifo-s80 | 12.5 / 2.87 / 17 / 17 | 13.0 | 100 / 100 / 0 | 0 | −12.49 / 15.33 | +0.113 / 0.140 / 0.291 | 0.138 | 0.0211 | +5.0e-6 | 0.001 |
| II-200-fifo-s80 | 232 / 108.3 / 420 / 401 | 232.5 | 200 / 125 / 0 | 83 | −299.5 / 370.8 | +2.74 / 3.29 / 4.96 | 3.34 | 0.341 | −0.452 | −0.198 |
| II-200-latest-s80 | 13.5 / 2.69 / 19 / 18 | 14.0 | 200 / 125 / 75 | 1 | −13.49 / 16.45 | +0.122 / 0.150 / 0.325 | 0.148 | 0.0226 | +6.4e-6 | 0.001 |
| II-100-fifo-s79 | 12.5 / 2.87 / 17 / 17 | 12.9 | 100 / 100 / 0 | 0 | −12.49 / 15.33 | +0.113 / 0.140 / 0.291 | 0.138 | 0.0211 | +5.0e-6 | 0.001 |
| II-200-latest-s79 | **14.29** / 2.71 / 20 / 19 | 14.32 | 200 / 127 / 74 | 1 | −14.24 / 17.34 | +0.129 / 0.158 / 0.342 | 0.156 | 0.0239 | +6.7e-6 | 0.001 |
| III-100-d8 raw | 12.5 / 2.87 / 17 / 17 | 13.0 | 100 / 100 / 0 | 0 | −12.49 / 15.33 | +0.113 / 0.140 / 0.291 | 0.138 | 0.0211 | +5.0e-6 | 0.001 |
| III-100-d8 nominal = timestamp | 〃 | 〃 | 〃 | 〃 | −0.007 / 0.372 | +0.0005 / 0.0244 / 0.0470 | 0.0033 | 0.0211 | +1.4e-4 | 0.982 |
| III-100-alt5-11 raw | 12.5 / 4.15 / 20 / 19 | 13.0 | 100 / 100 / 0 | 0 | −12.49 / 15.74 | +0.113 / 0.143 / 0.343 | 0.142 | 0.0217 | +5.3e-6 | 0.001 |
| III-100-alt5-11 nominal | 〃 | 〃 | 〃 | 〃 | **+1.79** / 3.61 | **−0.0157** / 0.0413 / 0.0864 | 0.0325 | 0.0217 | +1.8e-4 | 0.127 |
| III-100-alt5-11 timestamp | 〃 | 〃 | 〃 | 〃 | −0.008 / 0.420 | +0.0005 / 0.0254 / 0.0568 | 0.0038 | 0.0217 | +1.6e-4 | 0.972 |
| III-100-d11 raw | 15.5 / 2.87 / 20 / 20 | 16.0 | 100 / 100 / 0 | 0 | −15.49 / 18.84 | +0.140 / 0.172 / 0.343 | 0.170 | 0.0259 | +8.1e-6 | 0.001 |
| III-100-d11 nominal | 〃 | 〃 | 〃 | 〃 | **−3.01** / 3.62 | **+0.0276** / 0.0440 / 0.0840 | 0.0326 | 0.0259 | +2.1e-4 | 0.123 |
| III-100-d11 timestamp | 〃 | 〃 | 〃 | 〃 | −0.012 / 0.546 | +0.0006 / 0.0308 / 0.0569 | 0.0049 | 0.0259 | +2.5e-4 | 0.987 |

- **Fresh command:** rms 0.0476 N·m in W.
- **Nominal mean horizon error:** +1.800 ms (alt5-11 and alt11-5), −3.000 ms (d11), 0 (d8).
- **Reversed pattern alt11-5:** equal to alt5-11 in age statistics. τ rms is equal to 3 significant figures (nominal 0.0413, timestamp 0.0253).
- **Squared-error identity:** E[e²] = E[e_P²] + E[e_D²] + 2E[e_P·e_D] holds in every row. RMS values do not add.

Machine-readable outputs:
- `run-A/tables/`: `primary_window.csv`, `primary_phases.csv`, `sensitivity.csv`, `rankings_act3.csv`, `rankings_act2.csv`.
- `run-A/summary/`: the full JSON summaries.
- `run-A/logs/`: per-observation and per-release logs.

**Joint-time phases (fixed method, computed once):**
- boundaries: acceleration maximum 358 ms, velocity peak 647 ms, acceleration minimum 935 ms;
- these equal the plan-model prediction (358, 647, 935);
- phases: J1 [100, 358), J2 [358, 647), J3 [647, 935), J4 [935, 1100); PP1 is [347, 647) vs [647, 947).

## 3. Hypotheses

### H1 — fixed stale feedback changes the command; age arises without transport delay — **supported (all criteria)**
- **H1.1 [schedule + estimator]:** I-1k-d4 has age exactly 4 ms at every release. The command error rms is 0.0435 N·m, 0.91× the fresh command's own rms.
- **H1.2 [schedule]:** with zero delay, age is exactly (1 − φ) ms for every φ from 0.1 to 0.9 ms, 0 at φ = 0 and at 2 ms (≡ 0 mod 1 ms), 0.5 ms at 2.5 ms, and 1 ms under `rx_first`.
- **H1.3:** the command equals fresh bitwise exactly in the variants with zero age: φ = 0, 2 ms, and `start_first`.
  - Every other variant has a nonzero error, linear in age: 0.0109 N·m rms per ms.
  - With zero transport delay, a 0.1 ms phase gives 0.9 ms of age and a command error of **21 % of the command** (0.0098 N·m rms).
- **Phases [estimator + recording]:**
  - In plan time, P3 (0.0566) > P2 (0.0552) and P4 > P1.
  - In joint time, the decelerating phase is lower: J3 0.0507 < J2 0.0602. **PP1** at matched speed: 0.0498 after vs 0.0595 before the velocity peak.
  - Mechanism: e_P and e_D add while the joint accelerates (normalized inner product +0.79 to +0.96) and oppose while it decelerates (−0.68 to −0.95). The plan-time phase labels sit about 47 ms ahead of the joint.
  - Over the whole window the inner product is 0.001: the phases cancel, and the whole-window split hides this structure.

### H2 — overloaded FIFO: more throughput, accumulating age; latest-only bounds waiting but may not beat 100 Hz FIFO — **supported; the "may not beat" clause holds in every variant tested**
- **H2.1 [schedule]:**
  - 125 completed vs 100 at 100 Hz.
  - Delivery age rises exactly +3 ms per completion; queue wait is 36–408 ms (mean 222).
  - The waiting backlog equals ⌊t/5⌋ − ⌊t/8⌋ at every release.
  - Fitted slopes: age 0.37498 ms/ms, backlog 74.99 per s (analytic 0.375 and 75). The backlog runs from 8 at the window start to 83 (max in W).
  - Window statistics (mean 232 ms) are a function of time since t = 0, not a property of the condition.
- **H2.2 [schedule]:** latest-only waiting ≤ 1, no preemption, max age 19 ms (8 ms service) and 20 ms (7.9 ms). The age slope is within ±1e-4 ms/ms of zero.
- **H2.3 [schedule; command: estimator]:** latest-only is older than 100 Hz FIFO in **all 14 variants** (12 offsets, 2 orders) for **both** service times: +0.98 to +2.0 ms. Its command error is larger in all 28 comparisons. **No exception occurred.**
- **H2.4 [schedule] — supported, and counter-intuitive:** at 200 Hz latest-only, the faster stage (7.9 ms) delivers **older** information than 8 ms: mean 14.29 vs 13.50 ms; command rms 0.158 vs 0.150 N·m.
  - With 7.9 ms service the start-time waits sweep 0–4.9 ms evenly (mean 2.46 ms); with 8 ms they cycle 0, 3, 1, 4, 2 ms (mean 2.0).
  - Deliveries off the 1 ms grid also wait for the next release (mean arrival-to-use 0.46 ms vs 0).
  - The 7.9 ms stage is almost insensitive to offset (14.265–14.290 ms) and to order (+0.08–0.09 ms). The 8 ms stage moves by up to 1 ms with either, because its completions coincide with captures every 40 ms.
  - The W mean (14.29) differs from the 395 ms cycle mean (14.253) because W holds 2.53 cycles.
  - This is a property of the 5 : 7.9 and 5 : 8 ratios, not a law about faster stages.

### H3 — knowing the capture time improves position reconstruction — **supported for position; not for the command in every phase**
- **H3.1 [estimator]:** timestamp position rms < nominal on alt5-11, alt11-5 and d11 at **every offset and order** (0.42 vs 3.61 and 0.55 vs 3.62 mrad at φ = 0). Nominal = timestamp bitwise on d8.
- **H3.2 [schedule]:** d8, alt5-11 and alt11-5 have equal receiver-sampled mean age at all 12 offsets and both orders.
  - It is exact in integer ticks (identical tick sums). The float window means differ by ≤ 4e-15 ms of summation rounding.
  - The spread differs: sd 2.87 vs 4.15 ms, max 17 vs 20 ms.
  - The equality follows from periodic capture, in-order delivery and whole 20 ms cycles in W. It is not a general property of delivery.
- **H3.3 [schedule]:** nominal mean horizon error is exactly +1.8 ms on both alternating patterns, −3.0 ms on d11 and 0 on d8.
  - Mechanism: the 5 ms observation is held 16 ms, the 11 ms one 4 ms.
  - Consequences: position bias +1.79 mrad and command bias −0.0157 N·m (alternating); −3.01 mrad and +0.0276 N·m (d11).
- **H3.4 [estimator + recording]:**
  - e_D is identical across estimators (bitwise).
  - Whole window: timestamp < nominal in command rms on alt5-11, alt11-5 and d11, at every offset and order.
  - Every predicted phase counterexample occurred, in all 14 variants (12 for alt11-5): nominal has the **smaller command error** despite the larger position error in alt P1 and J1, and in d11 P4, J3 and J4 (and PP1-after).
  - For timestamp-aware, the derivative path carries most of the remaining error: E[e_D²] / E[e²] = 0.748 (d8), 0.730 (alt5-11), 0.709 (d11).

## 4. Exceptions and contrary observations (reported with the same weight)
1. **Compensation worse than no compensation [estimator + recording], not stated in the protocol.**
   - On both alternating patterns, in J4 (935–1100 ms), the command ranking is **timestamp < raw < nominal**: raw 0.0371 vs nominal 0.0405 N·m. Raw's position error is 3.5× larger (6.77 vs 1.92 mrad).
   - The frozen `predictions.json` contains it (model: raw 0.0368, nominal 0.0404), but PROTOCOL §7.3 compared only nominal with timestamp, so it was not called out before the run.
   - Mechanism: in J4 raw's e_P (+, lagging position) cancels its e_D (−, decelerating). Nominal's +1.8 ms lead flips e_P negative, so it adds to e_D.
   - It holds in all 14 variants.
2. **Better position, worse command:** the five predicted phase counterexamples in H3.4 occurred. Position and command rankings must be read separately; position never contradicts timestamp < nominal < raw.
3. **Faster stage, older information** (H2.4), and latest-only never beat 100 Hz FIFO in any variant (H2.3).
4. **A whole-window inner product near 0 hides phase structure** (H1). The ±0.8–0.95 phase values cancel over the window.
5. **Reporting caveats (no result changed):**
   - (a) `overload.backlog_equals_analytic` is written for every stage, but the formula applies only to the overloaded FIFO (True there). Its False for the other stages means "not applicable"; it is not among the checks.
   - (b) H3.2 "exact" is established on integer tick sums (see above).
6. **Figure layout, changed after the results (presentation only):** legend and annotation placement in `figures_formal.py`. No data, metric or encoding changed; the frozen script's renders are kept in `formal/results/figures/v1.0-frozen-script-render/`.

No prediction was rejected outright. The plan-model error predictions were within 2.7 %, and every schedule prediction was exact. The formal predictions were made with the pilot in view (the pilot is prior evidence), so agreement is expected and is a weak test. The new conditions (7.9 ms, d11, the reversed pattern, the joint phases) are the stronger part of the test.

## 5. Sensitivity ranges (spec order, 12 offsets; full grid in `tables/sensitivity.csv`)

| ID | mean age range (ms) | τ err rms range (N·m) |
|---|---|---|
| I-1k-d0 | 0 … 0.9 | 0 … 0.0098 |
| I-1k-d4 | 4.0 … 4.9 | 0.0435 … 0.0533 |
| II-100-fifo-s80 / s79 | 12.5 … 13.4 / 12.4 … 13.3 | 0.140 … 0.149 / 0.139 … 0.148 |
| II-200-fifo-s80 | 231.25 … 232.53 | 3.278 … 3.292 |
| II-200-latest-s80 / s79 | 13.5 … 14.4 / 14.265 … 14.290 | 0.150 … 0.159 / 0.1577 … 0.1579 |
| III d8 · alt5-11 · alt11-5 (raw) | 12.5 … 13.4 | 0.140 … 0.149 · 0.143 … 0.153 · 0.143 … 0.153 |
| III d11 (raw) | 15.5 … 16.4 | 0.172 … 0.181 |
| III nominal: d8 · alt · d11 | | 0.0244 … 0.0263 · 0.0413 … 0.0425 · 0.0440 … 0.0454 |
| III timestamp: d8 · alt · d11 | | 0.0244 … 0.0263 · 0.0253 … 0.0272 · 0.0308 … 0.0328 |

Rankings (Act II latest vs FIFO; Act III position and command in W and every phase) are **identical across all offsets and orders**. No contrary ranking appears in any sensitivity variant.

## 6. Figures (`formal/results/figures/`)
- **F1:** (a) schedule diagram (conceptual) of the zero-delay phase effect; (b) measured mean age against producer offset; (c) measured 4 ms command error with e_P and e_D.
- **F2:** (a, b) measured FIFO age and backlog growth with analytic slope lines; (c) bounded-queue age timelines; (d) robustness of the 8 vs 7.9 ms stages across offsets.
- **F3:** (a) equal-mean age shapes; (b) nominal horizon error showing the hold-weighting bias; (c) position rms against command mean-square split into E[e_P²], E[e_D²], 2E[e_P·e_D].

## 7. Confidence boundaries and limitations
- **Exact (schedule):** every age, count, conservation, slope and ordering statement, for these periods, service times, offsets and orders. Bitwise reproducible; independently derived.
- **Deterministic simulation (estimator + recording):** command and state errors for one recorded motion of one simulated plant under one feedforward-free PD, with ideal state measurement (MuJoCo velocity; no noise, quantization or differentiation lag). Magnitudes relative to the fresh command depend on this controller, whose command is a small difference of large P and D terms.
- **Open-loop shadow:** command error is not motion error. No closed-loop statement is made.
- **Not covered:** random jitter, reordering (spread ≥ period), discards on transport, other service ratios, other estimators (velocity is held by design), hardware, middleware.
- The 7.9 ms result rests on two service values; it shows ratio sensitivity, not a trend.
- The overloaded FIFO's statistics depend on the start time (t = 0, empty).
- No significance statements: the runs are deterministic and repeat byte-identically.

## 8. ROS 2 companion
Proposed as future work; not implemented, not evidence, and not part of this release.
