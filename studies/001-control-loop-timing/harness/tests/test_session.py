"""Tests for the decision parts of session.py (protocol.md §4)."""
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import session  # noqa: E402

NAMES = [c["name"] for c in session.CONFIGS]


# ---------- the matrix ----------

def test_matrix_has_the_nine_configurations_of_the_plan():
    assert NAMES == ["e00", "e01", "e02", "e03a", "e03b", "e04d500", "e04d900", "e04d1500", "o1"]


def test_only_o1_runs_without_the_kernel_trace():
    untraced = [c["name"] for c in session.CONFIGS if "--trace" not in c["args"]]
    assert untraced == ["o1"]


@pytest.mark.parametrize("name,args", [
    ("e00", ["--delay-us", "300"]),
    ("e02", ["--load"]),
    ("e03a", ["--policy", "fifo"]),
    ("e03b", ["--policy", "fifo", "--load"]),
    ("e04d1500", ["--delay-us", "1500"]),
])
def test_configuration_arguments(name, args):
    cfg = next(c for c in session.CONFIGS if c["name"] == name)
    for a in args:
        assert a in cfg["args"]
    i = cfg["args"].index(args[0])
    assert cfg["args"][i:i + len(args)] == args


def test_e01_and_o1_have_no_load_delay_or_fifo():
    for name in ("e01", "o1"):
        args = next(c for c in session.CONFIGS if c["name"] == name)["args"]
        assert not {"--load", "--policy", "--delay-us"} & set(args)


# ---------- the order ----------

def test_plan_runs_every_configuration_once_per_block():
    plan = session.plan(seed=7, repeats=5, names=NAMES)
    assert len(plan) == 45
    for block in range(5):
        chunk = plan[block * 9:(block + 1) * 9]
        assert sorted(e["config"] for e in chunk) == sorted(NAMES)
        assert {e["repeat"] for e in chunk} == {block + 1}


def test_plan_is_reproducible_from_the_seed():
    assert session.plan(seed=7, repeats=5, names=NAMES) == session.plan(seed=7, repeats=5, names=NAMES)


def test_plan_order_differs_between_blocks_and_seeds():
    a = session.plan(seed=7, repeats=5, names=NAMES)
    b = session.plan(seed=8, repeats=5, names=NAMES)
    assert [e["config"] for e in a] != [e["config"] for e in b]
    blocks = {tuple(e["config"] for e in a[i * 9:(i + 1) * 9]) for i in range(5)}
    assert len(blocks) > 1


def test_plan_entries_are_numbered_in_order():
    plan = session.plan(seed=1, repeats=2, names=["e01", "o1"])
    assert [e["index"] for e in plan] == [0, 1, 2, 3]


def test_run_case_argv_forwards_case_repeat_and_times():
    cfg = next(c for c in session.CONFIGS if c["name"] == "e03b")
    argv = session.run_case_argv(cfg, repeat=3, dev=False, warmup_s=30, duration_s=600)
    assert argv[:4] == ["--case", "e03b", "--repeat", "3"]
    assert argv[argv.index("--warmup-s") + 1] == "30"
    assert argv[argv.index("--duration-s") + 1] == "600"
    assert "--dev" not in argv


def test_run_case_argv_marks_development_sessions():
    cfg = session.CONFIGS[0]
    assert "--dev" in session.run_case_argv(cfg, repeat=1, dev=True, warmup_s=5, duration_s=20)


# ---------- resuming and stopping ----------

def test_pending_skips_entries_whose_latest_result_is_complete():
    plan = session.plan(seed=1, repeats=1, names=["e01", "e02", "o1"])
    results = [
        {"index": 0, "status": "refused"},
        {"index": 1, "status": "complete"},
        {"index": 0, "status": "complete"},  # rerun of entry 0
        {"index": 2, "status": "error"},
    ]
    assert [e["index"] for e in session.pending(plan, results)] == [2]


def test_two_failures_in_a_row_stop_the_session():
    assert not session.too_many_failures([{"status": "complete"}, {"status": "refused"}])
    assert session.too_many_failures([{"status": "error"}, {"status": "refused"}])
    assert not session.too_many_failures([{"status": "error"}, {"status": "complete"}])


