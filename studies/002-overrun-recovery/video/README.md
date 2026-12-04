# Study 002 — embedded article video (draft). NOT EVIDENCE.

An engineering visualization for embedding in the article, not a standalone narrated video. It replays logged simulation data: nothing is simulated while rendering, and the formal evidence is `../results/`.

## Featured animation (`featured/`): "The world didn't wait" (amendment A8). CONCEPTUAL ILLUSTRATION
The article's embedded animation, placed just before "Oh, right. The joint was still moving." Built by `featured.py`. It is not evidence.

| File | What |
|---|---|
| `world-didnt-wait.mp4` | 18 s, 1280×720, H.264, silent, no autoplay. One joint (top-down MuJoCo render: housing, shaft, solid link, ghost reference, angle-error arc); updates stop, the reference freezes, the joint keeps turning; the scene splits at resumption into sample-driven (blue) and time-driven (orange); then the net commanded torque before → after. |
| `world-didnt-wait.poster.png` | Poster: the final comparison frame. |
| `world-didnt-wait.static.png` | Static alternative: the four key frames, 2×2. |
| `keyframe-*.png` | Key frames at 2.0, 8.0, 11.5 and 17.0 s. |
| `world-didnt-wait.vtt`, `.txt` | Captions, and a text equivalent of the whole animation. |
| `acceptance.json` | The logged values behind the frames, asserted before rendering. |

**What is data and what is abstraction:**
- **Angles** are the formal logs E1/E2 (identical before 604 ms) through one uniform mapping for every element and frame: displayed angle = φ0 + 12·(logged angle − 0.5 rad).
- **Time** is slowed 1000× while anything moves. Holds are marked "paused".
- **Geometry** is simplified and render-only, not a motor model. `mj_forward` only, never stepped.
- **On-screen values:** the torque labels are the logged net torques, rounded: +51 → −18 and +51 → +50 mN·m. The thin "before" arc is the angle error at the last update before the interruption (87.47 mrad, 60° displayed).
- **The frame says so throughout:** "CONCEPTUAL ILLUSTRATION · angles ×12 · slowed ×1000 · simulated, not measured".

Reproduce with `.venv/bin/python video/featured.py` (about 25 s); output is byte-identical on rerun.

## Explanatory clips (`clips/`, amendment A6)
The drafts below show *what* happens; at 4 ms the arms overlap by design. The clips show *why*, one idea each. They are built by `clips.py` and are equally NOT EVIDENCE. The featured animation superseded them as the article video. The rendered clips are not part of this release: `clips.py` regenerates them, and `clips/acceptance.json` holds the values they show.

| File | Idea | Data | Length |
|---|---|---|---|
| `rubber-band-4ms.mp4` | **Torque comes from the reference's lead.** Side-by-side policies, top-down MuJoCo view at the arm tip (16 mm field), following the no-gap arm (grey). It shows the reference (pale) and the arm (solid), joined by a black line, the lead. Below: a live lead gauge, and bars P = Kp·lead, D = −Kd·speed, τ = P + D, with the no-gap run as black ticks. Slow motion (1/200, 1/400) with held frames at gap start, just before resumption and at resumption. | formal `results/logs` | 16.2 s |
| `two-clocks-4ms.mp4` | **Which moment of the plan each controller serves.** Cursors on a plan-time axis for physical time and each reference clock; the phase lag at the last update. Then the end of the move: time-driven reaches it at 1.100 s, sample-driven at 1.104 s. | formal `results/logs` | 18.4 s |
| `rubber-band-40ms.mp4` | Clip 1's view on the **synthetic 40 ms illustration**, labeled throughout. | `illustration-40ms/` | 16.9 s |
| `*.poster.png`, `*.vtt` | Poster frame (at resumption; the two-clocks clip 3.5 ms after it) and captions with the evidence label. | | |
| `acceptance.json` | Every value fixed in advance (2026-12-01 intent entry; [EVIDENCE.md](../EVIDENCE.md), section 7), read from the logs. `check_acceptance()` asserts them, and their equality with `../posthoc/torque_terms.json`, before rendering. | | |

What the clips make visible (numbers from the logs):
- The PD has no feedforward, so the reference leads the arm by 87.5 mrad (5°) at mid-move. P (+787 mN·m) and D (−736) nearly cancel; τ = +51.
- During the gap the reference freezes and the lead shrinks to 78.4 mrad.
- Time-driven's resumption step restores it (87.6): τ changes by −1.4 mN·m. Sample-driven's ordinary step leaves it at 80.1, so P drops 66 and τ = −17.9: a change of −68.9 mN·m.

The labels follow the protocol's three layers. The lost 4 ms is algorithmic. The lead and the torque swing depend on this control law (no feedforward). The size of the drift depends on this plant.

Reproduce: `.venv/bin/python video/clips.py [name ...]`, about 90 s for all three; byte-identical on rerun.

## Drafts (`draft/`)
The first drafts, superseded by the clips and the featured animation. The rendered drafts are not part of this release: `replay.py` regenerates them (see Reproduce).

