"""Study 003 article figures. EDITORIAL RENDERINGS of the formal run, not new evidence.

Reads formal/results/run-A (logs and summaries) only. The formal evidence figures in formal/results/figures
are unchanged. Each figure plots what the article's paragraph names, so captions can be literal; every number
printed on a figure is recomputed here from the logs and checked against the run's summary JSON.

Usage: python editorial/figures.py   (from the study directory; writes editorial/figures/ and prints the values)
"""
import csv
import gzip
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RUN = HERE.parent / "formal" / "results" / "run-A"
OUT = HERE / "figures"

BLUE, ORANGE, GREEN = "#257de0", "#f47230", "#00b894"       # validated pilot slots 1-3 (labels required)
NEUTRAL, TEXT, TEXT2, GRID = "#9c9c9c", "#191919", "#666666", "#e5e5e5"
NOTE = "Study 003 formal replay, editorial rendering · synthetic delivery, simulated recording, shadow commands"
TICK_MS = 0.1
W = (1000, 11000)                                            # receiver ticks: [100, 1100) ms


def read_rx(name):
    with gzip.open(RUN / "logs" / f"{name}-rx.csv.gz", "rt") as fh:
        rows = list(csv.DictReader(fh))
    cols = rows[0].keys()
    return {c: np.array([float(r[c]) for r in rows]) for c in cols}


def window(rx):
    sel = (rx["tick"] >= W[0]) & (rx["tick"] < W[1])
    return {k: v[sel] for k, v in rx.items()}


def delivered_in_w(cid):
    with gzip.open(RUN / "logs" / f"{cid}-obs.csv.gz", "rt") as fh:
        arr = np.array([int(r["arrival"]) for r in csv.DictReader(fh)])
    return int(np.sum((arr >= W[0]) & (arr < W[1])))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def close(a, b, tol=1e-9):
    assert abs(a - b) <= tol * max(1.0, abs(b)), (a, b)


