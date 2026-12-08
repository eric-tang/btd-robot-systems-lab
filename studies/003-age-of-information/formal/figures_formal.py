"""Study 003 formal diagnostic figures (three), read from a run directory.

Changed after the results: legend and annotation placement only; no data, metric or encoding
change. The frozen script's renders are kept in figures/v1.0-frozen-script-render/.

    python figures_formal.py results/run-A

Quantities are measured-simulation values from the run's logs and summaries unless a panel says
"schedule diagram" or "analytic". Palette: validated categorical slots 1-4 (light).
"""
import csv
import gzip
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

C1, C2, C3, C4 = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID = "#1f1f1f", "#6b6b6b", "#e7e7e7"
FOOT = ("Study 003 formal run · synthetic delivery conditions on the Study 002 B0-time recording "
        "(simulation) · shadow commands never applied")
plt.rcParams.update({"font.size": 8.5, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
                     "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.3,
                     "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight",
                     "svg.hashsalt": "study003", "path.simplify": False})
META = {"Software": None}


def rx(d, name):
    with gzip.open(d / "logs" / f"{name}-rx.csv.gz", "rt") as f:
        r = list(csv.reader(f))
    a = np.array(r[1:], float)
    out = {k: a[:, j] for j, k in enumerate(r[0])}
    out["t_ms"] = out["tick"] / 10
    return out


def sel(x, lo, hi):
    return (x["t_ms"] >= lo) & (x["t_ms"] < hi)


def foot(fig):
    fig.text(0.0, -0.03, FOOT, fontsize=6.5, color=INK2)


def fig1(d, S, O, out):
    fig, axs = plt.subplots(1, 3, figsize=(11, 3.3), gridspec_kw={"width_ratios": [1.2, 1, 1.3]})
    ax = axs[0]
    for row, (phi, lab) in enumerate(((0.0, "producer phase 0"), (0.3, "producer phase 0.3 ms"))):
        y = 1 - row
        caps = np.arange(0, 4) + phi
        ax.vlines(np.arange(0, 5), y - 0.35, y + 0.35, color=INK2, lw=0.8)
        ax.plot(caps, np.full_like(caps, y), "o", color=C1, ms=5)
        for c in caps:
            nxt = np.ceil(c - 1e-12)
            ax.annotate("", xy=(nxt, y - 0.22), xytext=(c, y - 0.22),
                        arrowprops=dict(arrowstyle="->", color=C2, lw=1.1))
        ax.text(-0.15, y + 0.42, f"{lab}: receiver age {0 if phi == 0 else 1 - phi:g} ms", fontsize=7.5, color=INK)
    ax.set_xlim(-0.3, 4.3)
    ax.set_ylim(-0.6, 1.7)
    ax.set_yticks([])
    ax.set_xlabel("time (ms); grey ticks = 1 kHz receiver releases")
    ax.set_title("(a) schedule diagram: zero delay, 1 kHz", loc="left", fontsize=9)
    ax.plot([], [], "o", color=C1, label="capture (delivered at once)")
    ax.plot([], [], color=C2, label="wait to next release")
    ax.legend(loc="lower left", fontsize=7)
    ax = axs[1]
    offs = [k for k in O["I-1k-d0"] if float(k) < 1]
    x = [float(k) for k in offs]
    for cid, col, mk, lab in (("I-1k-d0", C1, "o", "transport 0 ms"), ("I-1k-d4", C2, "s", "transport 4 ms")):
        ax.plot(x, [O[cid][k]["age_ms"]["mean"] for k in offs], mk + "-", color=col, ms=4, label=lab)
    ax.set_xlabel("producer offset φ (ms)")
    ax.set_ylabel("mean receiver-sampled age (ms)")
    ax.set_title("(b) measured: age from phase alone", loc="left", fontsize=9)
    ax.legend(loc="center right")
    ax = axs[2]
    a = rx(d, "I-1k-d4-raw")
    w = sel(a, 100, 1100)
    ax.plot(a["t_ms"][w], a["err"][w], color=INK, label="total  τ̂ − τ")
    ax.plot(a["t_ms"][w], a["eP"][w], color=C1, ls="--", label="proportional  e_P")
    ax.plot(a["t_ms"][w], a["eD"][w], color=C2, ls=":", lw=1.7, label="derivative  e_D")
    ax.axhline(0, color=INK2, lw=0.6)
    ax.set_xlabel("time (ms)")
    ax.set_ylabel("command error (N·m)")
    ax.set_title("(c) measured: 4 ms age, command error", loc="left", fontsize=9)
    ax.legend(loc="upper left")
    fig.tight_layout()
    foot(fig)
    fig.savefig(out / "F1-act1-phase-and-age.png", metadata=META)
    plt.close(fig)


