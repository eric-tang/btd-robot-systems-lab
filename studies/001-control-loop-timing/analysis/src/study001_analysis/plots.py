"""Figures for Study 001 (protocol.md §5), light mode for the article.

Colors come from the dataviz reference palette: categorical slots in fixed order, validated
for adjacent-pair colour-vision separation (slots 1-4). Three of them sit below 3:1 contrast on
white, so every configuration is also named by a direct label and in the legend. Red is reserved
for the missed-deadline status and always carries a text label.
"""
import numpy as np

from .summary import ccdf, thin_ccdf

SERIES_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # slots 1-4: blue, orange, aqua, yellow
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#e5e5e5"
NEUTRAL = "#9c9c9c"
STATUS_CRITICAL = "#d6292b"


def _style_axes(ax):
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(NEUTRAL)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.xaxis.label.set_color(TEXT_SECONDARY)
    ax.yaxis.label.set_color(TEXT_SECONDARY)


def plot_ccdf(ax, groups, xlabel="Release lag (µs)", deadline_ns=None):
    """Tail plot: for each configuration (dict key, in order), one line per run.

    Values are nanoseconds; the x axis shows microseconds on a log scale, so idle and loaded
    tails fit on one figure. The y axis is the fraction of cycles at or above each value,
    also logarithmic, so the tail is visible. Values <= 0 cannot appear on a log axis; they
    are left out and their count per configuration is returned, so nothing vanishes unreported.
    """
    if len(groups) > len(SERIES_COLORS):
        raise ValueError(f"at most {len(SERIES_COLORS)} configurations per plot; facet instead")
    skipped = {}
    for color, (label, run_list) in zip(SERIES_COLORS, groups.items()):
        skipped[label] = 0
        for i, values in enumerate(run_list):
            us = np.asarray(values, dtype=float) / 1e3
            skipped[label] += int(np.sum(us <= 0))
            x, p = thin_ccdf(*ccdf(us[us > 0]))
            ax.step(x, p, where="post", color=color, linewidth=1.5, alpha=0.85,
                    label=label if i == 0 else None)
    if deadline_ns is not None:  # implicit deadline: release + period
        ax.axvline(deadline_ns / 1e3, color=TEXT_SECONDARY, linewidth=1, linestyle=(0, (4, 3)))
        ax.annotate(f"deadline ({deadline_ns / 1e6:g} ms)", (deadline_ns / 1e3, 1.0), xytext=(4, -2),
                    textcoords="offset points", color=TEXT_SECONDARY, fontsize=8, va="top")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Fraction of cycles ≥ value")
    # Tails fall to the lower right and the deadline label sits top right; the lower left stays empty.
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY, loc="lower left")
    _style_axes(ax)
    return skipped


def plot_timeline(ax, release, start, completion, period):
    """Timeline of consecutive cycles: grid of releases, execution bars, misses and dropped releases.

    Times are nanoseconds; the x axis shows milliseconds from the first release.
    Returns the counts of what was drawn, so callers and tests can check the figure.
    """
    release, start, completion = (np.asarray(a, dtype=float) for a in (release, start, completion))
    t0 = release[0]
    n = np.rint((release - t0) / period).astype(int)
    grid = np.arange(n[0], n[-1] + 1)
    dropped = np.setdiff1d(grid, n)
    missed = completion > release + period

    ms = lambda t: (t - t0) / 1e6  # noqa: E731
    for g in grid:
        ax.axvline(ms(t0 + g * period), color=GRID, linewidth=0.8, zorder=0)
    for r, s, f, late in zip(release, start, completion, missed):
        ax.plot([ms(r), ms(s)], [0, 0], color=NEUTRAL, linewidth=1.5, gid="wait")  # release -> start
        ax.plot([ms(s), ms(f)], [0, 0], color=STATUS_CRITICAL if late else SERIES_COLORS[0],
                linewidth=8, solid_capstyle="butt")
        ax.plot([ms(r + period)] * 2, [-0.15, 0.15], color=NEUTRAL, linewidth=1)  # deadline tick
    ax.plot([], [], color=NEUTRAL, linewidth=1.5, label="waiting (release → start)")
    ax.plot([], [], color=SERIES_COLORS[0], linewidth=8, label="running (start → completion)")
    if missed.any():
        ax.plot([], [], color=STATUS_CRITICAL, linewidth=8, label="missed deadline")
    if dropped.size:
        ax.plot(ms(t0 + dropped * period), np.full(dropped.size, 0.45), linestyle="none", marker="v",
                markersize=8, markerfacecolor="white", markeredgecolor=TEXT_SECONDARY,
                label="dropped release")
    ax.set_yticks([])
    ax.set_ylim(-1, 1)
    ax.set_xlabel("Time from first release (ms)")
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY, loc="lower left", bbox_to_anchor=(0, 1.0),
              ncol=4, borderaxespad=0)
    _style_axes(ax)
    ax.spines["left"].set_visible(False)
    return {"cycles": int(release.size), "missed": int(missed.sum()), "dropped": int(dropped.size)}


