"""Reading the probe's files (FORMAT.md). Byte layouts are built from the spec, not from the C++ code."""
import struct

import numpy as np
import pytest

from study001_analysis.records import check_probe_run, load_probe_info, load_probe_records

HEADER = b"S001PRB1" + struct.pack("<II", 1, 48)


def record(seq, re, rx, we, wx, cpu, flags=0):
    return struct.pack("<QqqqqiI", seq, re, rx, we, wx, cpu, flags)


def test_records_load_as_named_fields(tmp_path):
    f = tmp_path / "probe-records.bin"
    f.write_bytes(HEADER + record(0, 100, 400, 450, 460, 3) + record(1, 1100, 1400, 1450, 1460, 12, 2))

    r = load_probe_records(f)

    assert r["seq"].tolist() == [0, 1]
    assert r["read_enter_ns"].tolist() == [100, 1100]
    assert r["write_exit_ns"].tolist() == [460, 1460]
    assert r["cpu"].tolist() == [3, 12]
    assert r["flags"].tolist() == [0, 2]


def test_wrong_magic_is_rejected(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"NOTPROBE" + struct.pack("<II", 1, 48))

    with pytest.raises(ValueError, match="magic"):
        load_probe_records(f)


def test_unknown_version_is_rejected(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"S001PRB1" + struct.pack("<II", 2, 48))

    with pytest.raises(ValueError, match="version"):
        load_probe_records(f)


def test_truncated_trailing_record_is_reported_not_silently_dropped(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(HEADER + record(0, 1, 2, 3, 4, 0) + b"\x00" * 10)

    with pytest.raises(ValueError, match="truncated"):
        load_probe_records(f)


def test_info_file_parses_key_values(tmp_path):
    f = tmp_path / "probe-info.txt"
    f.write_text("format_version=1\nloop_tid=4242\nloop_policy=SCHED_OTHER\nrecords_dropped=0\n")

    info = load_probe_info(f)

    assert info == {"format_version": "1", "loop_tid": "4242", "loop_policy": "SCHED_OTHER",
                    "records_dropped": "0"}


def test_records_empty_file_with_header_gives_zero_records(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(HEADER)

    assert load_probe_records(f).shape == (0,)
    assert load_probe_records(f).dtype.itemsize == 48


def _info(tmp_path, **overrides):
    fields = {"status": "final", "records_written": "100", "records_dropped": "0",
              "records_lost_io": "0", "writer_policy": "SCHED_IDLE"}
    fields.update(overrides)
    f = tmp_path / "probe-info.txt"
    f.write_text("".join(f"{k}={v}\n" for k, v in fields.items()))
    return load_probe_info(f)


def test_complete_run_passes_the_usability_check(tmp_path):
    assert check_probe_run(_info(tmp_path), n_records=100) == []


def test_run_with_lost_records_or_write_error_is_refused(tmp_path):
    problems = check_probe_run(_info(tmp_path, status="error", records_lost_io="7"), n_records=93)
    assert any("status" in p for p in problems)
    assert any("lost" in p for p in problems)


def test_run_still_marked_running_is_refused(tmp_path):
    assert any("status" in p for p in check_probe_run(_info(tmp_path, status="running"), n_records=100))


def test_record_count_that_disagrees_with_info_is_refused(tmp_path):
    assert any("records" in p for p in check_probe_run(_info(tmp_path), n_records=99))


def test_writer_that_could_compete_with_the_loop_is_refused(tmp_path):
    assert any("writer" in p for p in check_probe_run(_info(tmp_path, writer_policy="SCHED_OTHER"),
                                                      n_records=100))
