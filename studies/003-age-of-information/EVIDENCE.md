# Study 003 — Evidence behind the method and the figures

RESULTS.md reports the formal results. This file holds what they and the protocol rest on: how the inputs, predictions and code were checked, the corrections made before the freeze, the execution and the independent repeat, what was observed but not stated in the protocol, the figures made after the formal run, and how the published files relate to the formal run. It is condensed from the study's lab notebook, which stays private; nothing here is new, and quoted passages are verbatim.

Labels: **[pilot]** work before the protocol, exploratory, not evidence; **[formal]** the frozen protocol's execution; **[illustration]** rendered from the formal logs to explain, not evidence.

**Contents**
1. [The inputs](#1-the-inputs-pilot-formal) [pilot], [formal]
2. [Predictions before execution](#2-predictions-before-execution-pilot-formal) [pilot], [formal]
3. [Code written test-first, and the tests that were wrong](#3-code-written-test-first-and-the-tests-that-were-wrong-formal) [formal]
4. [Corrections before the freeze](#4-corrections-before-the-freeze-formal) [formal]
5. [Execution and the independent repeat](#5-execution-and-the-independent-repeat-formal) [formal]
6. [Observed but not stated in the protocol](#6-observed-but-not-stated-in-the-protocol-formal) [formal]
7. [The published files](#7-the-published-files)
8. [Figures made after the formal run](#8-figures-made-after-the-formal-run-illustration) [illustration]

## 1. The inputs [pilot], [formal]
The replay's only inputs are Study 002's published recording `results/logs/B0-time.csv.gz` and its `results/config.json`, at revision `9d167e9`.

> The recording's blob id at that revision and at HEAD is `3750240570640add055b462922881082074f1c8e`, as the brief states. Controller and plan parameters are read from `results/config.json` at the same revision.

For the formal run, the checks were tightened:

> **Inputs.** Config hashes added: blob `44d733e6…`, sha256 `f39b2591…`. Recording sha256 `d3006e37…` alongside the blob id. Both are checked on every load.

The pilot needed no test machine:

> Control station only; the test machine was not used (the replay needs no plant).

## 2. Predictions before execution [pilot], [formal]
The pilot's predictions were computed from the plan and nominal closed-loop constants only, and written down and hashed before any condition ran. The pilot's report and prediction files are not published; its results are `pilot/results.json`. Two slips in the prediction script were caught before writing:

> the linear model is invalid for FIFO-200 (ages of hundreds of ms), so exact plan positions were used; and the hold duration of the 5 ms observation is 16 ms, not 15.

The formal predictions were derived before the formal code was written:

> **Predictions before code.** `formal/derive_predictions.py` uses closed-form schedule recursions and the plan-only error model. It reproduces the pilot's measured values (a cross-check of the model) and predicts the new conditions. Notably: 200 Hz latest-only at 7.9 ms service is *older* (14.29 ms) than at 8 ms (13.5 ms); phase counterexamples are predicted on the alt5-11 (P1, J1) and d11 (P4, J3, J4) streams.

The formal predictions were made with the pilot in view, so agreement with them is a weak test; the new conditions are the stronger part (RESULTS §4).

## 3. Code written test-first, and the tests that were wrong [formal]
> **Environment.** A fresh `.venv` (gitignored) with numpy 2.2.6, matplotlib 3.10.9 and pytest 9.2.0: the pilot's pins, without MuJoCo. Locked in `formal/requirements.lock` (full `pip freeze`).

> **Core test-first** (`formal/tests/test_core.py`, RED on the missing module). Includes equality of the core's tick-loop schedules with the independent derivation for every configuration, offset and order. One test was wrong: the expected waiting count at the window start used the receiver-sampled formula (after the events at 100 ms); the protocol defines the boundary state *before* the events at the tick (7, not 8). The test was corrected; the code did not change.

## 4. Corrections before the freeze [formal]
> **Runner, verifier and figures, tested on an analytical fixture** (a synthetic plan-model recording, `tests/test_runner.py`): full matrix, checks, byte-identical repeat, figures. This exposed a slip in the *prediction*: the joint deceleration boundary was rounded up (936) where the protocol's arg-extremum method gives the nearest release (935). Fixed in the derivation before the freeze. Phase predictions moved by ≤ 0.0005 N·m and no predicted ranking changed. PROTOCOL updated accordingly.

> **Freeze:** PROTOCOL.md v1.0, `formal/` (core, metrics, runner, figures, verifier, derivation, predictions.json, tests, lock). 48 analytical-fixture tests pass; the `recording` tests (gate) run only after the freeze. The freeze commit and the protocol's sha256 are recorded in each run's provenance.

## 5. Execution and the independent repeat [formal]
> **After the freeze** (`f475185`, pushed before any run): the recording gate tests passed (4). Run A ran from the clean main checkout: gate passed bitwise, 1608 of 1608 checks passed, about 11 s.

> **Run B (independent repeat):** a `git worktree` of `f475185` in the scratch area, a fresh process, the same locked venv. Copied to `formal/results/run-B`. `verify_repeat.py`: 39 of 39 numerical files byte-identical. Metadata differs only in branch (the worktree is detached), output path and times. Worktree removed afterwards.

> **Pilot reproduction:** maximum relative deviation 1.6e-16 across the seven original configurations, from independent code.

## 6. Observed but not stated in the protocol [formal]
> **Observed but not stated in the protocol:** raw < nominal in command rms in J4 on both alternating patterns. It is present in the frozen `predictions.json` numbers but was not called out in PROTOCOL §7.3. Reported in RESULTS §4 item 1.

> **Reporting clarifications (no result changed):** (a) `overload.backlog_equals_analytic` is computed for every stage but applies only to the overloaded FIFO. (b) H3.2's equality is exact in integer ticks; the float means differ by ≤ 4e-15 ms.

## 7. The published files
- **Run B is not published.** Its numerical files are byte-identical to run A's; `formal/results/repeat-verification.json` records the comparison. The README's reproduction makes your own repeat with the same command.
- **The pilot:** only `pilot/results.json` is published, because the formal run's pilot-reproduction check reads it. The pilot's code, logs, figures, report and predictions are not.
- **`formal/core.py`:** the frozen core reads its two inputs with `git show` at revision `9d167e9`, which only the development repository holds. The published version reads the same files from this repository and checks the same blob ids and SHA-256 digests, so the bytes are those the formal run used. This is the only code difference from the frozen core; every other file in `formal/` is published unchanged.
- **The protocol** is published exactly as frozen. `sha256sum PROTOCOL.md` prints `d1c5006705bae60a548148347ed1d61902951742bb77743a70de855519b22a23`, the freeze hash in RESULTS §1 and in each run's `provenance.json`. The two changes after the results, both presentation only, are in section 8.

## 8. Figures made after the formal run [illustration]
The formal figures' legend and annotation placement was changed after the results; no data, metric, check, encoding or verdict changed. The frozen script's renders are kept in `formal/results/figures/v1.0-frozen-script-render/`.

The article figures, rendered from run A:

> `editorial/figures.py` reads run-A logs and summaries only. It asserts every printed number against `summary/primary.json` and `sensitivity_offsets.json`. Two runs are byte-identical (SVG without dates, PNG without the software tag).

> Figure 3 marks J1 (100–358 ms, up to the joint's peak acceleration) as the phase where the ranking reverses. My first label, "joint speeding up", was wrong: the joint also speeds up in J2, where timestamp-aware is better on both measures.

The published label is "until peak acceleration (100–358 ms)".
