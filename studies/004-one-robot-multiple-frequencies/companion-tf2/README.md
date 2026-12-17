# Study 004 companion · Which transform did you ask for?

**Companion, not formal evidence.** The formal verdicts (H1–H9) are in [RESULTS.md](../RESULTS.md) and are not changed by anything here.

The companion replays Study 004's matched-A segment through a real ROS 2 **tf2** buffer, so an engineer can see the study's decision in familiar code. It reads formal run A offline:
- the frozen baseline trace;
- the ideal bearings in `frames.csv`;
- the formal release rows in `releases_primary.csv`.

Each input is checked against `run-A/SHA256SUMS` before use. There is no node, DDS, bag, live data or hardware. All data are synthetic (a simulated SO-101).

## Result

There are 15 phase-0 consumer releases on matched-A (7.5–8.9 s). Each release scores the latest delivered frame. "Latest" means tf2's time-0 lookup; "exposure" means a lookup at the image's exposure time.

| Delivery | tf2 buffer | Query | Formal row | tf2 RMS (mm) | Formal RMS (mm) | Max per-release diff (mm) | Lookup failures | Stamp lag (ms) |
|---|---|---|---|---|---|---|---|---|
| sync | per-joint | latest | sync latest | 2.9636 | 2.9636 | 2.78e-13 | 0 | 0 |
| sync | per-joint | exposure | sync exposure | 0.0001 | 0.0001 | 5.06e-08 | 0 | 33.3333 |
| mixed | per-joint | latest | mixed common | 2.0760 | 2.0760 | 2.88e-13 | 0 | 10 |
| mixed | per-joint | exposure | mixed exposure | 0.0001 | 0.0001 | 5.06e-08 | 0 | 33.3333 |
| mixed | composite restamped now | latest | mixed latest | 0.7955 | 0.7955 | 2.25e-13 | 0 | 0 |
| mixed | composite restamped now | exposure | mixed exposure | 2.2217 | 0.0001 | 3.89 | 0 | 33.3333 |
| sync | composite at capture | exposure | sync exposure | 0.0001 | 0.0001 | 4.28e-06 | 0 | 33.3333 |

"Stamp lag" is the release time minus the stamp tf2 returned. Source: [`results/comparison.json`](results/comparison.json) and `results/comparison.md`.

**What it shows:**
- **One buffer answers both questions, if you ask for the right time.** With joint samples stamped at capture, the time-0 lookup returns the newest coherent pose. The exposure-time lookup returns the pose that matches the image, at the same ~1e-4 mm floor as the formal exposure selection.
- **tf2's "latest" is the latest common time.** Under mixed delivery (shoulder, elbow and wrist arriving 0, 5 and 10 ms late), the time-0 lookup comes back stamped 10 ms before the release. That is the formal **common** selection (2.076 mm on matched-A), not the newest sample of each joint. tf2 resolves "latest" across the whole chain at one shared time, so it never mixes ages.
- **Restamping loses the times for good.** A publisher that builds one base-to-camera transform from the newest joint samples and stamps it "now" reproduces the formal **mixed latest** pose (0.7955 mm, the cancellation case). Asking that buffer for the exposure time cannot repair it: the error is 2.22 mm RMS against ~1e-4 mm for the per-joint buffer. Once the joint times are gone, the right time no longer has a right answer.
- **No lookup failed.** Every release had arrived data bracketing both query times.

**Agreement threshold.** The 1e-6 mm per-release tolerance and the five thresholded rows were fixed in the code before the first comparison run. All five agree. The two remaining rows are reported for explanation only.

## Frame 233 at 7.8 seconds

At the 7,800 ms program check on matched-A, frame 233 was the latest delivered image. It was exposed at 7,766⅔ ms. Frame 234 would arrive at 7,820 ms. Both queries below use the same ideal bearing and the same history of composite camera poses stamped at publication. The shoulder, elbow and wrist samples were respectively 0, 5 and 10 ms old at each publication.

| Query | Mark error at this check | RMS over the 15 checks |
|---|---:|---:|
| Latest composite pose | 1.35 mm | 0.80 mm |
| Composite pose at image exposure | 3.61 mm | 2.22 mm |

The single-check distances were computed with the companion and independently reproduced from the frozen run A inputs using forward kinematics and SciPy interpolation (1.354638 and 3.609858 mm). The [comparison output](results/comparison.json) records the sweep aggregates. This diagnostic leaves the formal measurements and verdicts unchanged.

To reproduce with [the companion](tf2_replay.py), load the verified run A inputs, build `Composite(chain, q, DELIVERIES_MS["mixed"], restamp=True)` and call `advance(7800)`. Call `lookup` on its buffer with `None` and with `ns_from_units(exposure_units(233))`. For each camera pose, intersect frame 233's bearing with the table and score the planar distance to the mark as in `replay()`. The exposure lookup interpolates the composites stamped 7,766 and 7,767 ms. Each already combines three measurement times.

