"""A synthetic run directory with known answers (protocol.md §2, instrument check "E00 synthetic").

Not a measurement: every timestamp is constructed. The generator returns the ground truth, so
tests can require the analysis to reproduce it exactly.

Construction (period T = 1 ms, measured window [T0, T1)):
- Grid points r = R0 + n*T for n = -100 .. N-1; n < 0 lie in the warmup (before T0).
- Releases n = 500 and n = 1001 are dropped: no sleep and no cycle on them.
- Each cycle: the sleep's softexpires is r exactly (conversion gap 0); wakeup w = r + wl,
  switch-in s = w + sd, read entry = s + 3 µs, read 1 µs, update 5 µs, write 1 µs.
  wl = 200 µs after a deep idle state (C6) on every 10th cycle, else 50 µs after C1E.
  sd = 30 µs on every 100th cycle, else 2 µs.
- Cycle n = 1000 reads for 1.2 ms, so it completes after its deadline (one miss).
- Every 50th cycle runs on CPU 12 (low-power E-core), the rest on CPU 2 (P-core).
- The probe record of cycle n = 1499 is lost (a gap in seq): its kernel events exist, but its
  read entry does not, so that cycle must stay unknown, never guessed.
- Cycle n = 1700 is a write without a read (FLAG_NO_READ, read fields -1): no V1 start, and no
  join to the kernel's cycle.
- 50 cooldown cycles follow the window (the node runs until it is stopped); the trace starts
  5 cycles before the window.
"""
import gzip
import json
import struct

import numpy as np

T = 1_000_000
TID = 4242
T0 = 10_000_000_000
R0 = T0 + 250_000
N = 2000
DROPPED = (500, 1001)
LATE = 1000
LOST_RECORD = 1499  # its successor runs on another CPU, so a migration spans the gap
NO_READ = 1700
COOLDOWN = 50
IDLE_NAMES = ["POLL", "C1E", "C6", "C10"]
DTYPE = np.dtype([("seq", "<u8"), ("read_enter_ns", "<i8"), ("read_exit_ns", "<i8"),
                  ("write_enter_ns", "<i8"), ("write_exit_ns", "<i8"), ("cpu", "<i4"), ("flags", "<u4")])


def _line(comm_pid, cpu, t, event, rest):
    return f"  {comm_pid:>20s} [{cpu:03d}] {t // 10**9}.{t % 10**9:09d}: {event + ':':22s}{rest}"


