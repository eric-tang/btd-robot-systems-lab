# Study 003 — The Age of Information

**How old is the information a controller acts on, and what does that age do to its command?**

**Status:** complete. The protocol was frozen on 2026-12-03, before the formal run, and an independent repeat matched the formal run byte for byte. These are synthetic delivery conditions applied to a simulated recording, not measurements of a network, a middleware or hardware. Every formal result regenerates from the code in this directory.

## The question
A deterministic replay of Study 002's recorded move (`B0-time`, published in [Study 002's results](../002-overrun-recovery/results/)) feeds a 1 kHz shadow PD controller through synthetic delivery pipelines: a fixed delay, a producer offset, an 8 ms (or 7.9 ms) processing stage with FIFO or latest-only queueing, and alternating delays. The shadow commands are compared with the fresh command and are never applied to the plant, so every condition sees the same motion.
- **H1:** does a fixed stale observation change the command, and can age arise without any transport delay?
- **H2:** when a stage is overloaded, what does FIFO buy in throughput and cost in age, and does latest-only beat a slower FIFO?
- **H3:** does knowing the capture time improve the reconstruction of the present, for position and for the command?

## Takeaway
In this replay:
- **Age arises without transport delay.** At the same 1 kHz rate and zero delay, an observation published 0.1 ms after the controller's release is 0.9 ms old every time it is used, and the command error is 21 % of the command (0.0098 N·m rms).
- **An overloaded FIFO completes more and delivers older.** Captures at 200 Hz into an 8 ms stage: 125 completed against 100 at 100 Hz, but delivery age rises exactly +3 ms per completion, and the window mean is 232 ms and still rising. Latest-only bounds the waiting, yet it is older than 100 Hz FIFO in every variant tested, and the faster 7.9 ms stage delivers older information (14.29 ms) than the 8 ms stage (13.5 ms).
- **Equal average age can hide a bias.** With captures at 100 Hz, a fixed 8 ms delay and delays alternating 5 and 11 ms give the same mean age, 12.5 ms. Assuming the nominal 8 ms delay then misjudges the observation's age by +1.8 ms on average; using the capture time removes that bias. Position improves everywhere, but the command does not in every phase of the move.

## Findings
All from the formal run (run A). Labels as in RESULTS.md: **[schedule]** a function of event timing only; **[estimator]** depends on the PD law and the estimator; **[recording]** depends on this plant and motion.

| | Result |
|---|---|
| **H1. Stale feedback** [schedule + estimator] | Supported. A fixed 4 ms age gives a command error of 0.0435 N·m rms, 0.91× the fresh command's own rms. With zero delay, age is exactly (1 − φ) ms for a producer offset φ from 0.1 to 0.9 ms, and the error is linear in age: 0.0109 N·m rms per ms. |
| **H2. Overload** [schedule] | Supported. The FIFO backlog equals ⌊t/5⌋ − ⌊t/8⌋ at every release, so its window statistics describe time since start, not the condition. Latest-only is older than 100 Hz FIFO in all 14 variants, for both service times, by +0.98 to +2.0 ms, and its command error is larger in all 28 comparisons. |
| **H3. Capture time** [estimator] | Supported for position; not for the command in every phase. Timestamp-aware position error is lower than nominal at every offset and order (0.42 vs 3.61 mrad on the alternating pattern). Every predicted phase counterexample occurred: nominal has the smaller command error in some phases despite the larger position error. |
| **Exception** [estimator + recording] | Not stated in the protocol: on both alternating patterns, in the last phase (935–1100 ms), the command ranking is timestamp < raw < nominal, so compensation for the nominal delay is worse than none. The frozen predictions contained it. |
| **Checks** | Gate passed bitwise at all 2000 releases; 1608 of 1608 checks passed; schedule predictions exact in all 152 rows; the pilot reproduced to a maximum relative deviation of 1.6e-16; the independent repeat byte-identical in all 39 numerical files. |

![Equal mean age, different shapes](formal/results/figures/F3-act3-equal-mean-bias-and-split.png)

*Figure F3: (a) equal-mean age shapes; (b) the nominal horizon error and its bias; (c) position error against the command's mean-square error, split into its P and D terms.*

