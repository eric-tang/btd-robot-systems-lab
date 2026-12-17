# BTD Robot Systems Lab
**From a working robot to a well-engineered robot.**

Open engineering studies of the work that happens after a robot first moves.

Each study starts with a real engineering question, builds a baseline, introduces a controlled change, measures results and documents trade-offs. The tools are chosen per study. This is not a production-ready robot stack or a certified safety system.

The articles that explain these studies are published at **[beyond-the-demo.com](https://beyond-the-demo.com)**.

## Start here
- **[Study 001: The Anatomy of a Millisecond](studies/001-control-loop-timing/README.md).** What a 1 kHz ros2_control loop actually does, cycle by cycle, on one stock Ubuntu laptop.
  - One result, on that machine: with real-time priority on an idle machine, the loop missed 10–57 deadlines per 10 minutes, while the default-policy loop had zero observed misses. Follow-up tracing tied the stalls to a non-preemptible graphics-driver section.
  - [Results](studies/001-control-loop-timing/RESULTS.md) · [Evidence](studies/001-control-loop-timing/EVIDENCE.md) · [Reproduce](studies/001-control-loop-timing/REPRODUCE.md) · [Protocol](studies/001-control-loop-timing/protocol.md)
- **[Study 002: When the Robot Falls Behind](studies/002-overrun-recovery/README.md).** One simulated MuJoCo joint under PD control, two ways of advancing a trajectory reference, and four missed 1 ms control updates mid-move.
  - One result, in this idealized simulation: the reference that resumes with an ordinary step stays 4 ms behind the plan and briefly reverses the commanded torque (+51 to −18 mN·m), while the reference that jumps back to the present barely changes it.
  - [Results](studies/002-overrun-recovery/RESULTS.md) · [Evidence](studies/002-overrun-recovery/EVIDENCE.md) · [Reproduce](studies/002-overrun-recovery/README.md#reproduce) · [Protocol](studies/002-overrun-recovery/protocol.md)
- **[Study 003: The Age of Information](studies/003-age-of-information/README.md).** How old is the information a controller acts on, and what does that age do to its command? A deterministic replay of Study 002's recorded move through synthetic delivery pipelines, with a shadow controller that never drives the plant.
  - One result, from the schedule alone: at the same 1 kHz rate and with zero transport delay, an observation published 0.1 ms after the controller's release is 0.9 ms old every time it is used.
  - [Results](studies/003-age-of-information/RESULTS.md) · [Evidence](studies/003-age-of-information/EVIDENCE.md) · [Reproduce](studies/003-age-of-information/README.md#reproduce) · [Protocol](studies/003-age-of-information/PROTOCOL.md)
- **[Study 004: What Is the State of a Robot?](studies/004-one-robot-multiple-frequencies/README.md).** A simulated SO-101 arm with three joints sampled at 1 kHz and a 30 Hz wrist camera: which joint measurements belong together, and which should each consumer use? A replay of one recorded motion, with an offline ROS 2 tf2 companion.
  - One result, in this replay: on one camera sweep, joint values from the latest time all joints share miss a mark on the table by 2.08 mm, while the newest, mismatched samples miss by 0.80 mm; the image needs the joints at its exposure time, which brings the miss to about 1e-4 mm.
  - [Results](studies/004-one-robot-multiple-frequencies/RESULTS.md) · [Reproduce](studies/004-one-robot-multiple-frequencies/RESULTS.md#8-reproduce) · [Protocol](studies/004-one-robot-multiple-frequencies/PROTOCOL.md) · [tf2 companion](studies/004-one-robot-multiple-frequencies/companion-tf2/README.md)

## Robot Systems Lab and Beyond the Demo
This repository holds the code, protocols, data summaries and technical records. *[Beyond the Demo](https://beyond-the-demo.com)* is the reader-facing publication that explains them. An article may simplify a study, but it must not contradict the study's `RESULTS.md`.

## Status
- **Study 001** is complete. Its hypotheses and verdict rules were frozen, and coded, before the first formal run; later additions and corrections are summarized in its `RESULTS.md`. The raw captures stay private. The repository holds the method, the code, per-run summaries, figures and one sanitized trace excerpt. See [what you can and cannot check](studies/001-control-loop-timing/REPRODUCE.md).
- **Study 002** is complete. Its protocol was frozen before the formal run; later additions are listed in the protocol's amendment log and labeled post-hoc or illustrative. Every formal result regenerates from the code: bit for bit on aarch64 with MuJoCo 3.17.0, within the protocol's tolerances elsewhere.
- **Study 003** is complete. Its protocol was frozen before the formal run, and an independent repeat matched the formal run byte for byte. These are synthetic delivery conditions applied to a simulated recording, not measurements of a real network or middleware.
- **Study 004** is complete. Its protocol was frozen before the formal run, and an independent repeat matched the formal run byte for byte. The arm, delivery schedules and camera observations are simulated and synthetic.
- **Hardware:** so far, studies use simulated or mock hardware.
- **Licenses:** code under MIT (`LICENSE`); data, figures and documentation under CC BY 4.0 (`LICENSE-DATA.md`). Quoted third-party excerpts keep their own licenses.
- **More studies** will follow. No dates are promised.