def test_run_id_and_status_from_run_case_output():
    out = "some log line\ndev-e01-r2-20261126T222912: complete\n"
    assert session.parse_run_case_output(out) == ("dev-e01-r2-20261126T222912", "complete")
    out = "e02-r1-20261126T211603: refused (trace recording failed (exit 1); see log)\n"
    assert session.parse_run_case_output(out) == ("e02-r1-20261126T211603", "refused")


def test_unparseable_run_case_output_is_an_error_not_a_guess():
    assert session.parse_run_case_output("Traceback ...\n") == (None, "error")


# ---------- preflight ----------

AC = {"AC": {"type": "Mains", "online": "1"}, "BAT0": {"type": "Battery", "status": "Full"}}
SSH = {"Id": "15", "Class": "user", "Type": "tty", "Seat": "", "Remote": "yes"}
DESKTOP = {"Id": "3", "Class": "user", "Type": "wayland", "Seat": "seat0", "Remote": "no"}
GREETER = {"Id": "c1", "Class": "greeter", "Type": "wayland", "Seat": "seat0", "Remote": "no"}
PAUSED = {t: "inactive" for t in session.UPDATER_TIMERS}
HELD = ["timer: 00:00~24:00/4", "last: today at 18:26 PST", "hold: forever", "next: n/a"]


def ok_inputs(**over):
    base = dict(power=AC, sessions=[SSH, GREETER], timers=PAUSED, processes=["-bash", "sleep 600"],
                snap=HELD, dev=False)
    base.update(over)
    return base


def test_preflight_passes_with_ssh_only_on_ac_with_updates_paused():
    assert session.preflight_problems(**ok_inputs()) == []


def test_preflight_refuses_battery_power():
    power = {"AC": {"type": "Mains", "online": "0"}, "BAT0": {"type": "Battery"}}
    assert any("AC" in p for p in session.preflight_problems(**ok_inputs(power=power)))


def test_preflight_refuses_a_logged_in_desktop_session():
    problems = session.preflight_problems(**ok_inputs(sessions=[SSH, DESKTOP]))
    assert any("desktop" in p for p in problems)


def test_preflight_refuses_an_active_updater_timer():
    timers = dict(PAUSED, **{"apt-daily.timer": "active"})
    problems = session.preflight_problems(**ok_inputs(timers=timers))
    assert any("apt-daily.timer" in p for p in problems)


def test_preflight_refuses_a_running_package_manager():
    for cmd in ("apt install x", "/usr/bin/apt-get update", "/usr/bin/dpkg --configure -a",
                "/usr/bin/python3 /usr/bin/unattended-upgrade", "/usr/libexec/packagekitd"):
        problems = session.preflight_problems(**ok_inputs(processes=["-bash", cmd]))
        assert problems, cmd


def test_preflight_ignores_the_idle_unattended_upgrade_shutdown_helper():
    helper = "/usr/bin/python3 /usr/share/unattended-upgrades/unattended-upgrade-shutdown --wait-for-signal"
    assert session.preflight_problems(**ok_inputs(processes=["-bash", helper])) == []


def test_development_sessions_tolerate_updates_and_desktop_but_not_battery():
    dev = ok_inputs(sessions=[DESKTOP], timers=dict(PAUSED, **{"apt-daily.timer": "active"}), dev=True)
    assert session.preflight_problems(**dev) == []
    dev["power"] = {"AC": {"type": "Mains", "online": "0"}}
    assert session.preflight_problems(**dev)


def test_preflight_refuses_snap_refreshes_that_are_not_held():
    unheld = ["timer: 00:00~24:00/4", "last: today at 18:26 PST", "next: tomorrow at 00:35 PST"]
    assert any("snap" in p for p in session.preflight_problems(**ok_inputs(snap=unheld)))


def test_updater_timers_are_the_ones_the_manifest_records():
    import manifest
    assert session.UPDATER_TIMERS == manifest.UPDATER_TIMERS


def test_resume_refuses_a_different_commit():
    session.check_resume({"revision": "abc"}, "abc")
    with pytest.raises(session.SessionRefused):
        session.check_resume({"revision": "abc"}, "def")


def test_preflight_refuses_a_local_console_login():
    console = {"Id": "4", "Class": "user", "Type": "tty", "Seat": "seat0", "Remote": "no"}
    assert session.preflight_problems(**ok_inputs(sessions=[SSH, console]))
