# Study 003 formal protocol — v1.0

**Status:** frozen when committed (the freeze commit is the commit that adds this version; `formal/results/*/provenance.json` records the commit each run used). Publication HOLD. Approved scope: [FORMAL-EXECUTION.md](FORMAL-EXECUTION.md). Prior evidence: the exploratory pilot ([REPORT.md](REPORT.md), [PREDICTIONS.md](PREDICTIONS.md), `pilot/`), kept unchanged. It is prior evidence, not a preregistered formal result. After the freeze, nothing changes silently: amendments are appended to §12 with the reason, and say whether they came before or after seeing formal results.

## 1. Subject
How does **information age** at a subsystem boundary arise, and how does it affect the command its consumer generates? Age is the subject. The state estimate and the shadow torque are instruments that make its consequence visible. Act I asks when the information comes from; Act II, how it becomes old; Act III, how much its age matters.

Out of scope: closed-loop behavior, random jitter, out-of-order delivery, velocity prediction, new controllers, multi-joint systems, middleware timing, temporal coherence (Direction C), multi-rate architecture (Study 004). Results are not generalized to hardware, to all queues or to all estimators.

## 2. Fixed inputs

| Item | Value |
|---|---|
| Recording | `studies/002-overrun-recovery/results/logs/B0-time.csv.gz` at `9d167e9439f137a10fa7a4b425e1123ce0ace9d0`, git blob `3750240570640add055b462922881082074f1c8e`, sha256 `d3006e37856cd12ff2c24190077c0de9c5b4d7d751a10c1e81d3c59abb49363c` |
| Config | `studies/002-overrun-recovery/results/config.json` at the same revision, git blob `44d733e6611150cdfbf4b2f3eb5ca9fb6df3a1b2`, sha256 `f39b25916d7681464ea70a66c136dc32f879f203ea505f8d50b9205f3eae2286` |
| Read by | `git show <rev>:<path>`; refused unless both the blob id and the sha256 match |
| Plant trajectory | the recorded pre-step q, q̇ at every 100 µs tick, identical in every condition; shadow commands are never applied |
| Controller | τ = Kp·(q_ref − q) − Kd·q̇, Kp = 9, Kd = 0.4 (from config); no feedforward, integral or saturation |
| Reference | q_ref(k) = quintic plan at k·T, T = physics_dt·steps_per_period (config), derived independently from the config parameters |
| Time base | integer ticks of 100 µs, 0 … 19,999 (the complete recording from t = 0, no prehistory); receiver releases at ticks 10k (1 kHz) |
| Window W | receiver releases 100 ms ≤ t < 1100 ms: 1000 releases |
| Environment | `formal/requirements.lock` (Python 3.10.12, aarch64); no MuJoCo, no new dependencies |

**Gate (before any condition):** at all 2000 release ticks of the recording, (a) the derived q_ref is bitwise equal to the recorded q_ref, (b) the fresh-replay τ is bitwise equal to the recorded τ, and (c) the zero-delay, phase-aligned (offset 0, spec order) pipeline produces τ bitwise equal to the fresh replay at every release from 0 ms. If the gate fails, the run stops. The failed run's output is kept, and any change is a §12 amendment with a new freeze. If another platform rounds differently, that is reported and explained; the gate is not relaxed.

## 3. Event semantics
- **Producer.** Captures at ticks c_n = o + n·P, where P is the capture period and o is the producer offset. Offsets are applied **modulo P**, so for 1 kHz the 2 and 2.5 ms offsets act as 0 and 0.5 ms. The first capture is at o. Observation n carries the recorded (q, q̇) at tick c_n.
- **Transport.** Observation n arrives at c_n + d_n, where d_n = delays[n mod len(delays)]. Delivery is in order by construction (checked). A zero delay delivers at the capture instant.
- **Stage.** One non-preemptive server with a fixed service time S. FIFO: an unbounded queue, oldest first. Latest-only: one waiting slot. A new capture replaces (discards) the waiting observation, never the one in service. A completed observation is delivered at its finish tick.
- **Same-instant order (spec, primary):** (1) complete and deliver finished work, including transport arrivals; (2) capture new observations (zero-delay transport delivers here); (3) start available work; (4) execute the receiver.
  - **Order variant `rx_first`:** the receiver executes before step 1.
  - **Order variant `start_first`:** step 3 runs before step 2, then once more after it. A capture that reaches an *idle, empty* server therefore still starts at its capture tick (idle-server rule, same in every order). At a completion that coincides with a capture, `start_first` starts the observation that was already waiting.