def plot_miss_zoom(ax, release, start, completion, period, before_ns=100_000, after_ns=50_000):
    """Zoom strip around the first missed deadline of a timeline episode.

    A miss of a few microseconds is invisible on a millisecond timeline, so this strip shows the
    late cycle's bar crossing its deadline. The window is `before_ns` before the deadline to
    `after_ns` after it, widened if the cycle finished later than that. Times are nanoseconds; the x
    axis is in milliseconds from the first release, like plot_timeline's.
    """
    release, start, completion = (np.asarray(a, dtype=float) for a in (release, start, completion))
    late = np.flatnonzero(completion > release + period)
    if not late.size:
        raise ValueError("no missed deadline in this episode")
    i = int(late[0])
    t0, deadline = release[0], release[i] + period
    late_us = (completion[i] - deadline) / 1e3
    ms = lambda t: (t - t0) / 1e6  # noqa: E731
    lo = deadline - before_ns
    hi = max(deadline + after_ns, completion[i] + 0.25 * (completion[i] - deadline))

    ax.plot([ms(max(start[i], lo)), ms(completion[i])], [0, 0], color=STATUS_CRITICAL, linewidth=8,
            solid_capstyle="butt", gid="late-bar")
    if i + 1 < start.size and start[i + 1] < hi:
        ax.plot([ms(start[i + 1]), ms(min(completion[i + 1], hi))], [0, 0], color=SERIES_COLORS[0],
                linewidth=8, solid_capstyle="butt")
    ax.axvline(ms(deadline), color=NEUTRAL, linewidth=1, gid="deadline")
    ax.annotate("deadline", (ms(deadline), 0.75), xytext=(-3, 0), textcoords="offset points",
                color=TEXT_SECONDARY, fontsize=8, va="center", ha="right")
    ax.annotate(f"finished {late_us:.1f} µs late", (ms(completion[i]), 0.75), xytext=(3, 0),
                textcoords="offset points", color=TEXT_SECONDARY, fontsize=8, va="center")
    ax.set_xlim(ms(lo), ms(hi))
    ax.set_ylim(-1, 1.3)
    ax.set_yticks([])
    step = 50_000
    ticks = np.arange(-(before_ns // step), (hi - deadline) // step + 1) * step
    ax.set_xticks([ms(deadline + d) for d in ticks])
    ax.set_xticklabels([f"{ms(deadline):g} ms" if d == 0 else f"{d / 1e3:+.0f} µs".replace("-", "−")
                        for d in ticks], fontsize=8, color=TEXT_SECONDARY)
    ax.set_title("zoom: around the missed deadline", fontsize=9, color=TEXT_SECONDARY, loc="left")
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(TEXT_SECONDARY)
    return {"late_us": float(late_us), "window_us": [float((lo - deadline) / 1e3), float((hi - deadline) / 1e3)]}
