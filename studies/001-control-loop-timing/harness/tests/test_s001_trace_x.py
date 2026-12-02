"""Tests for s001-trace-x, the exploratory root wrapper around trace-cmd (EVIDENCE.md, section 6).

Not part of the frozen protocol: it records system-wide scheduler, timer, timer-migration,
workqueue and interrupt events, so that a stall of the loop thread can be attributed to what
ran on its CPU. The real trace-cmd is replaced by a fake that logs its arguments; nothing here
needs root.
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "s001-trace-x"

EVENTS = [
    "sched:sched_switch", "sched:sched_waking", "sched:sched_wakeup", "sched:sched_migrate_task",
    "workqueue:workqueue_queue_work", "workqueue:workqueue_activate_work",
    "workqueue:workqueue_execute_start", "workqueue:workqueue_execute_end",
    "timer:timer_start", "timer:timer_expire_entry", "timer:timer_expire_exit",
    "timer:hrtimer_expire_entry", "timer:hrtimer_expire_exit", "timer:tick_stop",
    "timer:timer_base_idle", "timer_migration:*",
    "irq:irq_handler_entry", "irq:irq_handler_exit", "irq:softirq_entry", "irq:softirq_exit",
    "irq_vectors:local_timer_entry", "irq_vectors:local_timer_exit",
    "irq_vectors:reschedule_entry", "irq_vectors:reschedule_exit",
    "irq_vectors:call_function_entry", "irq_vectors:call_function_exit",
    "irq_vectors:call_function_single_entry", "irq_vectors:call_function_single_exit",
    "power:cpu_idle",
]


@pytest.fixture
def wrapper(tmp_path):
    log = tmp_path / "args.log"
    buf = tmp_path / "buffer_size_kb"
    buf.write_text("1408\n")
    fake = tmp_path / "trace-cmd"
    # like the real trace-cmd with -b, the fake leaves the buffer enlarged
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {log}\necho 8192 > {buf}\nexit ${{FAKE_EXIT:-0}}\n')
    fake.chmod(0o755)
    out = tmp_path / "out"
    out.mkdir()
    text = SCRIPT.read_text()
    for const, value in (("TRACE_CMD", fake), ("OUT_DIR", out), ("BUFFER_FILE", buf)):
        assert f"readonly {const}=" in text
        text = text.replace(f'readonly {const}=', f'readonly {const}="{value}" #', 1)
    script = tmp_path / "s001-trace-x"
    script.write_text(text)
    script.chmod(0o755)

    def run(*args, env=None):
        return subprocess.run([str(script), *map(str, args)], capture_output=True, text=True,
                              env={**os.environ, **(env or {})})
    run.log, run.out, run.buf = log, out, buf
    return run


def test_record_traces_every_cpu_without_filters(wrapper):
    result = wrapper("record", "dev-e03a-r1", os.getpid(), 300)

    assert result.returncode == 0, result.stderr
    args = wrapper.log.read_text().splitlines()
    assert args[:3] == ["record", "-C", "mono"]
    assert ("-o", str(wrapper.out / "dev-e03a-r1.dat")) in list(zip(args, args[1:]))
    events = [b for a, b in zip(args, args[1:]) if a == "-e"]
    assert events == EVENTS
    assert "-f" not in args  # system-wide: nothing filtered to the loop thread
    assert args[-2:] == ["/usr/bin/sleep", "300"]


def test_the_buffer_is_enlarged_while_recording_and_restored_after(wrapper):
    assert wrapper("record", "run", os.getpid(), 10).returncode == 0

    args = wrapper.log.read_text().splitlines()
    assert ("-b", "8192") in list(zip(args, args[1:]))
    assert wrapper.buf.read_text().strip() == "1408"


def test_the_buffer_is_restored_and_the_failure_reported_when_recording_fails(wrapper):
    result = wrapper("record", "run", os.getpid(), 10, env={"FAKE_EXIT": "3"})

    assert result.returncode == 3
    assert wrapper.buf.read_text().strip() == "1408"


@pytest.mark.parametrize("name", ["../etc/passwd", "a/b", "", "-o", "x" * 65, "run;id"])
def test_names_that_could_escape_the_output_directory_are_refused(wrapper, name):
    assert wrapper("record", name, os.getpid(), 10).returncode != 0
    assert not wrapper.log.exists()


@pytest.mark.parametrize("tid", ["0", "-1", "12x", "1 || 1==1", "999999999"])
def test_thread_ids_that_are_not_a_live_thread_are_refused(wrapper, tid):
    assert wrapper("record", "run", tid, 10).returncode != 0
    assert not wrapper.log.exists()


@pytest.mark.parametrize("seconds", ["0", "901", "10s", "-5"])
def test_durations_outside_1_to_900_seconds_are_refused(wrapper, seconds):
    assert wrapper("record", "run", os.getpid(), seconds).returncode != 0
    assert not wrapper.log.exists()


def test_an_existing_trace_is_never_overwritten(wrapper):
    (wrapper.out / "run.dat").write_text("earlier")

    assert wrapper("record", "run", os.getpid(), 10).returncode != 0
    assert (wrapper.out / "run.dat").read_text() == "earlier"


def test_unknown_subcommands_are_refused(wrapper):
    assert wrapper("start").returncode != 0
    assert wrapper("record").returncode != 0


def test_version_reports_the_installed_script_hash(wrapper):
    result = wrapper("version")

    assert result.returncode == 0
    assert result.stdout.startswith("s001-trace-x sha256=")
