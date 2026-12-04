"""Study 002 embedded video: offline replay of logged simulation data. NOT EVIDENCE.

Two drafts, both replays of per-tick logs (nothing is simulated while rendering):
- gap-4ms: the formal runs, read from ../results/logs (B0 baseline, E1 sample-driven, E2 time-driven).
- illustration-40ms: a SYNTHETIC explanatory case with a 40 ms gap and otherwise the formal parameters.
  Its logs and config are written to illustration-40ms/ by this script, separately from the formal results.

The arm is drawn in 2D from the logged joint angle; its length is for display only (the model has no
geometry and its inertia is declared explicitly). Magnification and playback rate are always labeled.

Usage: python video/replay.py [2d|mujoco|all]   (from the study directory; needs ffmpeg on PATH)
"""
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from analysis import read_log, write_log  # noqa: E402
from experiment import Gap, Params, simulate  # noqa: E402

FPS, W, H, DPI = 30, 1280, 720, 100
BLUE, ORANGE = "#257de0", "#f47230"
NEUTRAL, TEXT, TEXT2, GRID, BAND = "#9c9c9c", "#191919", "#666666", "#e5e5e5", "#cfcfcf"
P = Params()


def illustration_logs(count=40):
    """Synthetic explanatory case: same parameters, gap of `count` releases at the same position."""
    out = HERE / f"illustration-{count}ms"
    (out / "logs").mkdir(parents=True, exist_ok=True)
    gap = Gap(600, count)
    runs = {"B0-time": simulate("time", None, P), "E1-sample": simulate("sample", gap, P),
            "E2-time": simulate("time", gap, P)}
    for name, run in runs.items():
        write_log(run, out / "logs" / f"{name}.csv.gz")
    (out / "config.json").write_text(json.dumps({
        "label": "SYNTHETIC ILLUSTRATION for the article video. Not evidence; not part of the formal study.",
        "why": f"{count} ms makes the effect visible at real-time scale; the formal case is 4 ms (protocol.md).",
        "params": asdict(P), "gap": asdict(gap)}, indent=1) + "\n")
    return runs


def load(case):
    if case == "gap-4ms":
        d = HERE.parent / "results" / "logs"
        return {k: read_log(d / f"{k}.csv.gz") for k in ("B0-time", "E1-sample", "E2-time")}, Gap(600, 4)
    count = int(case.split("-")[1].rstrip("ms"))
    d = HERE / case / "logs"
    return {k: read_log(d / f"{k}.csv.gz") for k in ("B0-time", "E1-sample", "E2-time")}, Gap(600, count)


# Segments: (title, sim t0, sim t1, playback rate, hold seconds for the title card)
SEGMENTS = {
    "gap-4ms": [
        ("Real time (1×): the whole move. At true scale the runs overlap.", 0.0, 1.3, 1.0, 1.5),
        ("Slow motion (1/100×) around the gap: 4 missed releases", 0.592, 0.618, 0.01, 1.5),
        ("Slow motion (1/10×): after the gap", 0.598, 0.86, 0.1, 1.5),
    ],
    "illustration-40ms": [
        ("Real time (1×): the whole move", 0.0, 1.3, 1.0, 1.5),
        ("Slow motion (1/20×) around the gap: 40 missed releases", 0.59, 0.67, 0.05, 1.5),
        ("Slow motion (1/5×): after the gap", 0.6, 1.0, 0.2, 1.5),
    ],
}
ZOOM = {"gap-4ms": 100, "illustration-40ms": None}
FOOTER = {
    "gap-4ms": "Replay of logged MuJoCo simulation · Study 002 formal runs (B0, E1, E2) · idealized plant, not hardware",
    "illustration-40ms": "SYNTHETIC ILLUSTRATION · 40 ms gap, 10× the studied case · same parameters · not evidence",
}