## Discrepancies, explained
- **Floating point (~3e-13 mm).** This is the difference between composing the chain through tf2 and through MuJoCo.
- **Nanosecond rounding (5.06e-8 mm).** Exposure frame k is at k × 33⅓ ms. At every phase-0 release the selected frame has k ≡ 2 (mod 3), so its exposure falls 1/3 ns off the nanosecond grid. tf2 stamps are integer nanoseconds, so the query time is rounded to the nearest nanosecond, ties to even. A numpy check reproduces the difference: joint interpolation at the exact time differs from the formal row by 2.8e-13 mm, and at the rounded time by 5.06e-8 mm. That accounts for all of it.
- **Composite interpolation (4.28e-6 mm).** tf2 interpolates each transform's translation linearly and its rotation by slerp. With **one edge per joint**, every edge in this model is a fixed translation followed by a rotation about the joint's own z axis at the body origin. Slerp between two such rotations is the same rotation at the linearly interpolated angle, so tf2 interpolation equals joint interpolation followed by forward kinematics, exactly. With **one composite** base-to-camera transform, tf2 interpolates the camera centre along a straight chord instead of the arc. On this motion, between 1 kHz samples, that costs 4.3e-6 mm. It would grow with sparser samples, faster motion, or joints with offsets or prismatic joints.
- **Message synchronisation is a different tool.** [message_filters](https://github.com/ros2/message_filters/blob/rolling/doc/index.rst) synchronisers match messages by their stamps (exactly or approximately). They choose which already-captured messages go together; they do not compute joint values at an exposure time between samples. The exposure selection here needs interpolation, which tf2 does per edge.

## How the replay is built
- **Chain.** `base → shoulder → upper_arm → lower_arm → wrist → gripper → camera_mount → wrist_cam`, taken from the pinned Menagerie SO-101 by `export_inputs.py` into `inputs/chain.json`.
  - Shoulder pan and wrist roll sit at their nominal locks as static transforms, as in the formal estimator.
  - Each active joint (shoulder lift, elbow flex, wrist flex) is a dynamic edge.
- **Delivery.** Sample k of a joint is captured at k ms and stamped with that capture time. It is inserted only once k + delay ≤ the release time, so no future sample enters the buffer.
- **Epoch.** Stamps carry a nonzero epoch of 1000 s, because tf2 reads time 0 as "latest". A test checks that capture time 0 addresses sample 0.
- **Camera frame.** `wrist_cam` keeps the formal (MuJoCo) convention: x right, y up, looking along −z. It is **not** the ROS optical frame (z forward, y down). `lookup_transform("base", "wrist_cam", t)` returns the camera pose in the base frame: its translation is the camera centre, and its rotation maps camera-frame bearings into the base frame. Tests check both against MuJoCo's camera pose and check that a visible point has negative camera z.
- **Scoring.** As in the formal `core.mark_estimate`, the ray along the ideal bearing is intersected with the plane z = 0. The mark position is used only to score.

## Reproduce
From `companion-tf2/`. No system-wide ROS 2 installation is needed: tf2 comes from [RoboStack](https://robostack.github.io/) Jazzy in a user-space micromamba environment:
```bash
# once: micromamba (single binary) and the locked environment
curl -sSL https://micro.mamba.pm/api/micromamba/linux-aarch64/latest | tar -xj -C ~/.local bin/micromamba
~/.local/bin/micromamba create -y -n ros2-jazzy --file environment.lock.txt   # or: -f environment.yml
# only if chain.json must be regenerated (needs the formal environment and the fetched model):
../.venv/bin/python export_inputs.py
# tests and replay
~/.local/bin/micromamba run -n ros2-jazzy python -m pytest -q    # 11 tests, including the full replay
~/.local/bin/micromamba run -n ros2-jazzy python tf2_replay.py   # writes results/; exit 0 if the five rows agree
```

**Environment** (recorded in `comparison.json`):
- ROS 2 Jazzy via RoboStack: tf2 0.36.23 (`ros2-tf2`, `ros-jazzy-tf2-py`, `ros-jazzy-tf2-ros-py`), rclpy 7.1.13, geometry_msgs 5.3.8;
- Python 3.14.11, numpy 2.5.5, aarch64;
- exact builds in `environment.lock.txt`.

**Platform note.** These are RoboStack conda builds, not the ROS apt binaries (Jazzy targets Ubuntu 24.04 and Python 3.12; the replay ran on Ubuntu 22.04). Only tf2's Python bindings, its C++ buffer core and the message types are used.

**Executed checks:**
- 11 tests pass;
- `tf2_replay.py` exits 0;
- an environment rebuilt from `environment.lock.txt` passes the tests and writes byte-identical `comparison.json` and `comparison.md`.

**Not executed, by scope:** a ROS node, DDS transport, rosbag replay, apt-installed ROS, other segments, reversed delivery.

## Files
- `export_inputs.py`: chain export from the MuJoCo model (formal environment).
- `inputs/chain.json`: the chain, nominal locks, plane, scoring mark and MuJoCo camera fixtures.
- `tf2_replay.py`: buffers, lookups, scoring and the comparison.
- `tests/test_tf2_replay.py`: chain against MuJoCo, camera axes and frame direction, nonzero epoch, nanosecond conversion, interpolation, latest common time, no future samples, missing history (before the first sample, missing joint edge), restamping, full replay.
- `results/`: `comparison.json`, `comparison.md`.
- `environment.yml`, `environment.lock.txt`: the ROS 2 environment.
