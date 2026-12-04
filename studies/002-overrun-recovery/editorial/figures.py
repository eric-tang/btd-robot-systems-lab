"""Proposed article figures (amendment A8). EDITORIAL RENDERINGS of the formal logs, not new evidence.

Reads results/logs only; the evidence figures in results/figures are unchanged. Each figure plots one quantity
the article names, with the article's framing (signed levels, absolute errors), so captions can be literal.

Usage: python editorial/figures.py   (from the study directory; writes editorial/figures/)
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from analysis import BLUE, NEUTRAL, ORANGE, TEXT, TEXT2, _axes, _baseline, _label, _save, _shade_gap, read_log  # noqa
from experiment import Gap, Params  # noqa: E402

NOTE = "Study 002 formal logs, editorial rendering · MuJoCo simulation of an idealized plant, not hardware"
P, GAP = Params(), Gap(600, 4)
OUT = HERE / "figures"


def title(ax, text):
    ax.set_title(text, color=TEXT, fontsize=11, loc="left", pad=16)
    ax.text(0, 1.01, NOTE, transform=ax.transAxes, fontsize=8, color=TEXT2, va="bottom")


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["svg.hashsalt"] = "study002-editorial"
    OUT.mkdir(exist_ok=True)
    logs = HERE.parent / "results" / "logs"
    b, s, t_ = (read_log(logs / f"{n}.csv.gz") for n in ("B0-time", "E1-sample", "E2-time"))
    t = b["t"]
    t0 = GAP.first * P.period

    # 1. One joint and its planned motion (whole run)
    fig, ax = plt.subplots(figsize=(8, 3.6))
    _axes(ax)
    ax.plot(t, b["plan"], color=TEXT, linewidth=2, label="planned motion: 0 → 1 rad, 0.1 to 1.1 s")
    ax.plot(t, b["q"], color=NEUTRAL, linewidth=2, linestyle=(0, (4, 2)),
            label="joint, uninterrupted run (lags the plan by up to 5° mid-move)")
    ax.axvline(t0, color=TEXT2, linewidth=1, linestyle=":")
    ax.annotate("four updates missed here\n(mid-move, 0.6 s)", (t0, 0.5), xytext=(10, -28), textcoords="offset points",
                fontsize=9, color=TEXT, arrowprops={"arrowstyle": "-", "color": TEXT2, "linewidth": 0.8})
    ax.set_xlim(0, 1.6)
    ax.set_xlabel("time (s)", color=TEXT2, fontsize=9)
    ax.set_ylabel("joint angle (rad)", color=TEXT2, fontsize=9)
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    title(ax, "One joint, one radian: the planned motion")
    _save(fig, OUT, "fig1-planned-motion")

    # 3. Commanded torque around the interruption: signed levels, as the article states them
    sel = (t >= t0 - 0.006) & (t < t0 + 0.030)
    x = (t[sel] - t0) * 1e3
    fig, ax = plt.subplots(figsize=(8, 4))
    _axes(ax)
    _shade_gap(ax, P, GAP)
    ax.axhline(0, color=TEXT2, linewidth=0.8)
    _baseline(ax, x, b["tau"][sel] * 1e3, step=True)
    ax.step(x, s["tau"][sel] * 1e3, where="post", color=BLUE, linewidth=2, label="sample-driven")
    ax.step(x, t_["tau"][sel] * 1e3, where="post", color=ORANGE, linewidth=2, label="time-driven")
    def mn(v):
        return f"{v:+.0f}".replace("-", "−")
    ax.annotate(f"held: {mn(s['tau'][5990] * 1e3)} mN·m", (2.0, s["tau"][5990] * 1e3), xytext=(0, 9),
                textcoords="offset points", ha="center", fontsize=9, color=TEXT)
    ax.annotate(f"time-driven resumes at {mn(t_['tau'][6040] * 1e3)} mN·m", (4.0, t_["tau"][6040] * 1e3),
                xytext=(60, 12), textcoords="offset points", fontsize=9, color=TEXT)
    ax.annotate(f"sample-driven resumes at {mn(s['tau'][6040] * 1e3)} mN·m.\nNegative while the joint still turns "
                "forward\n(braking), until 12 ms", (4.4, s["tau"][6040] * 1e3), xytext=(13, -14), textcoords="data",
                fontsize=9, color=TEXT, va="center",
                arrowprops={"arrowstyle": "-", "color": TEXT2, "linewidth": 0.8})
    ax.set_ylim(-28, 64)
    ax.set_xlim(-6, 30)
    ax.set_xlabel("time from the first missed update (ms); grey band: 4 missed updates", color=TEXT2, fontsize=9)
    ax.set_ylabel("net commanded torque (mN·m)", color=TEXT2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, loc=(0.01, 0.30))
    title(ax, "Commanded torque around the interruption")
    _save(fig, OUT, "fig3-torque")

    # 4. Local vs original-plan tracking error: absolute values, uninterrupted vs sample-driven
    sel = (t >= 0.4) & (t < 1.3)
    x = t[sel]
    whole = {}
    for k, run in (("b", b), ("s", s)):
        whole[k] = {"local": np.sqrt(np.mean((run["qref"] - run["q"]) ** 2)) * 1e3,
                    "plan": np.sqrt(np.mean((run["plan"] - run["q"]) ** 2)) * 1e3}
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True)
    for ax, key, name in ((a1, "local", "Local error: reference − joint"),
                          (a2, "plan", "Original-plan error: plan − joint")):
        _axes(ax)
        ref_b = b["qref"] if key == "local" else b["plan"]
        ref_s = s["qref"] if key == "local" else s["plan"]
        _baseline(ax, x, (ref_b[sel] - b["q"][sel]) * 1e3)
        ax.plot(x, (ref_s[sel] - s["q"][sel]) * 1e3, color=BLUE, linewidth=1.2, label="sample-driven, interrupted")
        ax.axvline(t0, color=TEXT2, linewidth=1, linestyle=":")
        ax.set_title(name, color=TEXT, fontsize=10, loc="left")
        ax.text(0.98, 0.04, f"RMSE over the whole 2 s run:\nuninterrupted {whole['b'][key]:.1f} mrad\n"
                f"sample-driven {whole['s'][key]:.1f} mrad", transform=ax.transAxes, ha="right", va="bottom",
                fontsize=8.5, color=TEXT)
        ax.set_xlabel("time (s); dotted: the interruption", color=TEXT2, fontsize=9)
    a1.set_ylabel("error (mrad); 87 mrad = 5°", color=TEXT2, fontsize=9)
    a1.legend(frameon=False, fontsize=8, loc="upper right")
    a1.set_ylim(0, 100)
    fig.suptitle("Local tracking error versus original-plan tracking error", x=0.01, ha="left", color=TEXT, fontsize=11)
    fig.text(0.01, 0.905, NOTE, fontsize=8, color=TEXT2)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    for ext in ("png", "svg"):
        fig.savefig(OUT / f"fig4-local-vs-plan-error.{ext}", dpi=150 if ext == "png" else None,
                    metadata={"Date": None} if ext == "svg" else None)
    plt.close(fig)
    return whole


if __name__ == "__main__":
    print(main())