- **Receiver.** At each release t it consumes the **most recently delivered** observation and holds it until a newer one is delivered. Nothing held means no estimate (a startup state only; it must not occur in W).
- **Startup.** The pipeline starts empty at t = 0 with no prehistory. Startup is excluded by W: every release in W must hold an observation (check). For periodic schedules, W's mean is compared with the analytic cycle mean (§7.4). The overloaded FIFO has no steady state; its W statistics depend on time since t = 0 and are reported as such.
- **Incomplete observations:** captured but not delivered by the end of the recording (waiting, in service, or in transit with arrival ≥ 20,000), or still in the system at a window boundary. They are counted, never interpolated.

## 4. Conditions

### 4.1 Primary matrix (offset 0, spec order): ten source configurations

| ID | Act | Capture | Delivery | Estimators |
|---|---|---|---|---|
| `I-1k-d0` | I | 1 kHz | transport 0 ms | raw |
| `I-1k-d4` | I | 1 kHz | transport 4 ms | raw |
| `II-100-fifo-s80` | II | 100 Hz | stage 8.0 ms, FIFO | raw |
| `II-200-fifo-s80` | II | 200 Hz | stage 8.0 ms, FIFO | raw |
| `II-200-latest-s80` | II | 200 Hz | stage 8.0 ms, latest-only | raw |
| `II-100-fifo-s79` | II | 100 Hz | stage 7.9 ms, FIFO (robustness) | raw |
| `II-200-latest-s79` | II | 200 Hz | stage 7.9 ms, latest-only (robustness) | raw |
| `III-100-d8` | III | 100 Hz | transport 8 ms | raw, nominal, timestamp |
| `III-100-alt5-11` | III | 100 Hz | transport 5, 11, 5, 11 … ms (5 first) | raw, nominal, timestamp |
| `III-100-d11` | III | 100 Hz | transport 11 ms (wrong-mean control, nominal still 8 ms) | raw, nominal, timestamp |

`III-100-d8` raw and `II-100-fifo-s80` raw have the same delivery timeline. Both are computed, and their equivalence is shown (§8). The alternating stream is deterministic variability, not stochastic jitter. A timestamp-aware consumer knows every capture time.

### 4.2 Sensitivity (decided here, before any run; no other combinations)
- **Offsets:** all ten configurations at o ∈ {0, 0.1, …, 0.9, 2, 2.5} ms (12 values), spec order.
- **Orders:** all ten configurations at o = 0 under `rx_first` and `start_first`.
- **Reversed pattern `III-100-alt11-5`** (11 first): at all 12 offsets, spec order, all three estimators. It is a sensitivity variant, not a primary condition.

The primary comparisons stay at offset 0 and spec order. Sensitivity results are reported as ranges, including every contrary ranking.

## 5. Estimators (Act III; raw elsewhere)
For the held observation (capture c, arrival a) at release t:
- **raw:** q̂ = q_c.
- **nominal:** q̂ = q_c + q̇_c·h, with h = 8 ms + (t − a), the elapsed time since arrival included.
- **timestamp-aware:** q̂ = q_c + q̇_c·(t − c).

All three use q̂̇ = q̇_c (the received velocity, held). With zero mismatch (the d8 stream), nominal and timestamp-aware are identical by construction (check).

## 6. Metrics
**Age.**
- Receiver-sampled age at a release t is t − c of the held observation. Over W: mean, population sd, max, and p95 (nearest rank: sorted value number ⌈0.95·N⌉).
- Continuous-time age: the right-continuous function t − c(t), where a delivery takes effect at its instant, regardless of the receiver order. Its exact time average over W is the mean over ticks i ∈ W of (i − c_i), plus 0.5 tick. The two definitions are kept apart and labeled.