def render(case, out_path, poster_at=None, view="2d"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs, gap = load(case)
    b, s, t_run = runs["B0-time"], runs["E1-sample"], runs["E2-time"]
    t = b["t"]
    g0, g1 = gap.first * P.period, (gap.first + gap.count) * P.period
    series = {"baseline": b, "sample": s, "time": t_run}
    traces = {
        "ref": {k: (r["qref"] - b["qref"]) * 1e3 for k, r in series.items()},
        "tau": {k: r["tau"] * 1e3 for k, r in series.items()},
        "dev": {k: (r["q"] - b["q"]) * 1e3 for k, r in series.items()},
    }
    ylabels = {"ref": "delivered reference\n− baseline's (mrad)", "tau": "commanded\ntorque (mN·m)",
               "dev": "joint angle\n− baseline's (mrad)"}

    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor="white")
    arm_ax = fig.add_axes([0.02, 0.10, 0.40, 0.74])
    tr_axes = [fig.add_axes([0.53, 0.66 - i * 0.255, 0.44, 0.19]) for i in range(3)]
    title = fig.text(0.02, 0.955, "", fontsize=15, color=TEXT, va="top")
    clock = fig.text(0.02, 0.895, "", fontsize=12, color=TEXT2, va="top", family="monospace")
    badge = fig.text(0.53, 0.975, "", fontsize=11, color=TEXT, va="top",
                     bbox={"boxstyle": "round,pad=0.3", "facecolor": BAND, "edgecolor": "none"})
    fig.text(0.02, 0.03, FOOTER[case], fontsize=10, color=TEXT2)

    # Arm view, top-down: hinge at the origin, display length 1
    arm_ax.set_aspect("equal")
    arm_ax.set_xlim(-0.25, 1.15)
    arm_ax.set_ylim(-0.25, 1.12)
    arm_ax.axis("off")
    th = np.linspace(0, 1.0, 50)
    arm_ax.plot(1.05 * np.cos(th), 1.05 * np.sin(th), color=GRID, linewidth=1)
    for a, lab in ((0, "0 rad"), (1.0, "1 rad")):
        arm_ax.text(1.2 * np.cos(a), 1.2 * np.sin(a), lab, fontsize=9, color=TEXT2, ha="center", va="center")
    arm_ax.plot([0], [0], "o", color=TEXT, markersize=8)
    plan_line, = arm_ax.plot([], [], color=TEXT2, linewidth=1.2, linestyle=(0, (4, 3)))
    ghost, = arm_ax.plot([], [], color=NEUTRAL, alpha=0.45, linewidth=12, solid_capstyle="round")
    arm_s, = arm_ax.plot([], [], color=BLUE, linewidth=3, solid_capstyle="round")
    arm_t, = arm_ax.plot([], [], color=ORANGE, linewidth=3, solid_capstyle="round")
    arm_ax.legend([plan_line, ghost, arm_s, arm_t],
                  ["nominal plan q_d(t)", "no gap (baseline)", "sample-driven", "time-driven"],
                  loc="lower left", bbox_to_anchor=(0.0, 0.0), frameon=False, fontsize=10)

    zoom = ZOOM[case]
    if zoom:
        ins = fig.add_axes([0.03, 0.53, 0.15, 0.27])
        ins.set_xticks([])
        ins.set_yticks([])
        for sp in ins.spines.values():
            sp.set_color(TEXT2)
        ins.set_title(f"magnifier ×{zoom} at the arm tip", fontsize=9, color=TEXT2)
        half = 1.0 / zoom
        z_ghost, = ins.plot([], [], color=NEUTRAL, alpha=0.45, linewidth=12, solid_capstyle="round")
        z_s, = ins.plot([], [], color=BLUE, linewidth=3, solid_capstyle="round")
        z_t, = ins.plot([], [], color=ORANGE, linewidth=3, solid_capstyle="round")
        scale = ins.text(0.04, 0.05, f"{half * 2 * 100:.1f} mm across at a 0.1 m link", transform=ins.transAxes,
                         fontsize=8, color=TEXT2)

    if view == "mujoco":  # same layout; the arm panel and magnifier become MuJoCo renders of the logged angles
        import mujoco
        from matplotlib.lines import Line2D
        from video.mujoco_view import LINK, Renderer, arm_tip, main_camera, render_model, set_angles, tip_camera
        mm = render_model()
        md = mujoco.MjData(mm)
        mj = Renderer(mm)
        for art in list(arm_ax.lines) + list(arm_ax.texts):
            art.set_visible(False)
        arm_ax.get_legend().remove()
        proxies = [Line2D([], [], color=TEXT2, linewidth=1.2), Line2D([], [], color=NEUTRAL, alpha=0.45, linewidth=8),
                   Line2D([], [], color=BLUE, linewidth=3), Line2D([], [], color=ORANGE, linewidth=3)]
        arm_ax.legend(proxies, ["nominal plan q_d(t)", "no gap (baseline)", "sample-driven", "time-driven"],
                      loc="lower right", bbox_to_anchor=(1.0, 0.0), frameon=False, fontsize=10)
        img_ax = fig.add_axes(arm_ax.get_position().bounds, zorder=-1)
        img_ax.axis("off")
        MW, MH = (round(v) for v in (0.40 * W, 0.74 * H))
        img = img_ax.imshow(np.full((MH, MW, 3), 255, np.uint8))
        fig.text(0.02, 0.092, "MuJoCo render of the logged joint angles (render-only geometry). Four arms on one "
                 "shaft,\nstacked 1.5 mm apart for visibility (about 0.5 mm apparent shift); floor ticks at 0 and 1 rad.", fontsize=8.5,
                 color=TEXT2, va="top")
        if zoom:
            for art in list(ins.lines):
                art.set_visible(False)
            ins.set_title(f"magnifier ×{zoom}, top-down at the tip", fontsize=9, color=TEXT2)
            scale.set_text(f"{2 * LINK / zoom * 1e3:.1f} mm field of view")
            ins.set_xlim(0, 1)
            ins.set_ylim(0, 1)
            ZW, ZH = (round(v) for v in (0.15 * W, 0.27 * H))
            zimg = ins.imshow(np.full((ZH, ZW, 3), 255, np.uint8), extent=(0, 1, 0, 1), aspect="auto", zorder=0)
            scale.set_zorder(2)

    cursors, dyn = [], {}
    for ax, key in zip(tr_axes, ("ref", "tau", "dev")):
        ax.grid(True, color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for sp in ("top", "right"):
            ax.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            ax.spines[sp].set_color(TEXT2)
        ax.tick_params(colors=TEXT2, labelsize=9)
        ax.set_ylabel(ylabels[key], fontsize=10, color=TEXT2)
        ax.axvspan(g0 * 1e3, g1 * 1e3, color=BAND, alpha=0.6, linewidth=0)
        lines = {}
        for k, c, lw, al in (("baseline", NEUTRAL, 6, 0.45), ("sample", BLUE, 2, 1), ("time", ORANGE, 2, 1)):
            ax.plot(t * 1e3, traces[key][k], color=c, linewidth=lw if k == "baseline" else 1, alpha=0.18)
            lines[k], = ax.plot([], [], color=c, linewidth=lw, alpha=al,
                                solid_capstyle="butt" if k == "baseline" else "projecting")
        dyn[key] = lines
        cursors.append(ax.axvline(0, color=TEXT, linewidth=1))
    tr_axes[-1].set_xlabel("simulation time (ms); grey band: missed releases", fontsize=10, color=TEXT2)
    tr_axes[0].text(1.0, 1.08, "solid: replayed so far · faint: still to come", transform=tr_axes[0].transAxes,
                    ha="right", fontsize=9, color=TEXT2)

    def arm(line, q, origin=(0.0, 0.0), length=1.0):
        line.set_data([origin[0], length * np.cos(q)], [origin[1], length * np.sin(q)])

    def set_segment(t0, t1):
        sel = (t >= t0) & (t <= t1)
        for ax, key in zip(tr_axes, ("ref", "tau", "dev")):
            ax.set_xlim(t0 * 1e3, t1 * 1e3)
            vals = np.concatenate([traces[key][k][sel] for k in series])
            lo, hi = float(vals.min()), float(vals.max())
            pad = max(0.12 * (hi - lo), 1e-3)
            ax.set_ylim(lo - pad, hi + pad)

    def draw(sim_t, rate, seg_title, card=False, seg=0):
        i = min(int(round(sim_t / P.physics_dt)), len(t) - 1)
        arm(plan_line, b["plan"][i], length=1.12)
        arm(ghost, b["q"][i])
        arm(arm_s, s["q"][i])
        arm(arm_t, t_run["q"][i])
        if view == "mujoco":
            set_angles(mm, md, {"plan": b["plan"][i], "baseline": b["q"][i], "sample": s["q"][i],
                                "time": t_run["q"][i]})
            img.set_data(mj.render(md, main_camera(), {0, 1}, MW, MH))
            if zoom:
                cam, fov = tip_camera(arm_tip(mm, md, "baseline"), 2 * LINK / zoom)
                zimg.set_data(mj.render(md, cam, {2, 3}, ZW, ZH, fovy=fov, shadows=False))
        elif zoom:
            cx, cy = np.cos(b["q"][i]), np.sin(b["q"][i])
            ins.set_xlim(cx - half, cx + half)
            ins.set_ylim(cy - half, cy + half)
            arm(z_ghost, b["q"][i])
            arm(z_s, s["q"][i])
            arm(z_t, t_run["q"][i])
        for key, lines in dyn.items():
            for k, ln in lines.items():
                ln.set_data(t[: i + 1] * 1e3, traces[key][k][: i + 1])
        for c in cursors:
            c.set_xdata([sim_t * 1e3, sim_t * 1e3])
        title.set_text(seg_title)
        speed = "real time" if rate == 1 else f"slow motion {rate:g}× ({1 / rate:g}× slower)"
        clock.set_text(f"simulation time {sim_t:7.4f} s   {'paused (title)' if card else speed}")
        in_gap = g0 <= sim_t < g1
        resumed = seg == 1 and sim_t >= g1 and not card
        if in_gap:
            badge.set_text(f"{gap.count} releases missed:\nlast torque held, joint keeps moving")
        elif resumed:
            badge.set_text(f"updates resume. Reference clocks:\nsample-driven {g0 * 1e3:.0f} ms "
                           f"({gap.count} ms behind) · time-driven {g1 * 1e3:.0f} ms")
        badge.set_visible(in_gap or resumed)

    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-pix_fmt", "yuv420p",
         "-threads", "1", "-movflags", "+faststart", "-fflags", "+bitexact", "-flags:v", "+bitexact",
         "-map_metadata", "-1", str(out_path)], stdin=subprocess.PIPE)
    cues, clock_s = [], 0.0

    def emit():
        fig.canvas.draw()
        proc.stdin.write(fig.canvas.buffer_rgba().tobytes())

    for seg, (seg_title, t0, t1, rate, hold) in enumerate(SEGMENTS[case]):
        set_segment(t0, t1)
        n_hold = int(hold * FPS)
        n_play = int(round((t1 - t0) / rate * FPS))
        cues.append((clock_s, clock_s + (n_hold + n_play) / FPS, seg_title))
        for _ in range(n_hold):
            draw(t0, rate, seg_title, card=True, seg=seg)
            emit()
        for f in range(n_play + 1):
            draw(t0 + (t1 - t0) * f / n_play, rate, seg_title, seg=seg)
            emit()
        clock_s += (n_hold + n_play + 1) / FPS
    for _ in range(FPS):  # one second on the last frame
        emit()
    clock_s += 1
    proc.stdin.close()
    if proc.wait():
        raise SystemExit("ffmpeg failed")

    if poster_at is not None:
        seg = SEGMENTS[case][poster_at[0]]
        set_segment(seg[1], seg[2])
        draw(poster_at[1], seg[3], seg[0], seg=poster_at[0])
        fig.savefig(out_path.with_suffix(".poster.png"), dpi=DPI)
    plt.close(fig)
    return cues