def axes(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(TEXT2)
    ax.tick_params(colors=TEXT2, labelsize=9)


def label(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel, color=TEXT2, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT2, fontsize=9)


def head(fig, text, note=NOTE):
    fig.text(0.01, 0.975, text, color=TEXT, fontsize=11, va="top")
    fig.text(0.01, 0.915, note, color=TEXT2, fontsize=8, va="top")


def save(fig, name):
    for ext in ("png", "svg"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=150 if ext == "png" else None,
                    metadata={"Date": None} if ext == "svg" else {"Software": None})


def fig1(plt, S, O):
    """Same frequency, zero transport delay: the publisher 0.1 ms later is 0.9 ms old at use."""
    fresh = S["conditions"]["I-1k-d0"]["methods"]["raw"]["window"]["tau_fresh_rms"]
    a0, a1 = O["I-1k-d0"]["0"], O["I-1k-d0"]["0.1"]
    assert a0["age_ms"]["max"] == 0 and a0["methods"]["raw"]["tau_err"]["rms"] == 0
    close(a1["age_ms"]["mean"], 0.9, 1e-12)
    close(a1["age_ms"]["sd"], 0.0, 1e-12)
    e1 = a1["methods"]["raw"]["tau_err"]["rms"]
    vals = {"fresh_rms_mNm": fresh * 1e3, "shift_rms_mNm": e1 * 1e3, "share": e1 / fresh}

    fig, ax = plt.subplots(figsize=(8, 4))
    fig.subplots_adjust(left=0.03, right=0.97, top=0.84, bottom=0.25)
    ax.set_xlim(-0.35, 3.55)
    ax.set_ylim(-0.2, 2.35)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(TEXT2)
    ax.tick_params(colors=TEXT2, labelsize=9, left=False, labelleft=False)
    ax.set_xticks([0, 1, 2, 3])
    rows = ((1.55, 0.0, "Aligned", "used at once, age at use 0 ms",
             "shadow torque identical to the fresh command"),
            (0.35, 0.1, "Publisher 0.1 ms later", "waits for the next release, age at use 0.9 ms",
             f"shadow torque error {vals['shift_rms_mNm']:.1f} mN·m RMS "
             f"({vals['share'] * 100:.0f}% of the command)"))
    for y, phi, name, what, result in rows:
        for k in range(4):
            ax.plot([k, k], [y - 0.28, y + 0.28], color=TEXT2, linewidth=1.2)
        caps = [k + phi for k in range(4) if k + phi <= 3.05]
        ax.scatter(caps, [y] * len(caps), s=46, color=BLUE, zorder=3)
        if phi:
            for c in caps:
                if np.ceil(c) <= 3:
                    ax.annotate("", (np.ceil(c) - 0.03, y), (c + 0.04, y),
                                arrowprops={"arrowstyle": "-|>", "color": ORANGE, "linewidth": 1.4,
                                            "shrinkA": 0, "shrinkB": 0})
            ax.annotate("0.1 ms", (1.05, y - 0.06), xytext=(0.82, y - 0.4), ha="center", fontsize=8.5,
                        color=TEXT2, arrowprops={"arrowstyle": "-", "color": TEXT2, "linewidth": 0.6})
            ax.text(1.55, y - 0.1, "0.9 ms", ha="center", va="top", fontsize=8.5, color=TEXT)
        ax.text(-0.3, y + 0.5, f"{name}: {what}", fontsize=9.5, color=TEXT, va="center")
        ax.text(-0.3, y + 0.33, result, fontsize=8.5, color=TEXT2, va="center")
    ax.scatter([], [], s=46, color=BLUE, label="observation captured")
    ax.plot([], [], color=TEXT2, linewidth=1.2, label="controller release (every 1 ms)")
    ax.plot([], [], color=ORANGE, linewidth=1.4, label="waiting to be used")
    fig.legend(frameon=False, fontsize=8.5, loc="lower center", bbox_to_anchor=(0.5, 0.0), ncol=3)
    label(ax, "time (ms); zero transport delay, publisher and controller both at 1 kHz", "")
    head(fig, "Same frequency, different age at use")
    save(fig, "fig1-same-frequency-age")
    plt.close(fig)
    return vals


def fig2(plt, S):
    """Age at use: 100 Hz FIFO, 200 Hz FIFO, 200 Hz latest-only (8 ms), and 7.9 ms latest-only."""
    C = S["conditions"]
    runs = {cid: window(read_rx(f"{cid}-raw")) for cid in
            ("II-100-fifo-s80", "II-200-fifo-s80", "II-200-latest-s80", "II-200-latest-s79")}
    vals = {}
    for cid, rx in runs.items():
        mean = float(np.mean(rx["age_ticks"])) * TICK_MS
        close(mean, C[cid]["age"]["age_ms"]["mean"])
        n = delivered_in_w(cid)
        assert n == C[cid]["age"]["flow"]["delivered"], (cid, n)
        vals[cid] = {"mean_ms": mean, "delivered": n, "max_ms": float(np.max(rx["age_ticks"])) * TICK_MS,
                     "discarded": C[cid]["age"]["flow"]["discarded"]}
    style = {"II-100-fifo-s80": (TEXT, "-", "100 Hz, queue every observation"),
             "II-200-fifo-s80": (ORANGE, "-", "200 Hz, queue every observation"),
             "II-200-latest-s80": (BLUE, "-", "200 Hz, keep only the newest waiting"),
             "II-200-latest-s79": (GREEN, (0, (3, 1.5)), "200 Hz, keep only the newest waiting, 7.9 ms stage")}

    def name(cid):
        v = vals[cid]
        return f"{style[cid][2]}: {v['delivered']} processed, mean {v['mean_ms']:.4g} ms"

    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 4.6), gridspec_kw={"width_ratios": [1, 1.15]})
    fig.subplots_adjust(left=0.07, right=0.98, top=0.81, bottom=0.34, wspace=0.22)
    for ax in (a, b):
        axes(ax)
    for cid in ("II-200-fifo-s80", "II-200-latest-s80", "II-100-fifo-s80"):
        rx = runs[cid]
        a.step(rx["tick"] * TICK_MS, rx["age_ticks"] * TICK_MS, where="post", color=style[cid][0], linewidth=1.4)
    a.set_xlim(100, 1100)
    a.set_ylim(0, 450)
    a.set_title("(a) whole window, 100–1100 ms", loc="left", fontsize=9.5, color=TEXT)
    a.text(560, 255, "still growing:\n+0.375 ms per ms", fontsize=8.5, color=TEXT, ha="right")
    a.text(1080, 40, "bounded (both near 12–19 ms)", fontsize=8.5, color=TEXT, ha="right")
    label(a, "time (ms)", "age at use (ms)")
    lo, hi = 6000, 6600
    for cid in ("II-100-fifo-s80", "II-200-latest-s80", "II-200-latest-s79"):
        rx = runs[cid]
        sel = (rx["tick"] >= lo) & (rx["tick"] < hi)
        b.step(rx["tick"][sel] * TICK_MS, rx["age_ticks"][sel] * TICK_MS, where="post", color=style[cid][0],
               linestyle=style[cid][1], linewidth=1.5)
    b.set_xlim(lo * TICK_MS, hi * TICK_MS)
    b.set_ylim(0, 25)
    b.set_title("(b) the bounded ones, zoom 600–660 ms", loc="left", fontsize=9.5, color=TEXT)
    label(b, "time (ms)", "age at use (ms)")
    for cid in style:
        a.plot([], [], color=style[cid][0], linestyle=style[cid][1], linewidth=1.6, label=name(cid))
    fig.legend(*a.get_legend_handles_labels(), frameon=False, fontsize=8.5, loc="lower left",
               bbox_to_anchor=(0.03, 0.0), ncol=1)
    head(fig, "Age at the controller under three delivery arrangements (8 ms processing stage)")
    save(fig, "fig2-age-at-use")
    plt.close(fig)
    return vals


