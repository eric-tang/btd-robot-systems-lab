"""Figures and the V3 comparison table (protocol.md §5). Inputs are synthetic; nothing here is a result."""
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from study001_analysis import analyze, figures  # noqa: E402
from synthrun import make_run  # noqa: E402

US = 1_000.0
T = 1_000_000.0


# ---------- overrun episode (E04 900 µs timeline) ----------

def cycle_arrays(n=40, late=(12,), dropped=(13,)):
    grid = [g for g in range(n) if g not in dropped]
    release = np.array(grid, float) * T
    lag = np.full(release.size, 0.05 * T)
    response = np.full(release.size, 0.5 * T)
    for g in late:
        response[grid.index(g)] = 1.6 * T
    return {"release": release, "release_lag": lag, "response": response}


def test_episode_is_the_first_miss_with_context_before_and_after():
    ep = figures.overrun_episode(cycle_arrays(late=(12, 30)), T, before=3, after=5)
    assert ep["release"][0] == 9 * T            # 3 cycles before the first miss (release 12)
    assert ep["release"].size == 3 + 1 + 5
    assert ep["start"][3] == 12 * T + 0.05 * T   # start = release + release lag
    assert ep["completion"][3] == 12 * T + 1.6 * T
    assert ep["first_miss_index"] == 3


def test_episode_is_clipped_at_the_ends_of_the_run():
    ep = figures.overrun_episode(cycle_arrays(late=(1,), dropped=()), T, before=3, after=5)
    assert ep["release"][0] == 0 and ep["first_miss_index"] == 1


def test_no_episode_without_a_miss():
    assert figures.overrun_episode(cycle_arrays(late=(), dropped=()), T) is None


# ---------- V3 against the measurement ----------

def v3_pair(case, intervals_ns, read_mean_us, read_max_us, v3, misses=0, dropped=0, level=0):
    snap = {f"OneJoint.stats/read_cycle/{k}": v for k, v in v3.items()}
    result = {"run_id": f"{case}-x", "config": {"case": case}, "usable": True,
              "v1": {"read": {"mean": read_mean_us * US, "max": read_max_us * US}},
              "counts": {"misses": misses, "dropped_releases": dropped},
              "v3": {"snapshot": snap, "diagnostics": {"cm_max_level": level}}}
    return result, {"start_interval": np.asarray(intervals_ns, float)}


V3 = {"periodicity/average": 1000.1, "periodicity/min": 500.0, "periodicity/max": 2000.0,
      "execution_time/average": 1.3, "execution_time/max": 52.0}


def test_v3_table_puts_each_v3_value_next_to_its_measured_equivalent():
    pair = v3_pair("e01", [T, 0.5 * T, 2 * T, np.nan], 1.2, 50.0, V3, misses=2, dropped=1, level=1)
    row, = figures.v3_table([pair])
    assert row["case"] == "e01" and row["runs"] == 1
    assert row["v3_rate_mean_hz"] == 1000.1
    # per-cycle rate 1/interval, as the periodicity statistic is: mean of 1000, 2000 and 500 Hz
    assert row["measured_rate_mean_hz"] == pytest.approx(3500 / 3)
    assert row["measured_rate_min_hz"] == pytest.approx(500) and row["measured_rate_max_hz"] == pytest.approx(2000)
    assert row["v3_read_mean_us"] == 1.3 and row["measured_read_mean_us"] == 1.2
    assert row["v3_read_max_us"] == 52.0 and row["measured_read_max_us"] == 50.0
    assert row["misses_median"] == 2 and row["runs_with_misses"] == 1 and row["runs_flagged"] == 1


def test_v3_table_takes_the_median_over_runs_and_skips_unusable_ones():
    pairs = [v3_pair("e01", [T], 1.0, 10.0, {**V3, "periodicity/average": a}) for a in (999.0, 1001.0, 1003.0)]
    bad = v3_pair("e01", [T], 1.0, 10.0, {**V3, "periodicity/average": 5000.0})
    bad[0]["usable"] = False
    row, = figures.v3_table(pairs + [bad])
    assert row["runs"] == 3 and row["v3_rate_mean_hz"] == 1001.0