def vtt(cues, path, extra):
    def ts(x):
        return f"{int(x // 60):02d}:{x % 60:06.3f}"
    lines = ["WEBVTT", ""]
    for n, (a, b_, text) in enumerate(cues, 1):
        lines += [str(n), f"{ts(a)} --> {ts(b_)}", text, extra, ""]
    path.write_text("\n".join(lines))


def main(which="all"):
    """which: 2d, mujoco or all. The MuJoCo view needs a working EGL default display (see mujoco_view.py)."""
    out = HERE / "draft"
    out.mkdir(exist_ok=True)
    illustration_logs(40)
    for view in (("2d", "mujoco") if which == "all" else (which,)):
        sfx = "" if view == "2d" else "-mujoco"
        c4 = render("gap-4ms", out / f"gap-4ms{sfx}.mp4", poster_at=(1, 0.6046), view=view)
        vtt(c4, out / f"gap-4ms{sfx}.vtt", "Replay of logged simulation; magnifier ×100 at the arm tip.")
        c40 = render("illustration-40ms", out / f"illustration-40ms{sfx}.mp4", poster_at=(2, 0.75), view=view)
        vtt(c40, out / f"illustration-40ms{sfx}.vtt", "Synthetic illustration (40 ms gap), not evidence.")
    print("\n".join(str(p.relative_to(HERE)) for p in sorted(out.iterdir())))


if __name__ == "__main__":
    main(*sys.argv[1:2])