def make_run(root, name="syn-e01-r1"):
    d = root / name
    d.mkdir(parents=True)
    ns = np.array([n for n in range(-100, N + COOLDOWN) if n not in DROPPED])
    r = R0 + ns * T
    k = np.arange(ns.size)
    deep = ns % 10 == 0
    wl = np.where(deep, 200_000, 50_000)
    sd = np.where(ns % 100 == 0, 30_000, 2_000)
    cpu = np.where(ns % 50 == 0, 12, 2)
    w = r + wl
    s = w + sd
    re = s + 3_000
    rx = re + np.where(ns == LATE, 1_200_000, 1_000)
    we = rx + 5_000
    wx = we + 1_000
    arm = np.concatenate([[r[0] - 900_000], wx[:-1] + 1_000])

    keep = ns != LOST_RECORD
    rec = np.zeros(keep.sum(), dtype=DTYPE)
    rec["seq"] = k[keep]
    rec["read_enter_ns"], rec["read_exit_ns"] = re[keep], rx[keep]
    rec["write_enter_ns"], rec["write_exit_ns"] = we[keep], wx[keep]
    rec["cpu"] = cpu[keep]
    nr = ns[keep] == NO_READ
    rec["read_enter_ns"][nr] = -1
    rec["read_exit_ns"][nr] = -1
    rec["flags"][nr] = 4
    (d / "probe-records.bin").write_bytes(b"S001PRB1" + struct.pack("<II", 1, 48) + rec.tobytes())
    (d / "probe-info.txt").write_text(
        f"format_version=1\nstatus=final\nloop_tid={TID}\nloop_policy=SCHED_OTHER\nloop_priority=0\n"
        f"loop_timer_slack_ns=50000\nwriter_policy=SCHED_IDLE\nrecords_written={rec.size}\n"
        f"records_dropped=1\nrecords_lost_io=0\n")

    t1 = R0 + N * T
    lines = []
    for i in np.flatnonzero((r >= T0 - 5 * T) & (r < R0 + N * T)):  # the trace starts a little before the window
        c = int(cpu[i])
        state = 2 if deep[i] else 1
        lines += [
            (int(arm[i]), _line(f"ros2_control_no-{TID}", c, int(arm[i]), "hrtimer_start",
                                f"hrtimer=0xffff1 function=hrtimer_wakeup/0x0 expires={r[i] + 50_000} "
                                f"softexpires={r[i]} mode=REL")),
            (int(w[i]) - 100_000, _line("<idle>-0", c, int(w[i]) - 100_000, "cpu_idle", f"state={state} cpu_id={c}")),
            (int(w[i]), _line("<idle>-0", c, int(w[i]), "sched_wakeup", f"ros2_control_no:{TID} [120] CPU:{c:03d}")),
            (int(w[i]) + 1, _line("<idle>-0", c, int(w[i]) + 1, "cpu_idle", f"state=4294967295 cpu_id={c}")),
            (int(s[i]), _line("<idle>-0", c, int(s[i]), "sched_switch",
                              f"swapper/{c}:0 [120] R ==> ros2_control_no:{TID} [120]")),
        ]
    lines.sort()
    with gzip.open(d / "trace-report.txt.gz", "wt") as f:
        f.write("cpus=14\n" + "\n".join(text for _, text in lines) + "\n")

    real0 = 1_795_000_000_000_000_000
    run = {"run_id": name, "config": {"case": "e01", "repeat": 1, "policy": "default", "load": False,
                                      "delay_us": 0, "trace": True},
           "status": "complete", "loop_tid": TID,
           "measure_start_mono_ns": T0, "measure_end_mono_ns": t1,
           "measure_start_real_ns": real0, "measure_end_real_ns": real0 + (t1 - T0),
           "timers_fired_in_window": []}
    (d / "run.json").write_text(json.dumps(run))
    (d / "launch.log").write_text(
        "[ros2_control_node-2] [WARN] [1.2] [controller_manager]: Could not enable FIFO RT scheduling "
        "policy: with error number <1>(Operation not permitted).\n")
    manifest = {"cpu_topology": {"core_types": {"cpu_core": [0, 1, 2, 3], "cpu_atom": list(range(4, 14))},
                                 "max_freq_khz": {"2100000": [12, 13], "3800000": list(range(4, 12)),
                                                  "4900000": [0, 1, 2, 3]}},
                "power": {"idle_states_cpu0": [{"state": i, "name": nm} for i, nm in enumerate(IDLE_NAMES)]}}
    (d / "manifest-start.json").write_text(json.dumps(manifest))
    (d / "v3-stats-end.yaml").write_text(
        "header:\n  stamp:\n    sec: 1\n    nanosec: 2\n  frame_id: ''\nstatistics:\n"
        "- name: OneJoint.stats/read_cycle/periodicity/average\n  value: 1000.01\n"
        "- name: OneJoint.stats/read_cycle/execution_time/max\n  value: 1200.5\n")
    diag = []
    # 4 messages inside the window (largest mean error 3.25 Hz, highest level WARN), one before it
    for j, (level, avg) in enumerate([(0, "1000.5"), (0, "999.0"), (1, "1003.25"), (0, "1000.0")]):
        diag.append({"recv_real_ns": real0 + j * 500_000_000, "stamp_real_ns": real0 + j * 500_000_000,
                     "status": [{"name": "controller_manager: Controller Manager Activity", "level": level,
                                 "message": "m", "values": {"update_rate": "1000", "periodicity.average": avg}},
                                {"name": "controller_manager: Controllers Activity", "level": 2,
                                 "message": "other status", "values": {}}]})
    diag.append({"recv_real_ns": real0 - 1, "stamp_real_ns": real0 - 1,
                 "status": [{"name": "controller_manager: Controller Manager Activity", "level": 2,
                             "message": "warmup", "values": {"update_rate": "1000",
                                                             "periodicity.average": "1500.0"}}]})
    (d / "v3-diagnostics.jsonl").write_text("".join(json.dumps(x) + "\n" for x in diag))

    win = (r >= T0) & (r < t1)
    truth = {"ns": ns[win], "release": r[win], "wakeup_latency": wl[win], "scheduling_delay": sd[win],
             "cpu": cpu[win], "deep": deep[win], "late": ns[win] == LATE, "lost": ns[win] == LOST_RECORD, "no_read": ns[win] == NO_READ,
             "execution": (wx - re)[win], "start": re[win], "completion": wx[win], "t1": t1}
    return d, truth
