"""Kernel trace parsing and joining (protocol.md §1, §4: view V2). Inputs are synthetic."""
import numpy as np

from study001_analysis.trace import (EXIT, join_cycles, parse_trace_report,
                                     wake_idle_states)

TID = 4242


def line(comm_pid, cpu, t_ns, event, rest):
    return f"  {comm_pid:>20s} [{cpu:03d}] {t_ns // 10**9}.{t_ns % 10**9:09d}: {event + ':':22s}{rest}"


def arm(t, soft, slack=50_000, fn="hrtimer_wakeup", cpu=2, pid=TID):
    return line(f"ros2_control_no-{pid}", cpu, t, "hrtimer_start",
                f"hrtimer=0xffff1 function={fn}/0x0 expires={soft + slack} softexpires={soft} mode=REL")


def wake(t, cpu=2, target=2, from_pid=0):
    comm = "<idle>-0" if from_pid == 0 else f"other-{from_pid}"
    return line(comm, cpu, t, "sched_wakeup", f"ros2_control_no:{TID} [120] CPU:{target:03d}")


def switch_in(t, cpu=2):
    return line("<idle>-0", cpu, t, "sched_switch",
                f"swapper/{cpu}:0 [120] R ==> ros2_control_no:{TID} [120]")


def idle(t, state, cpu=2):
    return line("<idle>-0", cpu, t, "cpu_idle", f"state={state} cpu_id={cpu}")


def test_parses_only_the_loop_threads_sleep_timers():
    lines = [arm(100, 1_000_000), arm(200, 5_000_000, slack=0, fn="dl_task_timer"),
             arm(300, 7_000_000, pid=999)]

    tr = parse_trace_report(lines, TID)

    assert tr.sleep_arm.tolist() == [100]
    assert tr.sleep_soft.tolist() == [1_000_000]
    assert tr.sleep_expires.tolist() == [1_050_000]


def test_parses_wakeups_switch_ins_and_idle_with_nanosecond_times():
    t = 4296_662_734_509
    lines = [idle(t - 10_000, 1), idle(t - 3_000, EXIT), wake(t, cpu=2, target=5),
             switch_in(t + 2_763, cpu=5),
             line("other-77", 3, t, "sched_wakeup", "worker:77 [120] CPU:003")]

    tr = parse_trace_report(lines, TID)

    assert tr.wake_t.tolist() == [t]
    assert tr.wake_cpu.tolist() == [2] and tr.wake_target.tolist() == [5]
    assert tr.wake_from_idle.tolist() == [True]
    assert tr.run_t.tolist() == [t + 2_763] and tr.run_cpu.tolist() == [5]
    assert tr.idle_t.tolist() == [t - 10_000, t - 3_000]
    assert tr.idle_state.tolist() == [1, EXIT]


def test_ignores_lines_that_are_not_events():
    lines = ["cpus=14", "", "CPU 3 is empty", arm(100, 1_000_000)]

    assert parse_trace_report(lines, TID).sleep_arm.size == 1


def test_join_links_each_sleep_to_its_own_wakeup_run_and_probe_read():
    T = 1_000_000
    lines = []
    for k in range(3):
        a = k * T + 900_000
        lines += [arm(a, a + 100_000), wake(a + 150_000), switch_in(a + 152_000)]
    tr = parse_trace_report(lines, TID)
    read_enter = np.array([k * T + 900_000 + 155_000 for k in range(3)], dtype=np.int64)

    j = join_cycles(tr, read_enter)

    assert np.all(j.wake - j.soft == 50_000)
    assert np.all(j.run - j.wake == 2_000)
    assert np.all(j.read_enter - j.run == 3_000)


def test_join_never_borrows_an_event_from_the_next_cycle():
    # Second sleep's wakeup is missing from the trace: it must stay unknown, not take the third's.
    T = 1_000_000
    lines = [arm(0, 100_000), wake(150_000), switch_in(152_000),
             arm(T, T + 100_000),
             arm(2 * T, 2 * T + 100_000), wake(2 * T + 150_000), switch_in(2 * T + 152_000)]
    tr = parse_trace_report(lines, TID)
    read_enter = np.array([155_000, 2 * T + 155_000], dtype=np.int64)

    j = join_cycles(tr, read_enter)

    assert np.isnan(j.wake[1]) and np.isnan(j.run[1]) and np.isnan(j.read_enter[1])
    assert j.wake[2] == 2 * T + 150_000
    assert j.read_enter[0] == 155_000 and j.read_enter[2] == 2 * T + 155_000


def test_idle_state_is_the_state_the_waking_cpu_last_entered_when_woken_from_idle():
    lines = [idle(1_000, 3, cpu=2), idle(9_000, EXIT, cpu=2), wake(10_000, cpu=2),
             idle(20_000, 1, cpu=4), idle(25_000, EXIT, cpu=4), wake(30_000, cpu=4, from_pid=77)]
    tr = parse_trace_report(lines, TID)

    states = wake_idle_states(tr)

    assert states.tolist() == [3, -1]  # second wakeup came from a running task, not idle


def test_idle_state_unknown_when_no_idle_entry_was_traced_on_that_cpu():
    tr = parse_trace_report([wake(10_000, cpu=6)], TID)

    assert wake_idle_states(tr).tolist() == [-1]


def test_join_reports_which_switch_in_each_cycle_used():
    lines = [arm(100, 1_000_000), wake(1_050_000), switch_in(1_052_000, cpu=2),
             arm(1_100_000, 2_000_000), wake(2_050_000), switch_in(2_051_000, cpu=7)]
    tr = parse_trace_report(lines, TID)
    cyc = join_cycles(tr, read_enter=[1_055_000, 2_054_000])
    assert cyc.run_index.tolist() == [0, 1]
    assert tr.run_cpu[cyc.run_index].tolist() == [2, 7]


def test_join_marks_a_missing_switch_in_with_minus_one():
    lines = [arm(100, 1_000_000), wake(1_050_000), arm(1_100_000, 2_000_000)]
    cyc = join_cycles(parse_trace_report(lines, TID), read_enter=[])
    assert cyc.run_index.tolist() == [-1, -1]