**Observation flow (per window).**
- Captured, delivered (completed), discarded (counted at the replacing capture's tick), and in-system at the window start and end. In-system at boundary b means captured before b, and neither delivered nor discarded before b. It splits into waiting and in service (stage) or in transit (transport).
- **Conservation, exact:** in-system(lo) + captured[lo, hi) = delivered[lo, hi) + discarded[lo, hi) + in-system(hi).
- Distinct observations consumed; delivered but never consumed.
- Waiting and in-flight counts at each release (mean, max).
- For observations delivered in W: queue wait (start − capture), service (arrival − start), transport delay (arrival − capture for transport), and arrival-to-use (first consumption − arrival).

**State and command (per release in W).**
- e_q = q̂ − q and e_q̇ = q̂̇ − q̇: signed mean, rms, max |·|.
- e = τ̂ − τ_fresh: signed mean, rms, max |·|, and the time of the max.
- Fresh τ rms.
- e_P = −Kp·e_q and e_D = −Kd·e_q̇: signed mean, rms, max |·|.
- Cross term E[e_P·e_D] and the **normalized inner product** E[e_P·e_D] / (rms(e_P)·rms(e_D)). The inner product is not a Pearson correlation: the means are not removed.
- Identity: E[e²] = E[e_P²] + E[e_D²] + 2·E[e_P·e_D]. RMS values and squared shares are therefore **not additive** without the cross term.

**Phases.**
- **Plan time** (from the pilot): P1 [100, 311), P2 [311, 600), P3 [600, 889), P4 [889, 1100) ms.
- **Joint time**, fixed method:
  - velocity v_k = recorded q̇ at release k; acceleration a_k = (v_{k+1} − v_{k−1}) / 2 ms, for k = 1 … 1998;
  - k_v = the first argmax of v_k; k_a+ = the first argmax of a_k over k ≤ k_v; k_a− = the first argmin of a_k over k ≥ k_v;
  - phases J1 [100, k_a+), J2 [k_a+, k_v), J3 [k_v, k_a−), J4 [k_a−, 1100) ms.

  Predicted boundaries (plan extrema + 46.7 ms lag, nearest release): 358, 647, 935 ms. Computed once, reported, never searched.
- **Post-pilot check PP1 (named):** [k_v − 300, k_v) vs [k_v, k_v + 300) ms. It tests the pilot's post-hoc joint-time observation; it was not preregistered there.

**Overload (II-200-fifo).**
- Delivery-age increment per completion (exact).
- Waiting backlog at each release vs the analytic count ⌊t/5 ms⌋ − ⌊t/8 ms⌋ (exact, offset 0).
- Least-squares slope over W of receiver age and of backlog against time. A staircase fluctuation is not a growth-rate failure.

**Rankings.** Position rms and command rms rankings are computed and reported separately: per stream and method, whole window and every phase, and at every offset.

**Numerics.**
- Integers (ticks, counts, ages in ticks, conservation) are exact.
- The gate, equivalences, nominal = timestamp on d8, and identical e_D across estimators are bitwise.
- Per-sample identity |e − (e_P + e_D)| ≤ 4·ε·s_i, where ε = 2⁻⁵² and s_i = Kp·(|q_ref − q̂| + |q_ref − q|) + Kd·(|q̂̇| + |q̇|). This bounds the rounding of the few operations involved.
- Squared identity: residual ≤ 1e-12·(E[e_P²] + E[e_D²]).
- Schedule age statistics vs §7 predictions: |Δ| ≤ 1e-9 ms.
- Reproduction of pilot values for the seven original configurations: relative |Δ| ≤ 1e-12 (summation order may differ).
- Plan-model error predictions are approximations: deviations are reported, and a relative deviation above 10 % is flagged, but it is not a pass/fail criterion.
- Report tables use 4 significant figures. Machine-readable outputs keep full precision.
- No significance tests: the runs are deterministic.

## 7. Predictions (written before execution)
Derived by `formal/derive_predictions.py`, which reads no recording. It uses closed-form schedule recursions (independent of the formal core's tick loop) and a plan-only error model (joint = plan delayed 46.7 ms). Full output: `formal/predictions.json`, frozen with this protocol. The pilot's own predictions (PREDICTIONS.md) stand unchanged.

### 7.1 Schedules: receiver-sampled age (ms), offset 0, spec order (exact)

| ID | mean | sd | max | p95 | continuous mean | captured / delivered in W |
|---|---|---|---|---|---|---|
| I-1k-d0 | 0 | 0 | 0 | 0 | 0.5 | 1000 / 1000 |
| I-1k-d4 | 4 | 0 | 4 | 4 | 4.5 | 1000 / 1000 |
| II-100-fifo-s80 | 12.5 | 2.872 | 17 | 17 | 13.0 | 100 / 100 |
| II-200-fifo-s80 | 232.0 | 108.26 | 420 | 401 | 232.5 | 200 / 125 |
| II-200-latest-s80 | 13.5 | 2.693 | 19 | 18 | 14.0 | 200 / 125 |
| II-100-fifo-s79 | 12.5 | 2.872 | 17 | 17 | 12.9 | 100 / 100 |
| II-200-latest-s79 | **14.29** | 2.707 | 20 | 19 | 14.324 | 200 / 127 |
| III-100-d8 | 12.5 | 2.872 | 17 | 17 | 13.0 | 100 / 100 |
| III-100-alt5-11 | 12.5 | 4.153 | 20 | 19 | 13.0 | 100 / 100 |
| III-100-d11 | 15.5 | 2.872 | 20 | 20 | 16.0 | 100 / 100 |

Mean receiver-sampled age against producer offset (ms):

| ID | 0 | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 2 | 2.5 | rx_first | start_first |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| I-1k-d0 | 0 | 0.9 | 0.8 | 0.7 | 0.6 | 0.5 | 0.4 | 0.3 | 0.2 | 0.1 | 0 | 0.5 | 1.0 | 0 |
| I-1k-d4 | 4.0 | 4.9 | 4.8 | 4.7 | 4.6 | 4.5 | 4.4 | 4.3 | 4.2 | 4.1 | 4.0 | 4.5 | 5.0 | 4.0 |
| II-100-fifo-s80 | 12.5 | 13.4 | 13.3 | 13.2 | 13.1 | 13.0 | 12.9 | 12.8 | 12.7 | 12.6 | 12.5 | 13.0 | 13.5 | 12.5 |
| II-200-fifo-s80 | 232.00 | 232.53 | 232.43 | 232.32 | 232.22 | 232.12 | 232.03 | 231.93 | 231.82 | 231.72 | 231.25 | 231.38 | 232.62 | 232.00 |
| II-200-latest-s80 | 13.5 | 14.4 | 14.3 | 14.2 | 14.1 | 14.0 | 13.9 | 13.8 | 13.7 | 13.6 | 13.5 | 14.0 | 14.5 | 14.5 |
| II-100-fifo-s79 | 12.5 | **12.4** | 13.3 | 13.2 | 13.1 | 13.0 | 12.9 | 12.8 | 12.7 | 12.6 | 12.5 | 13.0 | 12.5 | 12.5 |
| II-200-latest-s79 | 14.29 | 14.29 | 14.28 | 14.26 | 14.26 | 14.28 | 14.28 | 14.28 | 14.28 | 14.28 | 14.29 | 14.28 | 14.38 | 14.37 |
| III-100-d8, alt5-11, alt11-5 | 12.5 | 13.4 | 13.3 | 13.2 | 13.1 | 13.0 | 12.9 | 12.8 | 12.7 | 12.6 | 12.5 | 13.0 | 13.5 (d8, alt5-11) | 12.5 |
| III-100-d11 | 15.5 | 16.4 | 16.3 | 16.2 | 16.1 | 16.0 | 15.9 | 15.8 | 15.7 | 15.6 | 15.5 | 16.0 | 16.5 | 15.5 |

Mechanisms behind the new numbers:
- **7.9 ms, latest-only.** The server is always busy, so completions fall every 7.9 ms. The observation started at completion m waited (79·m mod 50) ticks. Because gcd(79, 50) = 1, those waits run through 0 … 4.9 ms evenly, a mean of 2.45 ms against 2.0 ms at 8 ms service. **The faster stage delivers older information** (receiver mean 14.29 vs 13.5 ms). The joint capture/service/receiver cycle is 395 ms, so W holds 2.53 cycles: the cycle mean is 14.253 ms and the W mean 14.29 ms. Completions rarely coincide with captures (every 395 ms), so `start_first` matters little (+0.08 ms) and offsets barely matter (14.26–14.29).
- **7.9 ms, 100 Hz FIFO.** No queue forms. A delivery at 7.9 ms waits for the next release, so receiver-sampled ages equal the 8 ms case except where the producer offset (0.1 ms) or `rx_first` moves the release relative to the delivery.

### 7.2 Act II overload (analytic)
- Delivery age 8 + 3n ms at completion n, so +3 ms per completion exactly.
- Receiver age slope 0.375 ms/ms. Waiting backlog ⌊t/5⌋ − ⌊t/8⌋, slope +75 per s (8 at 100 ms, 82 at 1099 ms).
- Completed 125 per s against 100 per s at 100 Hz.

### 7.3 Errors (plan model; approximate; offset 0, spec order)

| ID / estimator | q̂ − q rms (mrad) | signed mean (mrad) | τ err rms (N·m) | signed mean | e_P rms | e_D rms |
|---|---|---|---|---|---|---|
| I-1k-d4 raw | 4.78 | −4.00 | 0.0435 | +0.0361 | 0.0430 | 0.0066 |
| II-100-fifo-s80, s79, III-100-d8 raw | 15.33 | −12.48 | 0.140 | +0.113 | 0.138 | 0.0211 |
| II-200-fifo-s80 raw | 371 | −300 | 3.28 | +2.74 | 3.34 | 0.341 |
| II-200-latest-s80 raw | 16.45 | −13.48 | 0.150 | +0.122 | 0.148 | 0.0227 |
| II-200-latest-s79 raw | 17.34 | −14.23 | 0.158 | +0.129 | 0.156 | 0.0239 |
| III-100-d8 nominal = timestamp | 0.370 | −0.007 | 0.0244 | +0.0005 | 0.0033 | 0.0211 |
| III-100-alt5-11 raw / nominal / timestamp | 15.74 / 3.61 / 0.418 | −12.48 / **+1.79** / −0.007 | 0.143 / 0.0413 / 0.0254 | +0.113 / −0.0157 / +0.0004 | 0.142 / 0.0325 / 0.0038 | 0.0217 (all) |
| III-100-d11 raw / nominal / timestamp | 18.84 / 3.62 / 0.544 | −15.48 / **−3.00** / −0.011 | 0.172 / 0.0441 / 0.0308 | +0.140 / +0.0275 / +0.0006 | 0.170 / 0.0326 / 0.0049 | 0.0260 (all) |

Nominal mean horizon error: +1.8 ms (alt5-11 and alt11-5), −3.0 ms (d11), 0 (d8), exact. The alternating 5 ms observation is held 16 ms, the 11 ms one 4 ms.

**Phase predictions (plan model), command rms (N·m), nominal vs timestamp:**

| Stream | P1 | P2 | P3 | P4 | J1 | J2 | J3 | J4 |
|---|---|---|---|---|---|---|---|---|
| alt5-11 | **0.0173 < 0.0193** | 0.0334 > 0.0291 | 0.0560 > 0.0196 | 0.0443 > 0.0315 | **0.0197 < 0.0230** | 0.0369 > 0.0256 | 0.0573 > 0.0238 | 0.0404 > 0.0308 |
| d11 | 0.0285 > 0.0237 | 0.0672 > 0.0352 | 0.0353 > 0.0238 | **0.0225 < 0.0383** | 0.0357 > 0.0278 | 0.0671 > 0.0311 | **0.0275 < 0.0290** | **0.0241 < 0.0372** |

Bold = predicted phase counterexamples: the nominal method gives the smaller command error despite the worse position estimate. Timestamp-aware position rms is predicted smaller in every phase. Act I, I-1k-d4: J2 0.0602 vs J3 0.0506, so the error is lower in the decelerating joint phase. PP1 is predicted to agree.

### 7.4 Startup and cycles
Every configuration delivers before 100 ms. Cycle means (receiver-sampled, from 100 ms): 0, 4, 12.5, 13.5, 12.5, **14.253** (395 ms cycle), 12.5, 12.5 (20 ms cycle), 15.5. W holds whole cycles for every periodic schedule except II-200-latest-s79 (W mean 14.29).

## 8. Verification (tests on analytical fixtures before the freeze; gate and runs after it)
- Known schedules, including the latest-only 8 ms cycle 8, 11, 9, 12, 10 ms, the FIFO increments, and the alternating holds of 16 and 4 ms.
- Count conservation on every window and every configuration.
- Causal order: capture ≤ start ≤ arrival ≤ first use; a held capture ≤ the release tick (no future samples).
- Latest-only waiting ≤ 1; no preemption (arrival − start = S for every delivered stage observation).
- In-order transport.
- Startup state; equal-time rules for every order variant; idle-server rule; offsets modulo the period.
- The formal core's schedules equal the independent derivation's (`derive_predictions.schedule`) for every configuration, offset and order in §4.
- P/D decomposition identity; nominal = timestamp at zero mismatch; e_D identical across estimators.
- After the freeze, in the run: the gate; equivalence of II-100-fifo-s80 and III-100-d8 raw (identical delivery timeline and receiver logs); every check above on the recording run; reproduction of pilot values (§6).

## 9. Hypotheses (formal v1.0) and criteria
**H1 — fixed stale feedback changes the command, and age can arise without transport delay.**
- H1.1: I-1k-d4 has age exactly 4 ms at every release in W and τ error rms > 1e-9 N·m. *Falsified* if the error rms is ≤ 1e-9 N·m.
- H1.2: I-1k-d0 age is exactly (1 − φ) ms for φ ∈ (0, 1) ms, 0 at φ = 0, and 1 ms under `rx_first`. *Falsified* by any deviation.
- H1.3: the command equals fresh bitwise exactly when every W age is 0. Otherwise τ error rms > 0.

**H2 — an overloaded FIFO raises completed throughput yet accumulates age and backlog. Latest-only bounds waiting but may not beat 100 Hz FIFO.**
- H2.1 (II-200-fifo-s80): 125 completed in W vs 100; +3 ms delivery age per completion; backlog equal to the analytic count; receiver-age slope 0.375 ± 0.01 ms/ms; backlog slope 75 ± 1 per s. *Falsified* by any departure.
- H2.2 (latest-only, both service times): waiting ≤ 1, no preemption, max age ≤ 20 ms, |age slope| < 0.001 ms/ms. *Falsified* by any departure.
- H2.3 (ranking, predicted): latest-only mean age > 100 Hz FIFO mean age at every offset and order, for both service times. Command rms is ranked separately. Any offset or order where latest-only is younger, or gives the smaller command error, is reported as an exception.
- H2.4 (ratio sensitivity): II-200-latest-s79 mean age (14.29) > II-200-latest-s80 (13.5) at offset 0. If not, the prediction is *rejected*. This is a property of the 5 : 7.9 and 5 : 8 ratios, not a general law.

**H3 — knowing the capture time improves position reconstruction relative to an assumed latency, on a variable stream and on a wrong-mean stream, within the constant-velocity model's error.**
- H3.1: timestamp position rms < nominal position rms on alt5-11, alt11-5 and d11, at every offset. Nominal = timestamp bitwise on d8. *Falsified* by any exception.
- H3.2: receiver-sampled mean age is equal for d8, alt5-11 and alt11-5 at every offset (exact), with different sd and max. This is a property of these schedules over complete 20 ms cycles, not a general property of delivery.
- H3.3: nominal mean horizon error is exactly +1.8 ms (alternating), −3.0 ms (d11) and 0 (d8), at offset 0.
- H3.4: e_D is identical across estimators (bitwise). The whole-window command rms ranking is predicted timestamp < nominal on alt5-11 and d11, with the §7.3 phase counterexamples. Observed phase rankings are reported, whichever way they go.

A prediction that fails is reported where its hypothesis is reported, with the same prominence as one that holds.

## 10. Execution and reproducibility
1. Freeze commit: this protocol, `formal/` (core, metrics, runner, figures, verifier, derivation, predictions.json, tests, requirements.lock). Tests pass on analytical fixtures (`pytest -m "not recording"`).
2. Run A, from the clean freeze commit: `python formal/run_formal.py --out formal/results/run-A`. It refuses a dirty tree and runs the gate first.
3. Run B, an independent repeat: a separate `git worktree` checkout of the same commit, a fresh process, the same locked environment, output to its own directory and copied to `formal/results/run-B`.
4. `python formal/verify_repeat.py formal/results/run-A formal/results/run-B` compares every numerical output byte for byte. Run metadata (`provenance.json`: times, paths, command) is compared separately and may differ.
5. Figures from run A. RESULTS.md. Evidence commit. Push the private branch `study-003-formal` only.

## 11. Reporting
Each finding is labeled **schedule** (a function of the event timing only), **estimator/control-law** (depends on the PD and the estimator), or **this recording** (depends on this plant and motion). Conceptual quantities, such as the plan model and analytic cycles, are labeled apart from measured-simulation quantities. Nothing here is a claim about closed loop, hardware, all queues or all estimators.

---
## 12. Amendment log (after the freeze)
(none)