def fig3(plt, S):
    """Alternating 5/11 ms delivery: nominal 8 ms vs timestamp-aware, position and command error."""
    c = S["conditions"]["III-100-alt5-11"]
    j1 = S["phases_ms"]["J1"]
    runs = {m: window(read_rx(f"III-100-alt5-11-{m}")) for m in ("nominal", "timestamp")}
    vals = {}
    for m, rx in runs.items():
        t = rx["tick"] * TICK_MS
        pos, cmd = (rx["q_hat"] - rx["q"]) * 1e3, rx["err"]
        inj = (t >= j1[0]) & (t < j1[1])
        v = {"pos_rms": rms(pos), "cmd_rms_mNm": rms(cmd) * 1e3, "pos_rms_J1": rms(pos[inj]),
             "cmd_rms_J1_mNm": rms(cmd[inj]) * 1e3}
        mm = c["methods"][m]
        close(v["pos_rms"], mm["window"]["pos_err_mrad"]["rms"], 1e-9)
        close(v["cmd_rms_mNm"] / 1e3, mm["window"]["tau_err"]["rms"], 1e-9)
        close(v["pos_rms_J1"], mm["phases"]["J1"]["pos_err_mrad"]["rms"], 1e-9)
        close(v["cmd_rms_J1_mNm"] / 1e3, mm["phases"]["J1"]["tau_err"]["rms"], 1e-9)
        vals[m] = v
    assert vals["timestamp"]["pos_rms_J1"] < vals["nominal"]["pos_rms_J1"]
    assert vals["timestamp"]["cmd_rms_J1_mNm"] > vals["nominal"]["cmd_rms_J1_mNm"]
    style = {"nominal": (ORANGE, "assume 8 ms"), "timestamp": (BLUE, "use the capture timestamp")}

    fig, (a, b) = plt.subplots(2, 1, figsize=(8, 5.8), sharex=True)
    fig.subplots_adjust(left=0.1, right=0.98, top=0.83, bottom=0.12, hspace=0.32)
    for ax, key, unit, ttl in ((a, "pos", "mrad", "(a) position estimate − true position"),
                               (b, "cmd", "mN·m", "(b) shadow torque − fresh-information torque")):
        axes(ax)
        ax.axvspan(*j1, color="#cfcfcf", alpha=0.35, linewidth=0)
        ax.axhline(0, color=TEXT2, linewidth=0.8)
        for m in ("nominal", "timestamp"):
            rx = runs[m]
            y = (rx["q_hat"] - rx["q"]) * 1e3 if key == "pos" else rx["err"] * 1e3
            ax.step(rx["tick"] * TICK_MS, y, where="post", color=style[m][0], linewidth=1.0)
        ax.set_title(ttl, loc="left", fontsize=9.5, color=TEXT)
        ax.set_ylabel(unit, color=TEXT2, fontsize=9)
    n, ts = vals["nominal"], vals["timestamp"]
    a.text(1095, 7.2, f"RMS 100–1100 ms: assume 8 ms {n['pos_rms']:.2f}, timestamp {ts['pos_rms']:.2f} mrad",
           ha="right", fontsize=8.5, color=TEXT)
    a.text(j1[0] + 5, -7.6, f"until peak acceleration ({j1[0]}–{j1[1]} ms):\nassume 8 ms {n['pos_rms_J1']:.2f}, timestamp {ts['pos_rms_J1']:.2f} mrad",
           fontsize=8.5, color=TEXT, va="bottom")
    a.set_ylim(-8.5, 9)
    b.text(1095, 88, f"RMS 100–1100 ms: assume 8 ms {n['cmd_rms_mNm']:.1f}, timestamp {ts['cmd_rms_mNm']:.1f} mN·m",
           ha="right", fontsize=8.5, color=TEXT)
    b.text(j1[0] + 5, -88, f"here the better position gives the larger torque error:\n"
           f"assume 8 ms {n['cmd_rms_J1_mNm']:.1f}, timestamp {ts['cmd_rms_J1_mNm']:.1f} mN·m", fontsize=8.5, color=TEXT, va="bottom")
    b.set_ylim(-100, 100)
    b.set_xlim(100, 1100)
    b.set_xlabel("time (ms); grey: start of the motion, up to the joint's peak acceleration (358 ms)", color=TEXT2,
                 fontsize=9)
    for m in ("nominal", "timestamp"):
        a.plot([], [], color=style[m][0], linewidth=1.6, label=style[m][1])
    fig.legend(*a.get_legend_handles_labels(), frameon=False, fontsize=8.5, loc="upper left",
               bbox_to_anchor=(0.09, 0.915), ncol=2)
    fig.text(0.01, 0.975, "Alternating 5/11 ms delivery: two ways to reconstruct the present", color=TEXT,
             fontsize=11, va="top")
    fig.text(0.01, 0.94, NOTE, color=TEXT2, fontsize=8, va="top")
    save(fig, "fig3-estimate-vs-command")
    plt.close(fig)
    return vals


def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["svg.hashsalt"] = "study003-editorial"
    OUT.mkdir(exist_ok=True)
    S = json.loads((RUN / "summary" / "primary.json").read_text())
    O = json.loads((RUN / "summary" / "sensitivity_offsets.json").read_text())
    return {"fig1": fig1(plt, S, O), "fig2": fig2(plt, S), "fig3": fig3(plt, S)}


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
