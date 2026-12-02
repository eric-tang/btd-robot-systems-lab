"""Tests for s001-trace, the root wrapper around trace-cmd (protocol.md §4, V2).

The real trace-cmd is replaced by a fake that logs its arguments; nothing here needs root.
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "s001-trace"


@pytest.fixture
def wrapper(tmp_path):
    log = tmp_path / "args.log"
    fake = tmp_path / "trace-cmd"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {log}\n')
    fake.chmod(0o755)
    out = tmp_path / "out"
    out.mkdir()
    text = SCRIPT.read_text()
    for const, value in (("TRACE_CMD", fake), ("OUT_DIR", out)):
        text = text.replace(f'readonly {const}=', f'readonly {const}="{value}" #', 1)
    script = tmp_path / "s001-trace"
    script.write_text(text)
    script.chmod(0o755)

    def run(*args):
        return subprocess.run([str(script), *map(str, args)], capture_output=True, text=True)
    run.log, run.out = log, out
    return run


def test_record_traces_the_protocol_events_filtered_to_the_loop_thread(wrapper):
    tid = os.getpid()
    result = wrapper("record", "e01-r1", tid, 600)

    assert result.returncode == 0, result.stderr
    args = wrapper.log.read_text().splitlines()
    assert args[:4] == ["record", "-C", "mono", "-o"]
    assert args[4] == str(wrapper.out / "e01-r1.dat")
    pairs = list(zip(args, args[1:]))
    assert ("-e", "sched:sched_switch") in pairs and ("-f", f"prev_pid=={tid} || next_pid=={tid}") in pairs
    assert ("-e", "sched:sched_wakeup") in pairs and ("-f", f"pid=={tid}") in pairs
    assert ("-e", "timer:hrtimer_start") in pairs and ("-f", f"common_pid=={tid}") in pairs
    assert ("-e", "power:cpu_idle") in pairs
    assert args[-2:] == ["/usr/bin/sleep", "600"]


@pytest.mark.parametrize("name", ["../etc/passwd", "a/b", "", "-o", "x" * 65, "run;id"])
def test_names_that_could_escape_the_output_directory_are_refused(wrapper, name):
    result = wrapper("record", name, os.getpid(), 10)

    assert result.returncode != 0
    assert not wrapper.log.exists()


@pytest.mark.parametrize("tid", ["0", "-1", "12x", "1 || 1==1", "999999999"])
def test_thread_ids_that_are_not_a_live_thread_are_refused(wrapper, tid):
    assert wrapper("record", "run", tid, 10).returncode != 0
    assert not wrapper.log.exists()


@pytest.mark.parametrize("seconds", ["0", "1801", "10s", "-5"])
def test_durations_outside_1_to_1800_seconds_are_refused(wrapper, seconds):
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
    assert "sha256=" in result.stdout
