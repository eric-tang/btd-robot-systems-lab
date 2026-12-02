"""Tests for run_case.py: the decisions it makes before and during a run (protocol.md §3, §4)."""
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_case  # noqa: E402


def cfg(*extra):
    return run_case.parse_args(["--case", "e01", "--repeat", "1", *extra])


def test_defaults_follow_the_protocol():
    c = cfg()
    assert (c.warmup_s, c.duration_s) == (30, 600)
    assert (c.policy, c.load, c.trace, c.delay_us, c.delay_stage) == ("default", False, False, 0, "read")


@pytest.mark.parametrize("bad", [
    ["--case", "../x", "--repeat", "1"],
    ["--case", "e01", "--repeat", "0"],
    ["--case", "e01", "--repeat", "1", "--policy", "rr"],
    ["--case", "e01", "--repeat", "1", "--delay-us", "-1"],
    ["--case", "e01", "--repeat", "1", "--duration-s", "1801", "--trace"],
])
def test_invalid_settings_are_refused(bad):
    with pytest.raises(SystemExit):
        run_case.parse_args(bad)


def test_formal_runs_need_a_clean_revision():
    with pytest.raises(run_case.RunRefused, match="dirty"):
        run_case.check_revision("867dfde-dirty", dev=False)
    with pytest.raises(run_case.RunRefused, match="REVISION"):
        run_case.check_revision(None, dev=False)
    run_case.check_revision("867dfde", dev=False)
    run_case.check_revision("867dfde-dirty", dev=True)


def test_run_id_is_unique_and_safe_as_a_trace_name():
    rid = run_case.run_id(cfg(), stamp="20261127T2100")
    assert rid == "e01-r1-20261127T2100"
    assert run_case.SAFE_NAME.fullmatch(rid)


def test_dev_runs_are_marked_in_the_run_id():
    assert run_case.run_id(cfg("--dev"), stamp="20261127T2100") == "dev-e01-r1-20261127T2100"


def test_load_command_covers_warmup_and_measurement_on_every_cpu():
    cmd = run_case.stress_cmd(ncpu=14, seconds=630)
    assert cmd == ["stress-ng", "--cpu", "14", "--cpu-method", "matrixprod", "--timeout", "690s"]


def test_launch_passes_probe_settings():
    cmd = run_case.launch_cmd(Path("/d/run"), delay_us=900, delay_stage="read")
    assert cmd[:3] == ["ros2", "launch", "study001_bringup"]
    assert {"hardware:=probe", "output_dir:=/d/run", "delay_us:=900", "delay_stage:=read"} <= set(cmd)


def test_trace_goes_through_the_wrapper_without_a_password_prompt():
    assert run_case.trace_cmd("e01-r1-x", 4242, 600) == [
        "sudo", "-n", "/usr/local/sbin/s001-trace", "record", "e01-r1-x", "4242", "600"]


def test_bag_records_diagnostics_but_not_the_1khz_statistics_topic():
    # Recording the per-cycle statistics topic would add a competing process (about 2 GB per run).
    cmd = run_case.bag_cmd(Path("/d/run"))
    assert cmd[:3] == ["ros2", "bag", "record"]
    assert "/diagnostics" in cmd
    assert not any("statistics" in a for a in cmd)
    assert cmd[cmd.index("-o") + 1] == "/d/run/v3-bag"


def test_full_statistics_are_captured_once_as_a_snapshot():
    cmd = run_case.stats_snapshot_cmd()
    assert cmd[:3] == ["ros2", "topic", "echo"]
    assert "--once" in cmd and "--full-length" in cmd
    assert "/controller_manager/statistics/full" in cmd


def test_the_snapshot_does_not_start_a_ros2_daemon_that_outlives_the_run():
    assert "--no-daemon" in run_case.stats_snapshot_cmd()


def test_default_policy_runs_drop_the_rtprio_limit_so_the_node_cannot_get_fifo():
    assert run_case.rtprio_limit_for("default", current=(99, 99)) == (0, 0)


def test_fifo_runs_need_an_rtprio_limit_of_at_least_50():
    assert run_case.rtprio_limit_for("fifo", current=(99, 99)) is None  # leave as is
    with pytest.raises(run_case.RunRefused, match="rtprio"):
        run_case.rtprio_limit_for("fifo", current=(0, 0))


