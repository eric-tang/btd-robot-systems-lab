# Study 002 — When the Robot Falls Behind

**What advances a trajectory reference: executed updates or physical time?**

**Status:** complete. The protocol was frozen on 2026-11-30, before the formal run. These are deterministic simulations of one idealized hinge, not hardware measurements. Every formal result regenerates from the code in this directory.

## The question
Study 001 observed missed releases in a real ROS 2 control loop. This study isolates their consequences for motion, not their causes. One MuJoCo hinge under fixed PD control makes a 1 rad move, and four consecutive 1 ms control updates are suppressed at mid-move. Two policies sample the same planned trajectory: **sample-driven** advances the reference by one period per executed update; **time-driven** evaluates it at the current time.
- **A:** what advances a trajectory reference — executed updates or physical time?
- **B:** how does a smooth planned trajectory become a discontinuous delivered reference, and how does that affect commanded torque and motion?
- **C:** can good tracking of a local reference coexist with poor tracking of the original time-indexed plan?
- **D** (discussion only): can lost phase be recovered smoothly, and who owns that decision? No recovery policy was implemented.

The study does not rank the policies.

## Takeaway
In this idealized simulation:
- sample-driven resumes with an ordinary reference step, and the rest of the move runs 4.000 ms late. At resumption its commanded torque falls by 68.9 mN·m, from +51.0 to −17.9;
- time-driven's reference jumps five normal steps, yet its torque barely changes (−1.44 mN·m), because the joint kept moving during the gap;
- sample-driven tracks its own delayed reference slightly better than the baseline tracks the plan, while tracking the plan worse.

## Findings
All from the formal run (B0 no-gap baseline, E1 sample-driven, E2 time-driven). Labels as in RESULTS.md: what each result depends on.

| | Result |
|---|---|
| **A. Phase** [algorithmic] | Sample-driven resumes where its clock stopped: a permanent 4.000 ms lag, completion included. Time-driven resumes with lag 0. Without a gap the two policies are bitwise identical. |
| **B. Torque** [control law, this plant] | Time-driven's reference step is 9.375 mrad, five normal steps; sample-driven's is an ordinary 1.875 mrad. The measured torque changes are the other way round: −1.44 mN·m (the baseline's own change: −1.33) and −68.9 mN·m, 89 % of the move's peak torque. |
| **C. Tracking** [control law, this plant] | Local RMSE 79.3 vs 80.9 mrad in the gap-plus-recovery window; plan RMSE +5.2 mrad, up to 7.37 mrad (0.42°) behind the baseline. After recovery, E1 is the baseline delayed by 4 ms, to within 0.139 mrad. E2 stays within 4.3 µrad of the baseline. |
| **Mechanism** (post-hoc) | Without feedforward, torque is the small difference of two large terms (P +787.2, D −736.2 mN·m before the gap). The frozen reference shrinks the lead by 8 % during the gap; time-driven's step restores it, sample-driven's leaves it short. |
| **Checks** | Bitwise repeatability; the pilot reproduced exactly. 71 of 72 step-sensitivity rows pass; the one violation (1.09× its allowance) is reported, and the tolerance was not changed. |

![Delivered reference around the gap](results/figures/ref_around_gap.svg)

*The delivered reference, minus q_d(a·T), from 6 ms before to 10 ms after the gap.*

## Limits
- One rigid hinge with an ideal torque actuator that holds its last torque; viscous damping only; no gravity, friction, contact, load, saturation, transport delay or stale feedback. These are not claims about real actuators.
- One gap, at mid-move, the most forgiving phase for the held torque. One length, N = 4: a scale motivated by Study 001's stalls, not an equivalence with them.
- One controller, a PD without feedforward. The torque mechanism and every number are specific to it.
- Bit-exact agreement only on aarch64 with MuJoCo 3.17.0.

The full list is in [RESULTS.md](RESULTS.md#limitations).

## Where to look
| File | What it answers |
|---|---|
| [RESULTS.md](RESULTS.md) | The technical record: setup, answers with their labels, the results table, checks including the one violation, the post-hoc torque split, the pilot predictions re-evaluated, limitations. |
| [EVIDENCE.md](EVIDENCE.md) | How the simulator was checked, the pilot predictions as written, the corrections at the freeze, longer gaps (exploratory), and the values fixed before each later addition was built. |
| [protocol.md](protocol.md) | The system, cases, metrics, tolerances and predictions, frozen on 2026-11-30 before the formal run, with the amendment log (A1–A8). |
| `results/` | Formal evidence: per-tick logs, metrics, checks, configuration, provenance, figures, `SHA256SUMS`. |
| `pilot/summary.json` | The pilot's metrics (commit a249bde), which the formal run's check F1 compares against. The pilot's figures and scratch script are not published. |
| `posthoc/` | The torque split into P and D, read from the formal logs after the formal run (amendment A5); not a frozen metric. |
| `editorial/`, [video/](video/README.md) | The article's figures and animation, rendered from the formal logs, and the synthetic 40 ms illustration; illustrations, not evidence. |

**About protocol.md and two scripts:** the protocol is published exactly as frozen, so its hash still matches. Where it cites NOTES.md, PLAN.md, PILOT-REVIEW.md, EDITORIAL-HANDOFF.md or ARTICLE-FACT-CHECK.md, those are the study's private lab notebook, plan, review record and editorial working records. The questions from the plan are above, the review's outcome is the protocol itself, and the notebook's evidence is in EVIDENCE.md (section 9 maps the amendment log). `video/clips.py`, `video/featured.py` and the `acceptance.json` files they write are also published unchanged, so regenerated output matches; the "NOTES intent entry" they name is EVIDENCE.md, sections 7 and 8. <!-- private-ref: explained -->

## Reproduce
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q          # plant known answers, semantics, metrics, tolerances
.venv/bin/python analysis.py results   # formal run: logs, metrics, checks, figures (refuses a dirty tree)
```
Bit-exact agreement with the recorded results requires MuJoCo 3.17.0 on aarch64 (MuJoCo guarantees reproducibility only within one version on one architecture). Elsewhere, expect agreement within the protocol's tolerances, not to the bit.

## Code
| Path | Content |
|---|---|
| `model.xml`, `experiment.py` | plant, controller, release schedule and the two policies |
| `analysis.py` | metrics, step-sensitivity tolerances, figures, formal run |
| `tests/` | plant known answers, semantics, metrics, the post-hoc split, clip and animation acceptance, the render model |
| `posthoc/`, `editorial/`, `video/` | the post-hoc split, the article figures, the animation and clips (`video/requirements.txt` adds the video dependencies) |

## The article
The reader-facing article is published on *[Beyond the Demo](https://beyond-the-demo.com)*, separately from this repository, and will be linked here when it is published. It may simplify, but it must not contradict RESULTS.md.
