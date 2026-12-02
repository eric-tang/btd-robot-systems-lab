"""Tests for s001-trace-g, the exploratory function-graph wrapper (EVIDENCE.md, section 1).

It records a function-graph trace of DRM's connector polling work (output_poll_execute) and,
system-wide, the scheduler events that show when the loop thread waits. The real trace-cmd is
replaced by a fake that logs its arguments; nothing here needs root.
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "s001-trace-g"


@pytest.fixture
def wrapper(tmp_path):
    log = tmp_path / "args.log"
    buf = tmp_path / "buffer_size_kb"
    buf.write_text("1408\n")
    fake = tmp_path / "trace-cmd"
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {log}\necho 8192 > {buf}\nexit ${{FAKE_EXIT:-0}}\n')
    fake.chmod(0o755)
    out = tmp_path / "out"
    out.mkdir()
    text = SCRIPT.read_text()
    for const, value in (("TRACE_CMD", fake), ("OUT_DIR", out), ("BUFFER_FILE", buf)):
        assert f"readonly {const}=" in text
        text = text.replace(f'readonly {const}=', f'readonly {const}="{value}" #', 1)
    script = tmp_path / "s001-trace-g"
    script.write_text(text)
    script.chmod(0o755)

    def run(*args, env=None):
        return subprocess.run([str(script), *map(str, args)], capture_output=True, text=True,
                              env={**os.environ, **(env or {})})
    run.log, run.out, run.buf = log, out, buf
    return run


def test_record_graphs_only_the_connector_polling_work_and_keeps_scheduler_events(wrapper):
    result = wrapper("record", "dev-g-e03a-r1", os.getpid(), 300)

    assert result.returncode == 0, result.stderr
    args = wrapper.log.read_text().splitlines()
    pairs = list(zip(args, args[1:]))
    assert args[:3] == ["record", "-C", "mono"]
    assert ("-p", "function_graph") in pairs
    assert ("-g", "output_poll_execute") in pairs
    assert [b for a, b in pairs if a == "-e"] == [
        "sched:sched_switch", "sched:sched_wakeup",
        "workqueue:workqueue_execute_start", "workqueue:workqueue_execute_end",
        "irq:irq_handler_entry", "irq:irq_handler_exit"]
    assert ("-o", str(wrapper.out / "dev-g-e03a-r1.dat")) in pairs
    assert args[-2:] == ["/usr/bin/sleep", "300"]


def test_the_buffer_is_enlarged_while_recording_and_restored_after_even_on_failure(wrapper):
    assert wrapper("record", "a", os.getpid(), 10).returncode == 0
    args = wrapper.log.read_text().splitlines()
    assert ("-b", "16384") in list(zip(args, args[1:]))
    assert wrapper.buf.read_text().strip() == "1408"
    assert wrapper("record", "b", os.getpid(), 10, env={"FAKE_EXIT": "3"}).returncode == 3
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


def test_unknown_subcommands_are_refused_and_version_reports_the_hash(wrapper):
    assert wrapper("start").returncode != 0
    result = wrapper("version")
    assert result.returncode == 0 and result.stdout.startswith("s001-trace-g sha256=")