@pytest.mark.parametrize("policy,reported,ok", [
    ("default", "SCHED_OTHER", True), ("default", "SCHED_FIFO", False),
    ("fifo", "SCHED_FIFO", True), ("fifo", "SCHED_OTHER", False),
])
def test_the_policy_the_probe_reports_must_match_the_case(policy, reported, ok):
    if ok:
        run_case.check_policy(policy, {"loop_policy": reported})
    else:
        with pytest.raises(run_case.RunRefused, match="policy"):
            run_case.check_policy(policy, {"loop_policy": reported})


def test_waits_for_the_probe_to_report_the_loop_thread(tmp_path):
    info = tmp_path / "probe-info.txt"

    def later():
        time.sleep(0.3)
        info.write_text("status=running\nloop_tid=4242\nloop_policy=SCHED_OTHER\n")
    threading.Thread(target=later).start()

    got = run_case.wait_for_probe(info, timeout_s=5, poll_s=0.05)
    assert got["loop_tid"] == "4242"


def test_gives_up_if_the_probe_never_reports(tmp_path):
    with pytest.raises(run_case.RunRefused, match="probe"):
        run_case.wait_for_probe(tmp_path / "probe-info.txt", timeout_s=0.2, poll_s=0.05)


def test_checksums_cover_every_output_file(tmp_path):
    (tmp_path / "a.bin").write_bytes(b"abc")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.txt").write_text("x")

    lines = run_case.checksums(tmp_path).splitlines()

    assert lines == [
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad  a.bin",
        "2d711642b726b04401627ca9fbac32f5c8530fb1903cc4db02258717921a4881  sub/b.txt",
    ]


def test_snapshot_names_the_message_type_so_it_needs_no_type_discovery():
    cmd = run_case.stats_snapshot_cmd()
    assert cmd[-2:] == ["/controller_manager/statistics/full", "pal_statistics_msgs/msg/Statistics"]
    assert float(cmd[cmd.index("--spin-time") + 1]) >= 5


GOOD_SNAPSHOT = """header:
  stamp:
    sec: 1795761794
statistics:
- name: OneJoint.stats/read_cycle/periodicity/sample_count
  value: 26753.0
- name: OneJoint.stats/read_cycle/execution_time/sample_count
  value: 26754.0
"""


def test_a_snapshot_with_the_statistics_is_accepted():
    assert run_case.snapshot_ok(GOOD_SNAPSHOT)


def test_a_failed_snapshot_is_recognised():
    failed = ("WARNING: topic [/controller_manager/statistics/full] does not appear to be published yet\n"
              "Could not determine the type for the passed topic\n")
    assert not run_case.snapshot_ok(failed)
    assert not run_case.snapshot_ok("")


def test_diagnostics_bag_is_exported_to_json_lines_after_the_run():
    cmd = run_case.export_diagnostics_cmd("/d/run")
    assert cmd[1].endswith("export_diagnostics.py")
    assert cmd[2:] == ["/d/run/v3-bag", "/d/run/v3-diagnostics.jsonl"]


def test_the_formal_trace_profile_is_the_default_and_uses_the_protocol_wrapper():
    c = cfg("--trace")
    assert c.trace_profile == "formal"
    assert run_case.trace_wrapper(c) == "/usr/local/sbin/s001-trace"


def test_the_exploratory_trace_profile_uses_its_own_wrapper():
    c = cfg("--trace", "--trace-profile", "explore", "--dev", "--duration-s", "300")
    assert run_case.trace_wrapper(c) == "/usr/local/sbin/s001-trace-x"
    assert run_case.trace_cmd("dev-e03a-r1-x", 4242, 300, run_case.trace_wrapper(c)) == [
        "sudo", "-n", "/usr/local/sbin/s001-trace-x", "record", "dev-e03a-r1-x", "4242", "300"]


@pytest.mark.parametrize("bad", [
    ["--trace", "--trace-profile", "explore"],                         # never on a formal run
    ["--trace-profile", "explore", "--dev"],                           # profile without tracing
    ["--trace", "--trace-profile", "explore", "--dev", "--duration-s", "901"],  # wrapper limit
    ["--trace", "--trace-profile", "other", "--dev"],
])
def test_the_exploratory_profile_is_refused_outside_development_traced_runs(bad):
    with pytest.raises(SystemExit):
        cfg(*bad)


def test_the_function_graph_profile_uses_its_own_wrapper_on_development_runs_only():
    c = cfg("--trace", "--trace-profile", "graph", "--dev", "--duration-s", "300")
    assert run_case.trace_wrapper(c) == "/usr/local/sbin/s001-trace-g"
    with pytest.raises(SystemExit):
        cfg("--trace", "--trace-profile", "graph")
    with pytest.raises(SystemExit):
        cfg("--trace", "--trace-profile", "graph", "--dev", "--duration-s", "901")
