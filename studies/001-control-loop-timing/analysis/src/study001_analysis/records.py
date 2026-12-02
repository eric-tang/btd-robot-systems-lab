"""Readers for the timing probe's output files. The format is specified in
ros/timing_probe_hardware/FORMAT.md and must match ProbeRecord in probe_record.hpp."""
from pathlib import Path

import numpy as np

MAGIC = b"S001PRB1"
VERSION = 1
HEADER_SIZE = 16

RECORD_DTYPE = np.dtype([
    ("seq", "<u8"),
    ("read_enter_ns", "<i8"),
    ("read_exit_ns", "<i8"),
    ("write_enter_ns", "<i8"),
    ("write_exit_ns", "<i8"),
    ("cpu", "<i4"),
    ("flags", "<u4"),
])
assert RECORD_DTYPE.itemsize == 48

FLAG_COMMAND_BUSY = 1 << 0
FLAG_STATE_BUSY = 1 << 1
FLAG_NO_READ = 1 << 2  # write() without a read() in the same cycle; read fields are -1


def load_probe_records(path):
    """Load probe-records.bin as a structured array (one row per control cycle)."""
    data = Path(path).read_bytes()
    if data[:8] != MAGIC:
        raise ValueError(f"{path}: bad magic {data[:8]!r}, expected {MAGIC!r}")
    version = int.from_bytes(data[8:12], "little")
    record_size = int.from_bytes(data[12:16], "little")
    if version != VERSION:
        raise ValueError(f"{path}: unsupported format version {version}")
    if record_size != RECORD_DTYPE.itemsize:
        raise ValueError(f"{path}: record size {record_size}, expected {RECORD_DTYPE.itemsize}")
    body = len(data) - HEADER_SIZE
    if body % record_size:
        raise ValueError(f"{path}: truncated record at end ({body % record_size} stray bytes)")
    return np.frombuffer(data, dtype=RECORD_DTYPE, offset=HEADER_SIZE)


def load_probe_info(path):
    """Load probe-info.txt (key=value lines) as a dict of strings."""
    out = {}
    for line in Path(path).read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key] = value
    return out


def check_probe_run(info, n_records):
    """Reasons a probe run cannot be analysed; an empty list means it is usable.

    Refuses runs whose info file is not final, whose records did not all reach the file,
    whose file disagrees with the info file, or whose writer could have competed with the loop.
    Dropped records (full ring) are allowed but must be reported; they show as gaps in seq.
    """
    problems = []
    if info.get("status") != "final":
        problems.append(f"status is {info.get('status')!r}, expected 'final'")
    if int(info.get("records_lost_io", "0")) > 0:
        problems.append(f"{info['records_lost_io']} records lost to write errors")
    if int(info.get("records_written", "-1")) != n_records:
        problems.append(f"file has {n_records} records, info says {info.get('records_written')}")
    if info.get("writer_policy") not in ("SCHED_IDLE", "SCHED_BATCH"):
        problems.append(f"writer_policy is {info.get('writer_policy')!r}; it may compete with the loop")
    return problems
