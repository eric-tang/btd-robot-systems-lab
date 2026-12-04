"""Study 002 explanatory clips (protocol amendment A6). NOT EVIDENCE: offline replays of logged data.

1. rubber-band-4ms   formal runs: the reference leads the arm; torque = P + D; what the gap does to the lead.
2. two-clocks-4ms    formal runs: which plan time each policy serves, against physical time.
3. rubber-band-40ms  the synthetic 40 ms illustration (video/illustration-40ms), same view as clip 1.

Every number on screen is read from the per-tick logs. Before rendering, check_acceptance() asserts the values
the intent entry in NOTES (2026-12-01) fixed in advance, and writes them to clips/acceptance.json.

Usage: python video/clips.py [name ...]   (from the study directory; needs ffmpeg and a GPU EGL display)
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from experiment import Params, plan  # noqa: E402
from posthoc.torque_terms import split  # noqa: E402
from video.replay import FOOTER, load  # noqa: E402

FPS, W, H, DPI = 30, 1280, 720, 100
BLUE, ORANGE = "#257de0", "#f47230"
NEUTRAL, TEXT, TEXT2, GRID, BAND = "#9c9c9c", "#191919", "#666666", "#e5e5e5", "#cfcfcf"
P = Params()
OUT = HERE / "clips"
POLICY = {"time": ("E2-time", ORANGE, "time-driven"), "sample": ("E1-sample", BLUE, "sample-driven")}


# ---------- shared ----------
class Encoder:
    def __init__(self, path):
        self.p = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p",
             "-threads", "1", "-movflags", "+faststart", "-fflags", "+bitexact", "-flags:v", "+bitexact",
             "-map_metadata", "-1", str(path)], stdin=subprocess.PIPE)
        self.frames = 0

    def emit(self, fig, n=1):
        fig.canvas.draw()
        buf = fig.canvas.buffer_rgba().tobytes()
        for _ in range(n):
            self.p.stdin.write(buf)
        self.frames += n

    def close(self):
        self.p.stdin.close()
        if self.p.wait():
            raise SystemExit("ffmpeg failed")


def run_timeline(fig, enc, timeline, draw, cues):
    """timeline: list of ("play", t0, t1, rate, caption) or ("hold", t, seconds, caption)."""
    for step in timeline:
        start = enc.frames / FPS
        if step[0] == "hold":
            _, t, sec, cap = step
            draw(t, None, cap)
            enc.emit(fig, int(round(sec * FPS)))
        else:
            _, t0, t1, rate, cap = step
            n = int(round((t1 - t0) / rate * FPS))
            for f in range(n):
                draw(t0 + (t1 - t0) * f / n, rate, cap)
                enc.emit(fig)
        cues.append((start, enc.frames / FPS, step[-1]))


def write_vtt(cues, path, label):
    def ts(x):
        return f"{int(x // 60):02d}:{x % 60:06.3f}"
    lines = ["WEBVTT", ""]
    for n, (a, b, text) in enumerate(cues, 1):
        lines += [str(n), f"{ts(a)} --> {ts(b)}", text.replace("\n", " "), label, ""]
    path.write_text("\n".join(lines))


def base_figure(title_text):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI, facecolor="white")
    fig.text(0.02, 0.955, title_text, fontsize=16, color=TEXT, va="top")
    clock = fig.text(0.02, 0.905, "", fontsize=12, color=TEXT2, va="top", family="monospace")
    caption = fig.text(0.5, 0.075, "", fontsize=13, color=TEXT, ha="center", va="center",
                       bbox={"boxstyle": "round,pad=0.45", "facecolor": "#f2f2f2", "edgecolor": "none"})
    return plt, fig, clock, caption


def clock_text(t, rate):
    speed = "paused" if rate is None else ("real time" if rate == 1 else f"slow motion, {1 / rate:g}× slower")
    return f"simulation time {t:8.5f} s   {speed}"


def last_update_index(run):
    idx = np.where(run["executed"], np.arange(len(run["t"])), 0)
    return np.maximum.accumulate(idx)


# ---------- acceptance (values fixed in NOTES before building) ----------
def check_acceptance(write=True):
    runs, gap = load("gap-4ms")
    spp, T = P.steps_per_period, P.period
    a, r = (gap.first - 1) * spp, (gap.first + gap.count) * spp
    out = {"label": "values shown in the clips, read from results/logs; asserted against the NOTES intent entry"}
    for key, (name, _, _) in POLICY.items():
        run = runs[name]
        s = split(run, P)
        out[key] = {"lead_599ms_mrad": s["lead"][a] * 1e3, "lead_604ms_mrad": s["lead"][r] * 1e3,
                    "P_599": s["P"][a] * 1e3, "D_599": s["D"][a] * 1e3, "tau_599": run["tau"][a] * 1e3,
                    "P_604": s["P"][r] * 1e3, "D_604": s["D"][r] * 1e3, "tau_604": run["tau"][r] * 1e3,
                    "tau_change_mNm": (run["tau"][r] - run["tau"][r - 1]) * 1e3,
                    "lag_at_resumption_ms": run["lag"][r] * 1e3,
                    "lead_just_before_resumption_mrad": s["lead"][r - 1] * 1e3,
                    "no_gap_lead_just_before_resumption_mrad": split(runs["B0-time"], P)["lead"][r - 1] * 1e3}
        ex = np.flatnonzero(run["executed"] & (run["clock"] >= P.t_start + P.t_move - 1e-12))
        out[key]["plan_end_reached_at_s"] = float(run["t"][ex[0]])
    t, s_ = out["time"], out["sample"]
    expect = [(t["lead_599ms_mrad"], 87.47, 0.01), (t["lead_604ms_mrad"], 87.62, 0.01), (s_["lead_604ms_mrad"], 80.12, 0.01),
              (t["P_599"], 787.2, 0.1), (t["D_599"], -736.2, 0.1), (t["tau_599"], 51.0, 0.1),
              (t["P_604"], 788.6, 0.1), (t["D_604"], -739.1, 0.1), (t["tau_604"], 49.6, 0.1),
              (s_["P_604"], 721.1, 0.1), (s_["D_604"], -739.1, 0.1), (s_["tau_604"], -17.9, 0.1),
              (t["tau_change_mNm"], -1.4, 0.05), (s_["tau_change_mNm"], -68.9, 0.05),
              (t["lag_at_resumption_ms"], 0.0, 1e-9), (s_["lag_at_resumption_ms"], 4.0, 1e-9),
              (t["plan_end_reached_at_s"], 1.100, 1e-9), (s_["plan_end_reached_at_s"], 1.104, 1e-9),
              # added during frame review (caption correction, NOTES 2026-12-01): values just before resumption
              (t["lead_just_before_resumption_mrad"], 78.43, 0.01), (s_["lead_just_before_resumption_mrad"], 78.43, 0.01),
              (t["no_gap_lead_just_before_resumption_mrad"], 85.93, 0.01)]
    ill, g40 = load("illustration-40ms")
    r40 = (g40.first + g40.count) * spp
    out["illustration_40ms"] = {}
    for key, (name, _, _) in POLICY.items():
        run = ill[name]
        sp = split(run, P)
        out["illustration_40ms"][key] = {"lead_just_before_resumption_mrad": sp["lead"][r40 - 1] * 1e3,
                                         "lead_at_resumption_mrad": sp["lead"][r40] * 1e3,
                                         "tau_at_resumption_mNm": run["tau"][r40] * 1e3,
                                         "max_dev_from_no_gap_deg": float(np.degrees(np.abs(run["q"][r40:] - ill["B0-time"]["q"][r40:]).max())),
                                         "lag_at_resumption_ms": run["lag"][r40] * 1e3}
    i40 = out["illustration_40ms"]
    expect += [(i40["time"]["lead_just_before_resumption_mrad"], 11.03, 0.01), (i40["time"]["lead_at_resumption_mrad"], 87.40, 0.01),
               (i40["time"]["tau_at_resumption_mNm"], 28.0, 0.1), (i40["sample"]["lead_at_resumption_mrad"], 12.72, 0.01),
               (i40["sample"]["tau_at_resumption_mNm"], -644.1, 0.1),
               (i40["sample"]["max_dev_from_no_gap_deg"], 4.1, 0.05), (i40["sample"]["lag_at_resumption_ms"], 40.0, 1e-9)]
    for got, want, tol in expect:
        assert abs(got - want) <= tol, (got, want)
    # the intent entry names posthoc/torque_terms.json as the source: the on-screen values must equal it exactly
    pj = json.loads((HERE.parent / "posthoc" / "torque_terms.json").read_text())
    for key, (name, _, _) in POLICY.items():
        for when, ms in (("last_before_gap", "599"), ("resumption", "604")):
            row = pj["runs"][name][when]
            for term, field in (("P", f"P_{ms}"), ("D", f"D_{ms}"), ("tau", f"tau_{ms}")):
                assert row[term] * 1e3 == out[key][field], (name, when, term)
            assert row["lead"] * 1e3 == out[key][f"lead_{ms}ms_mrad"], (name, when)
    if write:
        OUT.mkdir(exist_ok=True)
        (OUT / "acceptance.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


# ---------- clips 1 and 3: the rubber band ----------
def band_style(color_hex):
    c = tuple(int(color_hex[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return c


def rubber_band(case, out_path, net_scale, timeline, intro, poster_caption):
    import mujoco
    from matplotlib.patches import Rectangle
    from video.mujoco_view import Renderer, add_band, arm_tip, follow_camera, render_model, set_angles

    runs, gap = load(case)
    b = runs["B0-time"]
    t = b["t"]
    g0, g1 = gap.first * P.period, (gap.first + gap.count) * P.period
    cols = {k: band_style(c) for k, c in (("time", ORANGE), ("sample", BLUE))}
    style = {"baseline": ((0.55, 0.55, 0.55, 0.35), 0.0016, 0.0120, 5)}
    for k, grp in (("time", 0), ("sample", 4)):
        style[f"ref_{k}"] = ((*cols[k], 0.35), 0.0010, 0.0135, grp)
        style[f"arm_{k}"] = ((*cols[k], 1.0), 0.0010, 0.0150, grp)
    m = render_model(style, tips=False)
    d = mujoco.MjData(m)
    rend = Renderer(m)
    data = {}
    for k, (name, _, _) in POLICY.items():
        run = runs[name]
        data[k] = {"run": run, "split": split(run, P), "last": last_update_index(run)}
    base_last = last_update_index(b)
    base_split = split(b, P)

    plt, fig, clock, caption = base_figure("The rubber band: torque comes from the reference's lead")
    fig.text(0.02, 0.012, FOOTER[case], fontsize=9, color=TEXT2)
    badge = fig.text(0.98, 0.955, "", fontsize=12, color=TEXT, ha="right", va="top",
                     bbox={"boxstyle": "round,pad=0.3", "facecolor": BAND, "edgecolor": "none"})
    FOV = 0.016  # m, vertical field of view of the MuJoCo panels
    IW, IH = round(0.45 * W), round(0.33 * H)
    panels = {}
    for k, x0 in (("time", 0.03), ("sample", 0.52)):
        _, color, label = POLICY[k]
        fig.text(x0, 0.80, label, fontsize=14, color=TEXT, weight="bold", va="bottom")
        ax = fig.add_axes([x0, 0.465, 0.45, 0.33])
        ax.axis("off")
        img = ax.imshow(np.full((IH, IW, 3), 255, np.uint8))
        gx = fig.add_axes([x0 + 0.11, 0.425, 0.33, 0.028])
        gx.set_xlim(0, 100)
        gx.set_ylim(-0.5, 0.5)
        for sp in ("top", "right", "left"):
            gx.spines[sp].set_visible(False)
        gx.tick_params(colors=TEXT2, labelsize=7, left=False, labelleft=False, pad=1)
        grect = Rectangle((0, -0.35), 0, 0.7, color="#555555")
        gx.add_patch(grect)
        gtick = gx.plot([0, 0], [-0.5, 0.5], color=TEXT, linewidth=1.2)[0]
        gval = gx.text(0, 0, "", fontsize=9, color=TEXT, va="center")
        fig.text(x0, 0.439, "lead = reference − arm\n(mrad, live)", fontsize=8.5, color=TEXT2, va="center")
        lead_txt = (grect, gtick, gval)
        bx = fig.add_axes([x0 + 0.11, 0.205, 0.33, 0.155])
        nx = fig.add_axes([x0 + 0.11, 0.145, 0.33, 0.04])
        for a_, lim in ((bx, 850), (nx, net_scale)):
            a_.set_xlim(-lim, lim)
            a_.axvline(0, color=TEXT2, linewidth=0.8)
            for sp in ("top", "right", "left"):
                a_.spines[sp].set_visible(False)
            a_.tick_params(colors=TEXT2, labelsize=8, left=False, labelleft=False)
        bx.set_ylim(-0.5, 2.5)
        bx.set_xticks([])
        bx.spines["bottom"].set_visible(False)
        nx.set_ylim(-0.5, 0.5)
        rows = {}
        for row, (key, lab, c) in enumerate((("tau", "torque = P + D", color), ("D", "D = −Kd × speed", "#8a8a8a"),
                                             ("P", "P = Kp × lead", "#555555"))):
            rect = Rectangle((0, row - 0.32), 0, 0.64, color=c)
            bx.add_patch(rect)
            tick = bx.plot([0, 0], [row - 0.42, row + 0.42], color=TEXT, linewidth=1.2)[0]
            val = bx.text(0, row, "", fontsize=9, color=TEXT, va="center")
            fig.text(x0, 0.205 + 0.155 * (row + 0.5) / 3, lab, fontsize=9, color=TEXT2, va="center")
            rows[key] = (rect, tick, val)
        nrect = Rectangle((0, -0.3), 0, 0.6, color=color)
        nx.add_patch(nrect)
        ntick = nx.plot([0, 0], [-0.42, 0.42], color=TEXT, linewidth=1.2)[0]
        fig.text(x0, 0.165, f"torque, zoomed\n(mN·m, ±{net_scale})", fontsize=8, color=TEXT2, va="center")
        panels[k] = (img, lead_txt, rows, nrect, ntick)
    fig.text(0.98, 0.862, "pale: delivered reference · solid: arm · grey: no-gap arm · black line: the lead · "
             f"top-down view, {FOV * 1e3:.0f} mm field at the tip of a 0.1 m arm, following the no-gap arm",
             fontsize=8.5, color=TEXT2, ha="right")
    fig.text(0.5, 0.372, "torque bars: the controller's last computation, held until its next update · "
             "black tick: the no-gap run at the same moment", fontsize=8.5, color=TEXT2, ha="center")

    def draw(sim_t, rate, cap):
        i = min(int(round(sim_t / P.physics_dt)), len(t) - 1)
        clock.set_text(clock_text(sim_t, rate))
        caption.set_text(cap)
        in_gap = g0 <= sim_t < g1
        badge.set_text(f"{gap.count} updates missed · last torque held" if in_gap else
                       ("updates running" if sim_t < g0 else "updates resumed"))
        qb = b["q"][i]
        for k, (img, lead_txt, rows, nrect, ntick) in panels.items():
            run, s, last = data[k]["run"], data[k]["split"], data[k]["last"]
            set_angles(m, d, {"baseline": qb, f"ref_{k}": run["qref"][i], f"arm_{k}": run["q"][i]})
            p0, p1 = arm_tip(m, d, f"arm_{k}"), arm_tip(m, d, f"ref_{k}")
            p0[2] = p1[2] = 0.017
            grp = {0} if k == "time" else {4}
            cam = follow_camera(qb + 0.03, 0.094, qb)
            img.set_data(rend.render(d, cam, grp | {3, 5}, IW, IH, fovy=FOV, shadows=False,
                                     extra=lambda scn: add_band(scn, p0, p1, 0.00022, (0.1, 0.1, 0.1, 0.9))))
            grect, gtick, gval = lead_txt
            lv = s["lead"][i] * 1e3
            grect.set_width(max(lv, 0))
            gtick.set_xdata([base_split["lead"][i] * 1e3] * 2)
            gval.set_text(f"{lv:.1f}")
            gval.set_x(max(lv, base_split["lead"][i] * 1e3) + 2)
            j, jb = last[i], base_last[i]
            vals = {"P": s["P"][j], "D": s["D"][j], "tau": run["tau"][j]}
            bvals = {"P": base_split["P"][jb], "D": base_split["D"][jb], "tau": b["tau"][jb]}
            for key, (rect, tick, val) in rows.items():
                v = vals[key] * 1e3
                rect.set_x(min(0, v))
                rect.set_width(abs(v))
                tick.set_xdata([bvals[key] * 1e3] * 2)
                bv = bvals[key] * 1e3
                val.set_text(f"{v:+.1f}")
                val.set_x(max(v, bv, 0) + 25 if v >= 0 else min(v, bv, 0) - 25)
                val.set_ha("left" if v >= 0 else "right")
            v = vals["tau"] * 1e3
            nrect.set_x(min(0, v))
            nrect.set_width(abs(v))
            ntick.set_xdata([bvals["tau"] * 1e3] * 2)

    enc = Encoder(out_path)
    cues = []
    run_timeline(fig, enc, [("hold", timeline[0][1], intro[0], intro[1])] + timeline, draw, cues)
    enc.close()
    poster_t = gap.first * P.period + gap.count * P.period  # just after resumption
    draw(poster_t, None, poster_caption)
    fig.savefig(out_path.with_suffix(".poster.png"), dpi=DPI)
    plt.close(fig)
    return cues


# ---------- clip 2: two clocks ----------
def two_clocks(out_path):
    runs, gap = load("gap-4ms")
    t = runs["B0-time"]["t"]
    g0, g1 = gap.first * P.period, (gap.first + gap.count) * P.period
    plt, fig, clock, caption = base_figure("Two clocks: which moment of the plan is each controller serving?")
    fig.text(0.02, 0.012, FOOTER["gap-4ms"], fontsize=9, color=TEXT2)
    ax = fig.add_axes([0.20, 0.30, 0.76, 0.50])
    lanes = (("physical time", None, TEXT, 2), ("time-driven reference clock", "E2-time", ORANGE, 1),
             ("sample-driven reference clock", "E1-sample", BLUE, 0))
    ax.set_ylim(-0.6, 2.6)
    ax.set_yticks([2, 1, 0])
    ax.set_yticklabels([l[0] for l in lanes], fontsize=11)
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.tick_params(colors=TEXT2, labelsize=10, left=False)
    ax.grid(True, axis="x", color=GRID)
    ax.set_xlabel("plan time (ms): the moment of the planned trajectory being served", fontsize=11, color=TEXT2)
    band = ax.axvspan(g0 * 1e3, g1 * 1e3, color=BAND, alpha=0.6, linewidth=0)
    lag_texts, cursors, trails = {}, {}, {}
    last = {name: last_update_index(runs[name]) for _, name, _, _ in lanes if name}
    for lab, name, color, y in lanes:
        cursors[lab], = ax.plot([], [], marker="v", markersize=16, color=color, linestyle="none")
        trails[lab], = ax.plot([], [], marker="|", markersize=12, color=color, linestyle="none", alpha=0.5)
        lag_texts[lab] = fig.text(0.20, 0.0, "", fontsize=11, color=TEXT, family="monospace")
    for k, (lab, _, _, y) in enumerate(lanes):
        lag_texts[lab].set_position((0.20 + 0.27 * k, 0.15))
    fig.text(0.20, 0.19, "phase lag at the last update (update time − reference clock):", fontsize=10, color=TEXT2)
    fig.text(0.96, 0.82, "grey band: physical time during the missed updates · ticks: scheduled releases (top), executed updates (policies)",
             fontsize=9, color=TEXT2, ha="right")

    def draw(sim_t, rate, cap, window=None):
        i = min(int(round(sim_t / P.physics_dt)), len(t) - 1)
        clock.set_text(clock_text(sim_t, rate))
        caption.set_text(cap)
        lo, hi = draw.window
        ax.set_xlim(lo * 1e3, hi * 1e3)
        for lab, name, color, y in lanes:
            if name is None:
                x, ups = t[i], t[:i + 1][runs["B0-time"]["executed"][:i + 1]]
                lag = 0.0
            else:
                run = runs[name]
                x = run["clock"][i]
                ex = run["executed"][:i + 1]
                ups = run["clock"][:i + 1][ex]
                j = last[name][i]
                lag = None if g0 <= t[i] < g1 else run["lag"][j]   # protocol: lag exists only at updates
            ups = ups[(ups >= lo) & (ups <= hi)]
            trails[lab].set_data(ups * 1e3, np.full(len(ups), y))
            cursors[lab].set_data([x * 1e3], [y + 0.25])
            short = lab.split(" reference")[0]
            lag_texts[lab].set_text("" if not name else (f"{short}:  no update" if lag is None
                                                          else f"{short}: {lag * 1e3:5.2f} ms"))
    draw.window = (0.596, 0.614)

    timeline_a = [("hold", 0.596, 2.5, "Each controller evaluates the plan at its own clock.\n"
                   "Time-driven: physical time.  Sample-driven: one period per update it actually ran."),
                  ("play", 0.596, 0.600, 0.005, "Normal running: every update advances both clocks by 1 ms."),
                  ("hold", 0.600, 1.5, "Updates stop. Both reference clocks freeze; physical time keeps going."),
                  ("play", 0.600, 0.604, 0.0025, "Updates stop. Both reference clocks freeze; physical time keeps going."),
                  ("hold", 0.604, 3.0, "Updates resume. Time-driven jumps back to physical time.\n"
                   "Sample-driven continues where it stopped: 4 ms behind."),
                  ("play", 0.604, 0.614, 0.005, "Sample-driven now serves the plan 4 ms late, update after update.")]
    timeline_b = [("hold", 1.094, 2.5, "500 ms later, at the end of the move: still exactly 4 ms behind."),
                  ("play", 1.094, 1.108, 0.007, "Time-driven reaches the end of the plan at 1.100 s; sample-driven at 1.104 s."),
                  ("hold", 1.108, 2.5, "The lost 4 ms is never recovered: the whole remaining motion runs late.\n"
                   "This holds for any controller and any plant.")]
    enc = Encoder(out_path)
    cues = []
    run_timeline(fig, enc, timeline_a, draw, cues)
    draw.window = (1.090, 1.110)
    run_timeline(fig, enc, timeline_b, draw, cues)
    enc.close()
    draw.window = (0.596, 0.614)
    draw(0.6075, None, timeline_a[4][-1])
    fig.savefig(out_path.with_suffix(".poster.png"), dpi=DPI)
    plt.close(fig)
    return cues


# ---------- timelines ----------
RB4 = [("play", 0.5960, 0.6000, 0.005, "Normal running. The reference (pale) leads the arm by about 5°;\n"
        "P and D are both large and nearly cancel, so the net torque is small."),
       ("hold", 0.6000, 1.5, "Updates stop. The reference freezes; the arm keeps turning on the held torque."),
       ("play", 0.6000, 0.6040, 0.0025, "Updates stop. The reference freezes; the arm keeps turning on the held torque."),
       ("hold", 0.6039, 2.5, "Just before resumption: the lead is down to 78.4 mrad in both runs\n"
        "(the no-gap run: 85.9). The torque bars still show the last computation, from 599 ms."),
       ("hold", 0.6040, 4.0, "Updates resume. Time-driven jumps the reference to now: lead back to 87.6 mrad, torque −1.4 mN·m.\n"
        "Sample-driven takes one ordinary step: lead only 80.1 mrad, P 66 lower, torque −69 mN·m."),
       ("play", 0.6040, 0.6400, 0.02, "Afterwards: sample-driven brakes, then follows a plan 4 ms late."),
       ("hold", 0.6400, 1.5, "Afterwards: sample-driven brakes, then follows a plan 4 ms late.")]
RB40 = [("play", 0.5960, 0.6000, 0.005, "SYNTHETIC ILLUSTRATION, 40 ms gap. Normal running: the reference leads by about 5°."),
        ("hold", 0.6000, 1.5, "Updates stop for 40 ms. The reference freezes; the arm keeps turning."),
        ("play", 0.6000, 0.6400, 0.025, "Updates stop for 40 ms. The reference freezes; the arm keeps turning."),
        ("hold", 0.6399, 2.5, "Just before resumption: the lead is down from 87.5 to 11.0 mrad.\n"
         "The arm has nearly caught up with the frozen reference."),
        ("hold", 0.6400, 3.5, "Updates resume. Time-driven: lead back to 87.4 mrad, torque +28 mN·m.\n"
         "Sample-driven: lead only 12.7 mrad, torque −644 mN·m. The arm lurches."),
        ("play", 0.6400, 0.7600, 0.04, "Sample-driven falls about 4° behind the no-gap arm, then follows 40 ms late."),
        ("hold", 0.7600, 1.5, "Sample-driven falls about 4° behind the no-gap arm, then follows 40 ms late.")]


def main(names=("rubber-band-4ms", "two-clocks-4ms", "rubber-band-40ms")):
    OUT.mkdir(exist_ok=True)
    check_acceptance()
    labels = {"rubber-band-4ms": "Replay of the formal simulation logs; not hardware.",
              "two-clocks-4ms": "Replay of the formal simulation logs; not hardware.",
              "rubber-band-40ms": "Synthetic illustration (40 ms gap), not evidence."}
    for n in names:
        path = OUT / f"{n}.mp4"
        if n == "rubber-band-4ms":
            cues = rubber_band("gap-4ms", path, 100, RB4, poster_caption=RB4[4][-1], intro=(2.5, "Clip 1 of 3. The PD pulls the arm toward the "
                               "reference (pale). With no feedforward, the\nreference leads the arm, and the "
                               "torque is P + D. Watch what four missed updates do to the lead."))
        elif n == "rubber-band-40ms":
            cues = rubber_band("illustration-40ms", path, 850, RB40, poster_caption=RB40[4][-1], intro=(2.5, "Clip 3 of 3. SYNTHETIC ILLUSTRATION: "
                               "the same simulation with a 40 ms gap,\nten times the studied case. Not evidence."))
        else:
            cues = two_clocks(path)
        write_vtt(cues, path.with_suffix(".vtt"), labels[n])
    print("\n".join(str(p.relative_to(HERE)) for p in sorted(OUT.iterdir())))


if __name__ == "__main__":
    main(*([sys.argv[1:]] if len(sys.argv) > 1 else []))
