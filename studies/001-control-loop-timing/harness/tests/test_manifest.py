"""Tests for the parsing parts of manifest.py, using a small fake sysfs tree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import manifest  # noqa: E402


def write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def test_cpulist_expands_ranges_and_singles():
    assert manifest.parse_cpulist("0-3,6,8-9\n") == [0, 1, 2, 3, 6, 8, 9]


def test_cpulist_empty_is_empty():
    assert manifest.parse_cpulist("") == []


def test_core_types_from_hybrid_pmu_directories(tmp_path):
    write(tmp_path, "sys/devices/cpu_core/cpus", "0-3\n")
    write(tmp_path, "sys/devices/cpu_atom/cpus", "4-13\n")

    assert manifest.core_types(tmp_path) == {"cpu_core": list(range(0, 4)), "cpu_atom": list(range(4, 14))}


def test_core_types_empty_on_non_hybrid_machine(tmp_path):
    assert manifest.core_types(tmp_path) == {}


def test_idle_states_listed_in_state_order(tmp_path):
    base = "sys/devices/system/cpu/cpu0/cpuidle"
    for i, (name, lat) in enumerate([("POLL", 0), ("C1E", 1), ("C6", 140), ("C10", 310)]):
        write(tmp_path, f"{base}/state{i}/name", f"{name}\n")
        write(tmp_path, f"{base}/state{i}/latency", f"{lat}\n")
        write(tmp_path, f"{base}/state{i}/residency", f"{lat * 3}\n")
        write(tmp_path, f"{base}/state{i}/disable", "0\n")

    states = manifest.idle_states(tmp_path, cpu=0)

    assert [s["name"] for s in states] == ["POLL", "C1E", "C6", "C10"]
    assert states[3] == {"state": 3, "name": "C10", "latency_us": 310, "residency_us": 930, "disabled": False}


def test_per_cpu_value_reports_distinct_values(tmp_path):
    for cpu, gov in enumerate(["powersave", "powersave", "performance"]):
        write(tmp_path, f"sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor", f"{gov}\n")

    assert manifest.per_cpu_values(tmp_path, "cpufreq/scaling_governor") == {
        "performance": [2],
        "powersave": [0, 1],
    }


def test_preempt_mode_from_kernel_log():
    log = "Nov 26 kernel: Linux version 7.0.0\nNov 26 kernel: Dynamic Preempt: lazy\n"

    assert manifest.preempt_mode_from_log(log) == "lazy"


def test_preempt_mode_unknown_when_absent():
    assert manifest.preempt_mode_from_log("nothing here") is None


def test_timespan_with_several_units_in_microseconds():
    assert manifest.parse_timespan_us("1h 5min 4.482885s") == 3_904_482_885
    assert manifest.parse_timespan_us("2d 3ms 7us") == 172_800_003_007


def test_timespan_zero_means_never_triggered():
    assert manifest.parse_timespan_us("0") is None


def test_timer_triggers_from_systemctl_show():
    text = ("LastTriggerUSecMonotonic=5min 4.482885s\nId=update-notifier-download.timer\n\n"
            "LastTriggerUSecMonotonic=0\nId=fstrim.timer\n")
    assert manifest.parse_timer_triggers(text) == {
        "update-notifier-download.timer": 304_482_885, "fstrim.timer": None}


def test_timers_fired_inside_the_window_only():
    end = {"b.timer": 260, "a.timer": 150, "c.timer": 100, "d.timer": 400, "e.timer": None}
    # measurement window 120..300 µs (given in ns, as run_case records it)
    assert manifest.timers_fired_between(end, 120_000, 300_000) == ["a.timer", "b.timer"]
