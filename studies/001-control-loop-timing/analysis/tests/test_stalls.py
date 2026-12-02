"""Exploratory stall attribution (EVIDENCE.md, section 6). Inputs are synthetic trace lines."""
from study001_analysis.stalls import attribute, parse_line

LOOP = 500

# One stall on CPU 7: a timer armed on CPU 3 for a delayed work item expires on CPU 7 (the
# migrator), the work runs in a kworker on CPU 7, the loop wakes during it and runs only after
# the work item ends. CPU 3 stops its tick; CPU 7 never does.
TRACE = """\
  kworker/3:1-30    [003]   99.000000: timer_start:          timer=0xffff0020 function=delayed_work_timer_fn expires=100 [timeout=1000] bucket_expiry=100 cpu=3 idx=0 flags=
  <idle>-0     [003]   99.100000: tick_stop:            success=1 dependency=NONE
  <idle>-0     [007]  100.000000: tmigr_handle_remote_cpu: cpu=3 parent=0xffff9 wakeup=100000 parent_evt_expiry=0
  <idle>-0     [007]  100.000010: timer_expire_entry:   timer=0xffff0020 function=delayed_work_timer_fn now=100 baseclk=100
  <idle>-0     [007]  100.000020: workqueue_queue_work: work struct=0xffff0000 function=vmstat_shepherd workqueue=events req_cpu=14 cpu=7
  <idle>-0     [007]  100.000030: timer_expire_exit:    timer=0xffff0020
  <idle>-0     [007]  100.000040: sched_switch:         swapper/7:0 [120] R ==> kworker/7:2:77 [120]
  kworker/7:2-77    [007]  100.000050: workqueue_execute_start: work struct 0xffff0000: function vmstat_shepherd
  kworker/7:2-77    [007]  100.000500: sched_wakeup:         ros2_control_no:500 [49] CPU:007
  kworker/7:2-77    [007]  100.004100: workqueue_execute_end: work struct 0xffff0000: function vmstat_shepherd
  kworker/7:2-77    [007]  100.004110: sched_switch:         kworker/7:2:77 [120] R ==> ros2_control_no:500 [49]
  ros2_control_no-500   [007]  100.004120: sched_switch:         ros2_control_no:500 [49] S ==> swapper/7:0 [120]
  <idle>-0     [007]  100.005000: sched_wakeup:         ros2_control_no:500 [49] CPU:007
  <idle>-0     [007]  100.005010: sched_switch:         swapper/7:0 [120] R ==> ros2_control_no:500 [49]
"""


def test_trace_lines_are_split_into_task_cpu_time_event_and_fields():
    e = parse_line("  ros2 control-500   [007]  100.004120: sched_switch:  a:1 [49] S ==> b:2 [120]")
    assert (e.comm, e.pid, e.cpu, e.ts, e.event) == ("ros2 control", 500, 7, 100.00412, "sched_switch")
    assert e.rest == "a:1 [49] S ==> b:2 [120]"
    assert parse_line("CPU 0 is empty") is None


def test_a_long_wait_is_attributed_to_the_work_item_running_on_the_loop_cpu():
    r = attribute(TRACE.splitlines(), LOOP, threshold_us=500)
    assert r["wakeups"] == 2
    (s,) = r["stalls"]
    assert s["cpu"] == 7 and round(s["wait_us"]) == 3610
    assert s["running_at_wakeup"] == "kworker/7:2"
    assert s["work_at_wakeup"] == "vmstat_shepherd"
    assert s["work_queued_on_cpu"] == 7 and s["work_req_cpu"] == 14
    assert s["queued_from_timer"] == "delayed_work_timer_fn"
    assert s["timer_armed_on_cpu"] == 3
    assert s["switch_after_work_end_us"] == 10.0  # the loop ran right after the item ended
    assert s["dl_server_timer_before"] is False


def test_tick_stops_and_remote_expiries_are_counted_per_cpu():
    r = attribute(TRACE.splitlines(), LOOP, threshold_us=500)
    assert r["tick_stops"] == {3: 1}
    assert r["remote_expiries"] == {7: 1}
    assert r["loop_cpus"] == {7: 2}


def test_a_deadline_server_timer_on_the_loop_cpu_before_a_stall_is_flagged():
    extra = "  <idle>-0     [007]  100.000045: hrtimer_expire_entry: hrtimer=0xffffaa function=dl_task_timer now=1\n"
    lines = TRACE.splitlines()
    lines.insert(7, extra.rstrip("\n"))
    (s,) = attribute(lines, LOOP, threshold_us=500)["stalls"]
    assert s["dl_server_timer_before"] is True