def test_v3_table_rows_follow_the_protocol_case_order():
    pairs = [v3_pair(c, [T], 1.0, 10.0, V3) for c in ("e04d900", "e01", "e00")]
    assert [r["case"] for r in figures.v3_table(pairs)] == ["e00", "e01", "e04d900"]


def test_v3_table_renders_as_markdown_with_one_line_per_case():
    md = figures.table_markdown(figures.v3_table([v3_pair("e01", [T], 1.0, 10.0, V3)]))
    lines = md.strip().splitlines()
    assert lines[0].startswith("| Case") and len(lines) == 3
    assert "1000.1" in lines[2]


# ---------- command line ----------

def test_command_line_writes_figures_and_stamps_development_data(tmp_path):
    runs = tmp_path / "runs"
    make_run(runs, "syn-e01-r1")
    out = tmp_path / "analysis"
    analyze.main([str(runs / "syn-e01-r1"), "--out", str(out)])
    figs = tmp_path / "figures"
    assert figures.main([str(out), "--out", str(figs)]) == 0
    index = json.loads((figs / "figures.json").read_text())
    assert index["label"] == "synthetic_or_development"
    assert "ccdf_release_lag.svg" in index["made"]
    assert "timeline_e04d900.svg" in index["skipped"]  # no E04 900 µs run given
    assert not any("idle_split" in k for k in [*index["made"], *index["skipped"]])  # dropped (author, 2026-11-29)
    svg = (figs / "ccdf_release_lag.svg").read_text()
    assert "SYNTHETIC OR DEVELOPMENT DATA" in svg
    assert (figs / "v3_table.md").read_text().count("| e01 |") == 1


# ---------- corrections after the formal analysis; synthetic inputs ----------

def test_v3_table_reports_misses_as_unknown_when_no_run_was_traced():
    # An untraced run has no V2, so the analysis writes no "misses" count. That is unknown, not zero.
    pair = v3_pair("o1", [T], 1.0, 10.0, V3)
    del pair[0]["counts"]["misses"]
    row, = figures.v3_table([pair])
    assert row["misses_median"] is None and row["runs_with_misses"] is None
    assert "| n/a | n/a |" in figures.table_markdown([row])


def test_v3_table_gives_the_actual_rate_from_the_mean_interval_beside_the_per_cycle_mean():
    # Intervals 0.5 T and 1.5 T: the loop ran 1000 cycles per second, but the mean of 1/interval
    # (what ros2_control reports) is (2000 + 666.7) / 2 = 1333.3 Hz.
    row, = figures.v3_table([v3_pair("e02", [0.5 * T, 1.5 * T], 1.0, 10.0, V3)])
    assert row["measured_rate_from_mean_interval_hz"] == pytest.approx(1000.0)
    assert row["measured_rate_mean_hz"] == pytest.approx(4000 / 3)


def test_v3_table_prints_counts_as_whole_numbers():
    row, = figures.v3_table([v3_pair("e04d1500", [T], 1.0, 10.0, V3, misses=298_765)])
    assert "| 298765 |" in figures.table_markdown([row])


def test_command_line_also_writes_a_png_of_each_figure(tmp_path):
    runs = tmp_path / "runs"
    make_run(runs, "syn-e01-r1")
    out = tmp_path / "analysis"
    analyze.main([str(runs / "syn-e01-r1"), "--out", str(out)])
    figs = tmp_path / "figures"
    figures.main([str(out), "--out", str(figs)])
    assert (figs / "ccdf_release_lag.png").read_bytes()[:4] == b"\x89PNG"


def test_timeline_figure_has_the_timeline_and_a_zoom_on_the_missed_deadline():
    ep = figures.overrun_episode(cycle_arrays(late=(12,)), T, before=3, after=5)
    fig, marks = figures.timeline_figure(ep, T)
    timeline, zoom = fig.axes
    assert marks["cycles"] == 9 and marks["missed"] == 1
    assert marks["late_us"] > 0
    assert any(ln.get_gid() == "late-bar" for ln in zoom.lines)
    assert timeline.get_xlabel() == "Time from first release (ms)"
    plt.close(fig)