| File | What it shows | Length |
|---|---|---|
| `gap-4ms.mp4` | **The formal case.** It replays `../results/logs` (B0, E1, E2). Three parts: the whole move at 1×, then 1/100× around the 4 ms gap, then 1/10× after it. | 12.1 s |
| `illustration-40ms.mp4` | **Synthetic illustration.** A 40 ms gap (10× the studied case) with otherwise identical parameters, so the effect is visible at true scale. Data and config are in `illustration-40ms/`, apart from the formal results. | 10.5 s |
| `gap-4ms-mujoco.mp4`, `illustration-40ms-mujoco.mp4` | **The same two replays with a MuJoCo-rendered arm panel.** The GPU renders the logged angles (see "MuJoCo view" below). Traces, labels, segments and timing are identical. | 12.1 s, 10.5 s |
| `*.poster.png` | Static alternative and poster frame: the 4 ms case just after resumption, and the 40 ms case 110 ms after resumption. | |
| `*.vtt` | WebVTT captions: segment titles and the evidence label. | |

1280×720, H.264 (yuv420p, faststart), 30 fps, no audio, 240–280 KB each. A rerun produces byte-identical files, both 2D and MuJoCo.

**What every frame shows.**
- **Left: a top-down view of the arm,** drawn from the logged joint angle:
  - the nominal plan (dashed);
  - the no-gap baseline (pale, wide);
  - sample-driven (blue) and time-driven (orange).
- **4 ms only: a magnifier ×100 at the baseline arm tip,** labeled, with its width in mm at a 0.1 m link.
- **Right, three synchronized traces:**
  - delivered reference minus the baseline's;
  - commanded torque;
  - joint angle minus the baseline's.

  Solid is what has been replayed so far, and faint is still to come. The grey band marks the missed releases.
- **Labels on screen:**
  - the simulation clock and the playback rate (always);
  - a badge during the gap ("releases missed: last torque held, joint keeps moving");
  - one at resumption, giving both reference clocks;
  - a footer: "replay of logged MuJoCo simulation … not hardware", or, for the 40 ms case, "SYNTHETIC ILLUSTRATION … not evidence".

**Integrity.**
- Real scale comes first (1× in the opening part).
- Magnification is spatial only (a zoom window) and is always labeled; the dynamics are never exaggerated.
- The arm's length exists only in the drawing. `model.xml` is unchanged (no geometry, explicit inertia), so the plant needs no equivalence check.
- The 4 ms parameters are the frozen formal ones, not chosen for footage.
- The 40 ms case is not evidence of how often such gaps occur, nor of Study 001's stalls.

## MuJoCo view (`mujoco_view.py`)
- **Rendering:** GPU offscreen through an EGL context on the default display.
  - MuJoCo's own EGL backend (`MUJOCO_GL=egl`) failed because it enumerates EGL devices first, and on the rendering machine that returns none. The default display works.
  - The first draft wrongly said MuJoCo rendering was unavailable here; this is the actual cause.
  - No packages were installed. PyOpenGL came with mujoco and is pinned in `video/requirements.txt`.
- **Render-only model:** compiled in code from `model.xml`.
  - Four coaxial arms on one shaft: plan (thin, dark), baseline (wide, translucent), sample-driven (blue) and time-driven (orange). Each is set from its logged angle by forward kinematics (`mj_forward`). It is never stepped.
  - The arms are stacked 1.5 mm apart in height so all four stay visible. From the main camera's 72° tilt, that shifts each arm by about 0.5 mm on screen, which the on-screen note states. The magnifier is an orthographic top-down view (2 mm field of view, the same ×100 as the 2D magnifier), so it has no stacking shift.
  - Geometry never collides. `model.xml` is not modified, and its sha256 still matches `results/config.json`.
- **Tests (`tests/test_render_model.py`):**
  - building the render model leaves the physics model's compiled values, and its file hash, unchanged;
  - render geometry never collides, and all arms share one vertical axis;
  - each arm tip lands at (L cos q, L sin q) for its logged q, to 1e-12 m.
- **Checked in the rendered frames:** at 0.70 s the magnifier shows sample-driven 0.71 mm behind the baseline tip; the log gives 6.97 mrad × 0.1 m = 0.70 mm.
- **Fixed during review of the rendered frames:**
  - the stacking shift, which first made time-driven look ahead of the baseline (spacing cut from 4 to 1.5 mm, tilt from 55° to 72°);
  - shadow-map blocks in the magnifier (shadows off there);
  - a grey horizon box, the legend overlapping the base, and floor marks that resembled the plan arm.

## Reproduce
From the study directory, after the formal run: `.venv/bin/python video/replay.py [2d|mujoco|all]`. It needs `ffmpeg` (4.4.2 here) and, for the MuJoCo view, a GPU EGL default display. The 2D view takes about 80 s, the MuJoCo view about 100 s. It also rewrites `illustration-40ms/` deterministically.