## Limits
- One recorded motion of one simulated plant under one feedforward-free PD, with ideal state measurement. Magnitudes relative to the fresh command depend on this controller.
- Open-loop shadow: command error is not motion error. No closed-loop statement is made.
- Not covered: random jitter, reordering, discards on transport, other service ratios, other estimators, hardware, middleware.
- The 7.9 ms result rests on two service values; it shows ratio sensitivity, not a trend. The overloaded FIFO's statistics depend on its start time.

The full list is in [RESULTS.md](RESULTS.md#7-confidence-boundaries-and-limitations).

## Where to look
| File | What it answers |
|---|---|
| [RESULTS.md](RESULTS.md) | The technical record: provenance, the primary table, the hypotheses with their labels, exceptions, sensitivity ranges, figures, limitations. |
| [EVIDENCE.md](EVIDENCE.md) | How the inputs, predictions and code were checked, the corrections made before the freeze, the execution and the repeat, and the values fixed before each later addition. |
| [PROTOCOL.md](PROTOCOL.md) | Inputs, event semantics, conditions, metrics, predictions and hypotheses, as frozen on 2026-12-03 before the formal run. |
| `formal/` | The core, metrics, runner, verifier, figures, the prediction derivation, `predictions.json`, tests, and the locked environment. |
| `formal/results/run-A/` | Formal evidence: per-observation and per-release logs, summaries, tables, checks, gate, provenance, `SHA256SUMS`. |
| `formal/results/repeat-verification.json` | The independent repeat (run B) compared with run A byte for byte. Run B itself is not published: its numerical files are identical to run A's. |
| `formal/results/figures/` | F1–F3, and the frozen script's renders before the layout was changed after the results (`v1.0-frozen-script-render/`). |
| `pilot/results.json` | The exploratory pilot's results, which the formal run's pilot-reproduction check reads. The pilot's code, logs and figures are not published. |
| `editorial/` | The article's three figures, rendered from run A after the formal run; illustrations, not evidence. |

**About PROTOCOL.md:** the protocol is published exactly as frozen, so `sha256sum PROTOCOL.md` prints the freeze hash in RESULTS §1. It was written before release, so its status line says "Publication HOLD" and links to the approved scope (FORMAL-EXECUTION.md) and the pilot's report and predictions (REPORT.md, PREDICTIONS.md), which stay private; the pilot evidence the formal run relies on is `pilot/results.json` and EVIDENCE.md. Section 2 says the inputs are read with `git show` at the development revision; the published `formal/core.py` reads the same files from this repository and checks the same hashes. <!-- private-ref: explained -->

## Reproduce
No MuJoCo is needed: the replay reads Study 002's published recording and configuration.
```bash
python3 -m venv .venv && .venv/bin/pip install -r formal/requirements.lock
cd formal
../.venv/bin/python -m pytest -q                                 # analytical fixtures, then the gate on the recording
../.venv/bin/python run_formal.py --out results/run-B            # your own repeat; refuses a dirty tree; gate first
../.venv/bin/python verify_repeat.py results/run-A results/run-B
```
`verify_repeat.py` should report `"byte_identical_numerical_outputs": true` for the 39 numerical files, and then exit 1 by design: it also requires both runs to name the same commit, and your repeat runs at this repository's commit. `../.venv/bin/python figures_formal.py results/run-A` and, from the study directory, `.venv/bin/python editorial/figures.py` rewrite their published figures byte for byte.

The results are integer-tick arithmetic plus IEEE double operations. The formal run and its repeat ran on aarch64 with the locked environment; expect bitwise agreement elsewhere, though only aarch64 was checked.

## Code
| Path | Content |
|---|---|
| `formal/core.py` | frozen inputs, reference, delivery pipelines (event order as in PROTOCOL §3), receiver, estimators |
| `formal/metrics.py`, `formal/run_formal.py` | metrics, checks and the formal run |
| `formal/verify_repeat.py` | byte-for-byte comparison of two runs |
| `formal/derive_predictions.py` | the predictions, from closed-form schedules and the plan only (reads no recording) |
| `formal/figures_formal.py`, `editorial/figures.py` | the formal figures and the article figures |
| `formal/tests/` | the core against the independent derivation, the runner on an analytical fixture, the gate on the recording |

## The article
The reader-facing article is published on *[Beyond the Demo](https://beyond-the-demo.com)*, separately from this repository, and will be linked here when it is published. It may simplify, but it must not contradict RESULTS.md.
