# BTD Robot Systems Lab
**From a working robot to a well-engineered robot.**

Open engineering studies of the work that happens after a robot first moves.

Each study starts with a real engineering question, builds a baseline, introduces a controlled change, measures results and documents trade-offs. The tools are chosen per study. This is not a production-ready robot stack or a certified safety system.

The articles that explain these studies are published at **[beyond-the-demo.com](https://beyond-the-demo.com)**.

## Start here
- **[Study 001: The Anatomy of a Millisecond](studies/001-control-loop-timing/README.md).** What a 1 kHz ros2_control loop actually does, cycle by cycle, on one stock Ubuntu laptop.
  - One result, on that machine: with real-time priority on an idle machine, the loop missed 10–57 deadlines per 10 minutes, while the default-policy loop had zero observed misses. Follow-up tracing tied the stalls to a non-preemptible graphics-driver section.
  - [Results](studies/001-control-loop-timing/RESULTS.md) · [Evidence](studies/001-control-loop-timing/EVIDENCE.md) · [Reproduce](studies/001-control-loop-timing/REPRODUCE.md) · [Protocol](studies/001-control-loop-timing/protocol.md)

## Robot Systems Lab and Beyond the Demo
This repository holds the code, protocols, data summaries and technical records. *[Beyond the Demo](https://beyond-the-demo.com)* is the reader-facing publication that explains them. An article may simplify a study, but it must not contradict the study's `RESULTS.md`.

## Status
- **Study 001** is complete. Its hypotheses and verdict rules were frozen, and coded, before the first formal run; later additions and corrections are summarized in its `RESULTS.md`. The raw captures stay private. The repository holds the method, the code, per-run summaries, figures and one sanitized trace excerpt. See [what you can and cannot check](studies/001-control-loop-timing/REPRODUCE.md).
- **Hardware:** so far, studies use simulated or mock hardware.
- **Licenses:** code under MIT (`LICENSE`); data, figures and documentation under CC BY 4.0 (`LICENSE-DATA.md`). Quoted third-party excerpts keep their own licenses.
- **More studies** will follow. No dates are promised.
