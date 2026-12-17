"""Three review figures from one formal run (PROTOCOL.md v1.0 section 10).

    python formal/figures_formal.py formal/results/run-A [--out formal/results/figures]

F1 single-joint control: tool error during single-elbow, the three equal-mean cases and the
   coherent 10 ms case, per tick (replayed from the run's frozen trace file).
F2 equal-mean reversal: 1 kHz tool-position RMS by moving segment, uniform / mixed / reversed.
F3 paired tool and mark: at the phase-0 10 Hz releases, A (tool, mm) and B (mark, mm, log) for
   the three selections under each delivery.
Palette: categorical slots 1-4 (validated in the pilot; contrast below 3:1 for slots 2-4, so
every series has a legend entry and a hatch or line style, and the numbers are in the CSVs).
"""
import argparse
import json
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

C = ("#257de0", "#f47230", "#00b894", "#f2a600")
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e7e7e7"
HATCH = ("", "//", "..", "xx")
plt.rcParams.update({"font.size": 9, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True,
                     "axes.spines.top": False, "axes.spines.right": False})
CFG = json.loads((HERE / "config.json").read_text())
MOVING = CFG["moving_segments"]


def save(fig, path):
    fig.savefig(path, dpi=150, metadata={"Software": None})
    plt.close(fig)


def bars(ax, groups, names, values, log=False):
    w = 0.8 / len(names)
    x = np.arange(len(groups))
    for i, nm in enumerate(names):
        ax.bar(x + (i - (len(names) - 1) / 2) * w, values[i], w * 0.92, color=C[i], hatch=HATCH[i],
               edgecolor="white", linewidth=0.5, label=nm)
    ax.set_xticks(x, [g.replace("-", "\n", 1) for g in groups])
    if log:
        ax.set_yscale("log")


def f1(run, S, path):
    import core
    import run_formal as rf
    import scene
    r = rf.load_trace(run / "baseline_trace.npy.gz", S["gate"]["baseline_trace_sha256"])
    kin = scene.Kinematics(scene.build_model())
    s, e = {n: (a, b) for n, a, b in S["segments"]}["single-elbow"]
    qa = r["q"][:, scene.ACTIVE_IDX]
    t = np.arange(s, e) - s
    fig, ax = plt.subplots(figsize=(8, 3.4), layout="constrained")
    styles = {"uniform": (C[0], "-", 2.4), "mixed": (C[1], "--", 1.6), "reversed": (C[2], ":", 1.6), "older": (C[3], "-", 1.2)}
    for case, (col, ls, lw) in styles.items():
        ages = CFG["A_cases_ms"][case]
        err = [np.linalg.norm(kin.tool(scene.full_q([qa[k - a, j] for j, a in enumerate(ages)]))[0]
                              - kin.tool(r["q"][k])[0]) * 1e3 for k in range(s, e)]
        lab = f"{case} {'/'.join(map(str, ages))} ms"
        ax.plot(t, err, color=col, ls=ls, lw=lw, label=lab)
    ax.set_xlabel("time in the single-elbow segment (ms): 600 out, 600 back, 300 hold")
    ax.set_ylabel("tool position error (mm)")
    ax.set_title("F1. Single-joint control: only the elbow moves, so the three equal-mean cases coincide "
                 "(replay, 1 kHz)", loc="left", fontsize=9, color=INK)
    ax.legend(frameon=False, loc="upper right")
    save(fig, path)


def f2(S, path):
    cases = CFG["equal_mean_cases"]
    vals = [[S["A_1khz"][c][g]["pos_mm"]["rms"] for g in MOVING] for c in cases]
    fig, ax = plt.subplots(figsize=(8, 3.4), layout="constrained")
    bars(ax, MOVING, [f"{c} {'/'.join(map(str, CFG['A_cases_ms'][c]))} ms" for c in cases], vals)
    ax.set_ylabel("tool position error, RMS (mm)")
    ax.set_ylim(0, 1.6)
    ax.set_title("F2. Equal mean age, different answers: joint ages shoulder/elbow/wrist (replay, 1 kHz)",
                 loc="left", fontsize=9, color=INK)
    ax.legend(frameon=False, ncols=3, loc="upper left")
    save(fig, path)


def f3(S, path):
    P = S["primary_phase0"]
    sel = CFG["selections"]
    fig, axs = plt.subplots(2, 3, figsize=(10, 5.6), layout="constrained", sharey="row")
    for j, dl in enumerate(CFG["deliveries_ms"]):
        ages = "/".join(map(str, CFG["deliveries_ms"][dl]))
        a = [[P[dl][m][g]["A_pos_mm"]["rms"] for g in MOVING] for m in sel]
        b = [[max(P[dl][m][g]["B_mm"]["rms"], 1e-5) for g in MOVING] for m in sel]
        bars(axs[0, j], MOVING, ["newest per joint", "latest common time", "image exposure time"], a)
        bars(axs[1, j], MOVING, ["newest per joint", "latest common time", "image exposure time"], b, log=True)
        axs[0, j].set_title(f"{dl} delivery ({ages} ms)", fontsize=9, color=INK)
        for ax in axs[:, j]:
            ax.tick_params(axis="x", labelsize=7)
    axs[0, 0].set_ylabel("A: tool position, RMS (mm)")
    axs[1, 0].set_ylabel("B: mark, RMS (mm, log; floor 1e-5)")
    axs[1, 0].set_ylim(1e-5, 30)
    axs[0, 0].set_ylim(0, 4.8)
    h, l = axs[0, 0].get_legend_handles_labels()
    fig.legend(h, l, frameon=False, loc="outside lower center", ncols=3)
    axs[0, 0].text(0.02, 0.97, "newest = common = fresh: <= 3.3e-5 mm\n(locked-joint floor; amendment A1)", transform=axs[0, 0].transAxes,
                   va="top", fontsize=7, color=INK2)
    fig.suptitle("F3. The same records answer two questions: 10 Hz releases, phase 0, image age 33.3 ms (replay)",
                 x=0.01, ha="left", fontsize=9, color=INK)
    save(fig, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--out")
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    out = pathlib.Path(a.out) if a.out else run.parent / "figures"
    out.mkdir(parents=True, exist_ok=True)
    S = json.loads((run / "summary.json").read_text())
    f1(run, S, out / "F1-single-joint-control.png")
    f2(S, out / "F2-equal-mean-reversal.png")
    f3(S, out / "F3-paired-tool-and-mark.png")


if __name__ == "__main__":
    main()
