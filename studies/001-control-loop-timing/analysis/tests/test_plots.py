"""Plot behaviour (protocol.md §5). Inputs are synthetic; the figures are not results."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from matplotlib.colors import to_hex  # noqa: E402

from study001_analysis.plots import SERIES_COLORS, plot_ccdf, plot_miss_zoom, plot_timeline  # noqa: E402

T = 1_000_000.0


def runs(*scales):
    rng = np.random.default_rng(0)
    return [rng.exponential(scale, 1000) for scale in scales]


def test_ccdf_draws_one_line_per_run_on_a_log_probability_axis():
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": runs(1e4, 1.1e4), "load": runs(5e4, 6e4, 5.5e4)})

    assert len(ax.lines) == 5
    assert ax.get_yscale() == "log"
    plt.close(fig)


def test_ccdf_colors_follow_the_configuration_in_fixed_order():
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": runs(1e4, 1e4), "load": runs(5e4)})

    colors = [to_hex(line.get_color()) for line in ax.lines]
    assert colors == [SERIES_COLORS[0], SERIES_COLORS[0], SERIES_COLORS[1]]
    plt.close(fig)


def test_ccdf_names_each_configuration_in_the_legend_only():
    # Tails of different configurations end at the same probability (1/n), so labels at the tail ends
    # land beside other configurations' lines; on the formal E04 figure "E01 idle, default" sat on the
    # 1 ms line. The legend names each configuration once; no direct labels.
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": runs(1e4), "load": runs(5e4)})

    legend = [t.get_text() for t in ax.get_legend().get_texts()]
    assert legend == ["idle", "load"]
    assert [t for t in ax.texts if t.get_gid() == "direct-label"] == []
    plt.close(fig)


def test_ccdf_x_axis_is_in_microseconds():
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": [np.array([1000.0, 2000.0, 3000.0])]})

    assert ax.lines[0].get_xdata().max() == 3.0
    assert "µs" in ax.get_xlabel()
    plt.close(fig)


def test_timeline_marks_each_dropped_release_and_each_missed_deadline():
    # Grid points 0..5; release 2 was dropped; cycle at release 3 finished after its deadline.
    release = np.array([0, 1, 3, 4, 5]) * T
    start = release + 0.05 * T
    completion = start + np.array([0.3, 0.3, 1.2, 0.3, 0.3]) * T

    fig, ax = plt.subplots()
    marks = plot_timeline(ax, release, start, completion, T)

    assert marks == {"cycles": 5, "missed": 1, "dropped": 1}
    plt.close(fig)


def test_ccdf_uses_log_time_axis_and_marks_the_deadline():
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": runs(1e4)}, deadline_ns=T)

    assert ax.get_xscale() == "log"
    deadline_lines = [ln for ln in ax.lines if np.allclose(ln.get_xdata(), 1000.0)]
    assert len(deadline_lines) == 1
    assert [t.get_text() for t in ax.texts] == ["deadline (1 ms)"]
    plt.close(fig)


def test_ccdf_reports_values_that_cannot_appear_on_a_log_axis():
    fig, ax = plt.subplots()
    skipped = plot_ccdf(ax, {"idle": [np.array([0.0, -5.0, 1000.0, 2000.0])]})

    assert skipped == {"idle": 2}
    plt.close(fig)


def test_ccdf_legend_does_not_cover_the_deadline_label():
    fig, ax = plt.subplots(figsize=(8, 4.5))
    plot_ccdf(ax, {"E01 idle, default": runs(5e4, 6e4)}, deadline_ns=T)
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    label = next(t for t in ax.texts if t.get_text().startswith("deadline"))
    assert not ax.get_legend().get_window_extent(r).overlaps(label.get_window_extent(r))
    plt.close(fig)


def test_timeline_shows_the_wait_from_release_to_start_of_every_cycle():
    release = np.array([0, 1, 2]) * T
    start = release + np.array([0.05, 2.5, 0.05]) * T  # the second cycle waits 2.5 periods
    completion = start + 0.1 * T
    fig, ax = plt.subplots()
    plot_timeline(ax, release, start, completion, T)
    waits = [ln for ln in ax.lines if ln.get_gid() == "wait"]
    assert len(waits) == 3
    assert list(waits[1].get_xdata()) == [1.0, 3.5]  # ms from the first release
    plt.close(fig)


def test_ccdf_of_a_long_run_is_thinned_but_keeps_its_maximum():
    rng = np.random.default_rng(2)
    values = rng.lognormal(10, 1, 600_000)
    fig, ax = plt.subplots()
    plot_ccdf(ax, {"idle": [values]})
    x, _ = ax.lines[0].get_data()
    assert len(x) <= 3002
    assert np.isclose(np.max(x), values.max() / 1e3)
    plt.close(fig)


# ---------- zoom on the missed deadline ----------

def miss_episode(late_by):
    # Releases 0..3; the cycle at release 1 finishes `late_by` ns after its deadline (2 T).
    release = np.array([0, 1, 3, 4]) * T
    start = release + 0.05 * T
    completion = start + 0.3 * T
    completion[1] = 2 * T + late_by
    return release, start, completion


def test_zoom_reports_how_late_the_first_miss_finished():
    fig, ax = plt.subplots()
    marks = plot_miss_zoom(ax, *miss_episode(8_700), T)
    assert marks["late_us"] == pytest.approx(8.7)
    assert any(t.get_text() == "finished 8.7 µs late" for t in ax.texts)
    plt.close(fig)


def test_zoom_draws_the_deadline_and_the_late_bar_crossing_it():
    fig, ax = plt.subplots()
    plot_miss_zoom(ax, *miss_episode(8_700), T)
    deadline = [ln for ln in ax.lines if ln.get_gid() == "deadline"]
    bar = [ln for ln in ax.lines if ln.get_gid() == "late-bar"]
    assert len(deadline) == 1 and np.allclose(deadline[0].get_xdata(), 2.0)  # ms from the first release
    x0, x1 = bar[0].get_xdata()
    assert x0 < 2.0 < x1 == pytest.approx(2.0087)
    plt.close(fig)


def test_zoom_window_widens_so_a_long_overrun_stays_in_view():
    fig, ax = plt.subplots()
    plot_miss_zoom(ax, *miss_episode(400_000), T)
    lo, hi = ax.get_xlim()
    assert lo < 2.0 and hi > 2.4
    plt.close(fig)


def test_zoom_refuses_an_episode_without_a_miss():
    release = np.array([0, 1, 2]) * T
    with pytest.raises(ValueError):
        plot_miss_zoom(plt.subplots()[1], release, release + 0.05 * T, release + 0.3 * T, T)
    plt.close("all")
