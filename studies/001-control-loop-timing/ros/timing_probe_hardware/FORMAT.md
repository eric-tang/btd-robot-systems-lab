# Timing probe output format (version 1)

Written by `timing_probe_hardware/TimingProbeSystem` into `output_dir`. Read by `analysis/src/study001_analysis/records.py`. Both sides are tested against this document. Change the version number for any layout change.

## `probe-records.bin`
Little-endian. A 16-byte header, then one 48-byte record per control cycle with no padding.

Header:

| Offset | Size | Field |
|---|---|---|
| 0 | 8 | magic `S001PRB1` (ASCII) |
| 8 | 4 | format version, uint32 = 1 |
| 12 | 4 | record size, uint32 = 48 |

Record:

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | uint64 | `seq` | count of `write()` calls since configure, from 0; continues across deactivate/activate |
| 8 | int64 | `read_enter_ns` | steady clock (CLOCK_MONOTONIC) at `read()` entry; -1 if bit 2 is set |
| 16 | int64 | `read_exit_ns` | at `read()` exit, after any injected read delay; -1 if bit 2 is set |
| 24 | int64 | `write_enter_ns` | at `write()` entry |
| 32 | int64 | `write_exit_ns` | at `write()` exit, after any injected write delay |
| 40 | int32 | `cpu` | CPU number at `read()` entry (`sched_getcpu`), or at `write()` entry if bit 2 is set |
| 44 | uint32 | `flags` | bit 0: command read skipped because the handle was busy; bit 1: state write skipped because the handle was busy; bit 2: `write()` ran without a `read()` in the same cycle (read fields are -1) |

Records are written from a preallocated ring by a writer thread running `SCHED_IDLE` (fallback `SCHED_BATCH`, nice 19), which drains every 500 ms. A full ring drops the record instead of blocking the loop; drops are counted (`records_dropped`) and appear as gaps in `seq`. If a file write fails, the writer stops appending and counts every later record in `records_lost_io`; the file may then end in a partial record.

The file is created exclusively: if `probe-records.bin` already exists in `output_dir`, configuration fails rather than overwrite an earlier run.

## `probe-info.txt`
`key=value` lines. It is replaced atomically (written to a temporary file, then renamed). It is written once as soon as the loop thread is known (`status=running`), so a kernel trace can filter by `loop_tid`. It is written again at deactivation, cleanup or shutdown (`status=final`, or `status=error` after a write failure). On disk-full the old file is kept rather than replaced by a partial one.

| Key | Meaning |
|---|---|
| `format_version` | 1 |
| `status` | `running`, `final`, or `error` (a record file write failed) |
| `pid` | process ID of `ros2_control_node` |
| `loop_tid` | thread ID of the control loop (captured inside the first `read()`) |
| `loop_policy`, `loop_priority`, `loop_nice` | scheduling policy, priority and nice value of that thread, as the thread itself sees them |
| `loop_timer_slack_ns` | that thread's timer slack (`prctl(PR_GET_TIMERSLACK)`) |
| `loop_first_cpu` | CPU of the first cycle |
| `writer_policy` | scheduling policy of the probe's writer thread (`SCHED_IDLE` expected) |
| `rw_rate` | read/write rate ros2_control uses for this component (must equal the update rate) |
| `delay_us`, `delay_stage` | injected busy-wait and the stage it runs in |
| `ring_capacity` | records the ring can hold |
| `records_written`, `records_dropped`, `records_lost_io` | totals at the time of writing: in the file, dropped because the ring was full, lost to write errors |

The analysis refuses a run unless `status=final`, `records_lost_io=0`, `records_written` equals the records in the file, and `writer_policy` is `SCHED_IDLE` or `SCHED_BATCH` (`records.check_probe_run`).