def fig2(d, S, O, out):
    fig, axs = plt.subplots(2, 2, figsize=(10, 6.2))
    f = rx(d, "II-200-fifo-s80-raw")
    w = sel(f, 100, 1100)
    ax = axs[0, 0]
    ax.plot(f["t_ms"][w], f["age_ticks"][w] / 10, color=C2, lw=1.0, label="measured receiver age")
    t = f["t_ms"][w]
    ax.plot(t, 0.375 * t + (f["age_ticks"][w] / 10 - 0.375 * t).mean(), color=INK, ls="--", lw=0.9,
            label="analytic slope 0.375 ms/ms (level fitted)")
    ax.set_ylabel("age (ms)")
    ax.set_title("(a) 200 Hz FIFO, 8 ms stage: age has no steady state", loc="left", fontsize=9)
    ax.legend(loc="upper left")
    ax = axs[1, 0]
    ax.step(t, f["waiting"][w], where="post", color=C2, label="measured waiting backlog")
    tk = f["tick"][w].astype(int)
    ax.plot(t, tk // 50 - tk // 80, color=INK, ls="--", lw=0.8, label="analytic ⌊t/5⌋ − ⌊t/8⌋")
    ax.set_ylabel("waiting observations")
    ax.set_xlabel("time (ms)")
    ax.set_title("(b) backlog grows 75 per s", loc="left", fontsize=9)
    ax.legend(loc="upper left")
    ax = axs[0, 1]
    for name, col, ls, lab in (("II-100-fifo-s80", INK, "-", "100 Hz FIFO, 8 ms"),
                               ("II-200-latest-s80", C1, "-", "200 Hz latest-only, 8 ms"),
                               ("II-200-latest-s79", C3, "--", "200 Hz latest-only, 7.9 ms")):
        x = rx(d, f"{name}-raw")
        z = sel(x, 600, 680)
        ax.step(x["t_ms"][z], x["age_ticks"][z] / 10, where="post", color=col, ls=ls, label=lab)
    ax.set_ylim(0, 23)
    ax.set_ylabel("receiver-sampled age (ms)")
    ax.set_title("(c) bounded queues, zoom 600–680 ms", loc="left", fontsize=9)
    ax.legend(loc="lower right", fontsize=7)
    ax = axs[1, 1]
    offs = list(O["II-100-fifo-s80"])
    x = np.arange(len(offs))
    for name, col, mk, ls, lab in (("II-100-fifo-s80", INK, "o", "-", "100 Hz FIFO, 8 ms"),
                                   ("II-100-fifo-s79", C4, "o", "--", "100 Hz FIFO, 7.9 ms"),
                                   ("II-200-latest-s80", C1, "s", "-", "200 Hz latest, 8 ms"),
                                   ("II-200-latest-s79", C3, "s", "--", "200 Hz latest, 7.9 ms")):
        ax.plot(x, [O[name][k]["age_ms"]["mean"] for k in offs], marker=mk, ls=ls, color=col, ms=4, label=lab)
    ax.set_xticks(x, offs)
    ax.set_xlabel("producer offset (ms)")
    ax.set_ylabel("mean receiver-sampled age (ms)")
    ax.set_title("(d) robustness: service 8 vs 7.9 ms, all offsets", loc="left", fontsize=9)
    ax.set_ylim(12.2, 15.3)
    ax.legend(loc="upper right", fontsize=7, ncol=2)
    fig.tight_layout()
    foot(fig)
    fig.savefig(out / "F2-act2-age-growth-and-queues.png", metadata=META)
    plt.close(fig)


def fig3(d, S, O, out):
    P = S["conditions"]
    fig, axs = plt.subplots(1, 3, figsize=(12, 3.8), gridspec_kw={"width_ratios": [1.1, 1.1, 1.4]})
    ax = axs[0]
    for name, col, ls, lab in (("III-100-d8", INK, "-", "fixed 8 ms"), ("III-100-alt5-11", C1, "--", "alternating 5/11 ms"),
                               ("III-100-d11", C2, ":", "fixed 11 ms")):
        x = rx(d, f"{name}-raw")
        z = sel(x, 600, 640)
        m = P[name]["age"]["age_ms"]["mean"]
        ax.step(x["t_ms"][z], x["age_ticks"][z] / 10, where="post", color=col, ls=ls, label=f"{lab} (W mean {m:g} ms)")
    ax.set_ylim(0, 31)
    ax.set_xlabel("time (ms)")
    ax.set_ylabel("receiver-sampled age (ms)")
    ax.set_title("(a) measured: age shapes, zoom 600–640 ms", loc="left", fontsize=9)
    ax.legend(loc="upper center", fontsize=7)
    ax = axs[1]
    for name, col, ls, lab in (("III-100-alt5-11", C1, "-", "alternating 5/11"), ("III-100-d11", C2, "-", "fixed 11")):
        x = rx(d, f"{name}-nominal")
        z = sel(x, 600, 640)
        ax.step(x["t_ms"][z], (x["horizon_ticks"][z] - x["age_ticks"][z]) / 10, where="post", color=col, ls=ls,
                label=f"{lab}: W mean {P[name]['methods']['nominal']['window']['horizon_err_ms_mean']:+.2f} ms")
    ax.axhline(0, color=INK2, lw=0.6)
    ax.set_ylim(-7.5, 4.5)
    ax.set_xlabel("time (ms)")
    ax.set_ylabel("nominal horizon − true age (ms)")
    ax.set_title("(b) measured: hold weighting → horizon bias", loc="left", fontsize=9)
    ax.legend(loc="lower center", fontsize=7)
    ax = axs[2]
    rows = [("III-100-d8", "nominal", "fixed 8 · nominal = timestamp"),
            ("III-100-alt5-11", "nominal", "alt 5/11 · nominal"), ("III-100-alt5-11", "timestamp", "alt 5/11 · timestamp"),
            ("III-100-d11", "nominal", "fixed 11 · nominal"), ("III-100-d11", "timestamp", "fixed 11 · timestamp")]
    y = np.arange(len(rows))[::-1]
    for yi, (cid, m, lab) in zip(y, rows):
        w = P[cid]["methods"][m]["window"]
        p2, d2, cr = w["eP"]["rms"] ** 2, w["eD"]["rms"] ** 2, 2 * w["cross"]
        tot = w["tau_err"]["rms"] ** 2
        ax.barh(yi + 0.27, 1e3 * p2, height=0.17, color=C1, label="E[e_P²]" if yi == y[0] else None)
        ax.barh(yi + 0.09, 1e3 * d2, height=0.17, color=C2, label="E[e_D²]" if yi == y[0] else None)
        ax.barh(yi - 0.09, 1e3 * cr, height=0.17, color=C3, label="2·E[e_P·e_D]" if yi == y[0] else None)
        ax.barh(yi - 0.27, 1e3 * tot, height=0.17, color=INK, label="E[e²] (sum)" if yi == y[0] else None)
        ax.text(max(1e3 * tot, 1e3 * p2, 1e3 * d2) + 0.05, yi,
                f"pos rms {w['pos_err_mrad']['rms']:.2f} mrad", fontsize=6.5, color=INK2, va="center")
    ax.axvline(0, color=INK2, lw=0.6)
    ax.set_yticks(y, [r[2] for r in rows])
    ax.set_xlabel("mean square command error (10⁻³ N²·m²), window 100–1100 ms")
    ax.set_title("(c) measured: position vs command, P/D/cross", loc="left", fontsize=9)
    ax.set_xlim(right=2.6)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=4, fontsize=7)
    fig.tight_layout()
    foot(fig)
    fig.savefig(out / "F3-act3-equal-mean-bias-and-split.png", metadata=META)
    plt.close(fig)


def main(run):
    d = Path(run)
    S = json.loads((d / "summary" / "primary.json").read_text())
    O = json.loads((d / "summary" / "sensitivity_offsets.json").read_text())
    out = d.parent / "figures" if d.name.startswith("run-") else d / "figures"
    out.mkdir(parents=True, exist_ok=True)
    fig1(d, S, O, out)
    fig2(d, S, O, out)
    fig3(d, S, O, out)
    return out


if __name__ == "__main__":
    print(main(sys.argv[1]))