def test_where_the_loop_wakes_is_recorded_when_its_last_cpu_is_busy():
    # default-policy case (X6): the loop last ran on CPU 2, a kworker is running there at the
    # wakeup, and the wakeup targets CPU 5.
    lines = """\
  ros2_control_no-500   [002]  10.000000: sched_switch:         ros2_control_no:500 [120] S ==> kworker/2:0:40 [120]
  kworker/2:0-40    [002]  10.000100: workqueue_execute_start: work struct 0xffff1000: function lru_add_drain_per_cpu
  <idle>-0     [005]  10.000900: sched_wakeup:         ros2_control_no:500 [120] CPU:005
  <idle>-0     [005]  10.000910: sched_switch:         swapper/5:0 [120] R ==> ros2_control_no:500 [120]
""".splitlines()
    r = attribute(lines, LOOP, threshold_us=500)
    assert r["wakeups_last_cpu_busy"] == {"same_cpu": 0, "other_cpu": 1}


def test_only_real_tick_stops_and_expiries_for_other_cpus_are_counted():
    lines = TRACE.splitlines() + [
        "  <idle>-0     [004]  100.100000: tick_stop:            success=0 dependency=SCHED",
        "  <idle>-0     [004]  100.100010: tmigr_handle_remote_cpu: cpu=4 parent=0xffff9 wakeup=1",
    ]
    r = attribute(lines, LOOP, threshold_us=500)
    assert r["tick_stops"] == {3: 1} and r["remote_expiries"] == {7: 1}


def test_an_idle_last_cpu_is_not_counted_as_busy():
    assert attribute(TRACE.splitlines(), LOOP)["wakeups_last_cpu_busy"] == {"same_cpu": 0, "other_cpu": 0}


def test_a_switch_in_without_a_new_wakeup_is_not_a_second_stall():
    lines = TRACE.splitlines() + [   # preempted while running, back 2 ms later: not a wakeup
        "  ros2_control_no-500   [007]  100.006000: sched_switch:  ros2_control_no:500 [49] R ==> migration/7:9 [0]",
        "  migration/7-9    [007]  100.008000: sched_switch:  migration/7:9 [0] S ==> ros2_control_no:500 [49]",
    ]
    assert len(attribute(lines, LOOP, threshold_us=500)["stalls"]) == 1


STALL_NOT_FROM_TIMER = """\
  <idle>-0     [007]  50.000000: timer_expire_entry:   timer=0xffff0020 function=delayed_work_timer_fn now=1 baseclk=1
  <idle>-0     [007]  50.000010: timer_expire_exit:    timer=0xffff0020
  <idle>-0     [007]  50.000020: workqueue_queue_work: work struct=0xffff0000 function=flush_fn workqueue=events req_cpu=7 cpu=7
  <idle>-0     [007]  50.000030: hrtimer_expire_entry: hrtimer=0xffffaa function=dl_task_timer now=1
  <idle>-0     [007]  51.500000: sched_switch:         swapper/7:0 [120] R ==> kworker/7:2:77 [120]
  kworker/7:2-77    [007]  51.500010: workqueue_execute_start: work struct 0xffff0000: function flush_fn
  kworker/7:2-77    [007]  51.500100: workqueue_execute_end: work struct 0xffff0000: function flush_fn
  kworker/7:2-77    [007]  51.500200: workqueue_execute_start: work struct 0xffff0000: function flush_fn
  kworker/7:2-77    [007]  51.500300: sched_wakeup:         ros2_control_no:500 [49] CPU:007
  kworker/7:2-77    [007]  51.503000: sched_switch:         kworker/7:2:77 [120] R ==> ros2_control_no:500 [49]
"""


def test_work_queued_outside_a_timer_callback_is_not_blamed_on_the_timer():
    (s,) = attribute(STALL_NOT_FROM_TIMER.splitlines(), LOOP)["stalls"]
    assert s["work_at_wakeup"] == "flush_fn"
    assert s["queued_from_timer"] is None and s["timer_armed_on_cpu"] is None


def test_preemption_mid_work_is_not_reported_as_running_after_the_item_ended():
    (s,) = attribute(STALL_NOT_FROM_TIMER.splitlines(), LOOP)["stalls"]
    assert s["switch_after_work_end_us"] is None  # the item that ended did so before the wakeup


def test_a_deadline_server_timer_long_before_the_wakeup_is_not_flagged():
    (s,) = attribute(STALL_NOT_FROM_TIMER.splitlines(), LOOP)["stalls"]
    assert s["dl_server_timer_before"] is False  # 1.5 s earlier


def test_hrtimer_functions_printed_with_an_offset_suffix_are_recognised():
    # the real report prints e.g. "function=hrtimer_wakeup/0x0"
    lines = STALL_NOT_FROM_TIMER.splitlines()
    lines.insert(8, "  kworker/7:2-77    [007]  51.500250: hrtimer_expire_entry: hrtimer=0xffffab now=1 function=dl_task_timer/0x0")
    (s,) = attribute(lines, LOOP)["stalls"]
    assert s["dl_server_timer_before"] is True
