# Study 001 — Evidence behind the explanations

RESULTS.md reports what was measured. This file holds the evidence for *why*: the public source code the explanations rest on, and the exploratory runs that tested them. It is condensed from the study's lab notebook, which stays private; nothing here is new.

Labels as in RESULTS.md: **[P]** public source, **[X]** exploratory development run (not a formal result), **[H]** working explanation, not verified.

**Contents**
1. [Why the idle real-time loop stalls](#1-why-the-idle-real-time-loop-stalls-p-x): kernel, i915 and DRM source, and the traced chain
2. [The 2-second, 524 µs preemption](#2-the-2-second-524-µs-preemption-p-x): the e1000e watchdog
3. [ros2_control's loop and built-in statistics](#3-ros2_controls-loop-and-built-in-statistics-p)
4. [What the idle-state record means](#4-what-the-idle-state-record-means-p)
5. [How the loop sleeps](#5-how-the-loop-sleeps-measured-during-bringup), which shaped the protocol's definitions
6. [Exploratory runs](#6-exploratory-runs-x)

## Sources
Every excerpt is copied verbatim from the tagged source, with file and line numbers at that tag (`…` marks lines left out). Kernel tag: `Ubuntu-7.0.0-44.44` (launchpad `~ubuntu-kernel/ubuntu/+source/linux/+git/resolute`). The test machine runs its noble HWE build, `7.0.0-44.44~24.04.1`. Where marked, upstream v7.0 (git.kernel.org) is byte-identical. ros2_control tag `4.50.0` (installed `4.50.0-1noble.20261105`); libstatistics_collector tag `1.7.4` (installed 1.7.4).

## 1. Why the idle real-time loop stalls [P], [X]
The chain, step by step: the display driver polls its ports from work that names no CPU (A1, A2); idle CPUs hand such timers to the one CPU that stays awake, the loop's (A3, A4); a poll that finds the GPU suspended resumes it and reloads display firmware with preemption disabled (A5, A6); a woken `SCHED_FIFO` thread neither moves nor preempts until `preempt_enable()` (A7, A8). A9 is the timer-slack fact behind H1b.

**A1. The display driver polls connectors every 10 s from delayed work that names no CPU.**
`drivers/gpu/drm/drm_probe_helper.c`:
```c
266  #define DRM_OUTPUT_POLL_PERIOD (10*HZ)
284  	schedule_delayed_work(&dev->mode_config.output_poll_work, delay);
756  static void output_poll_execute(struct work_struct *work)
851  		schedule_delayed_work(delayed_work, DRM_OUTPUT_POLL_PERIOD);
```
`include/linux/workqueue.h` (upstream v7.0):
```c
680  static inline bool queue_delayed_work(struct workqueue_struct *wq,
681  				      struct delayed_work *dwork,
682  				      unsigned long delay)
683  {
684  	return queue_delayed_work_on(WORK_CPU_UNBOUND, wq, dwork, delay);
685  }
…
821  static inline bool schedule_delayed_work(struct delayed_work *dwork,
822  					 unsigned long delay)
823  {
824  	return queue_delayed_work(system_percpu_wq, dwork, delay);
825  }
```

**A2. Such work gets an unpinned timer and then runs on whichever CPU that timer fires on.**
`kernel/workqueue.c`:
```c
2511 void delayed_work_timer_fn(struct timer_list *t)
2512 {
2513 	struct delayed_work *dwork = timer_container_of(dwork, t, timer);
2514
2515 	/* should have been called from irqsafe timer with irq already off */
2516 	__queue_work(dwork->cpu, dwork->wq, &dwork->work);
2517 }
…
2554 		if (likely(cpu == WORK_CPU_UNBOUND))
2555 			add_timer_global(timer);
…
2293 	if (req_cpu == WORK_CPU_UNBOUND) {
2294 		if (wq->flags & WQ_UNBOUND)
2295 			cpu = wq_select_unbound_cpu(raw_smp_processor_id());
2296 		else
2297 			cpu = raw_smp_processor_id();
2298 	}
```
The trace agrees: `workqueue_queue_work … function=output_poll_execute … req_cpu=8192 cpu=<loop CPU>`. 8192 is `WORK_CPU_UNBOUND`.

**A3. An awake CPU expires the unpinned timers of idle CPUs.** `kernel/time/timer_migration.c` (design comment):
```
 * When a CPU is awake, it checks in it's own timer tick the group
 * hierarchy up to the point where it is assigned the migrator role or if
 * no CPU is active, it also checks the groups where no migrator is set
 * (TMIGR_NONE).
 *
 * If it finds expired timers in one of the group queues it pulls them over
 * from the idle CPU and runs the timer function.
```

**A4. The loop's CPU never stops its tick, because the loop sleeps less than one tick (1 ms at HZ=1000).**
`drivers/cpuidle/governors/menu.c` (identical upstream):
```c
364 	/*
365 	 * Don't stop the tick if the selected state is a polling one or if the
366 	 * expected idle duration is shorter than the tick period length.
367 	 */
368 	if (((drv->states[idx].flags & CPUIDLE_FLAG_POLLING) ||
369 	     predicted_ns < TICK_NSEC) && !tick_nohz_tick_stopped()) {
370 		*stop_tick = false;
```
Measured (exploratory, section 6): zero successful `tick_stop` on the loop's CPU while it ran there, and 80 % of all remote expiries landed on it.

**A5. A connector check on a suspended GPU resumes it, and resume reloads the display microcontroller (DMC) firmware.**
`drivers/gpu/drm/i915/display/intel_hdmi.c`:
```c
2556 static enum drm_connector_status
2557 intel_hdmi_detect(struct drm_connector *_connector, bool force)
…
2575 	wakeref = intel_display_power_get(display, POWER_DOMAIN_GMBUS);
```
`drivers/gpu/drm/i915/i915_driver.c`:
```c
1644 static int intel_runtime_resume(struct device *kdev)
…
1672 	intel_display_power_resume(display);
```
`drivers/gpu/drm/i915/display/intel_display_power.c`:
```c
2304 void intel_display_power_resume(struct intel_display *display)
…
2308 	if (DISPLAY_VER(display) >= 11) {
2309 		bxt_disable_dc9(display);
2310 		icl_display_core_init(display, true);
…
1717 	if (resume)
1718 		intel_dmc_load_program(display);
```
The function-graph trace shows this exact chain inside every heavy `output_poll_execute`, with `rpm_resume → pci_pm_runtime_resume` between `intel_display_power_get` and `intel_runtime_resume`.

**A6. The firmware is written with preemption disabled, once per DMC id.**
`drivers/gpu/drm/i915/display/intel_dmc.c` (the function is identical upstream, at the same lines 658–677):
```c
658 static void dmc_load_program(struct intel_display *display, enum intel_dmc_id dmc_id)
659 {
660 	struct intel_dmc *dmc = display_to_dmc(display);
661 	int i;
662
663 	disable_all_event_handlers(display, dmc_id);
664
665 	preempt_disable();
666
667 	for (i = 0; i < dmc->dmc_info[dmc_id].dmc_fw_size; i++) {
668 		intel_de_write_fw(display,
669 				  DMC_PROGRAM(dmc->dmc_info[dmc_id].start_mmioaddr, i),
670 				  dmc->dmc_info[dmc_id].payload[i]);
671 	}
672
673 	preempt_enable();
674
675 	dmc_load_mmio(display, dmc_id);
676 }
…
918 void intel_dmc_load_program(struct intel_display *display)
…
930 	for_each_dmc_id(dmc_id) {
931 		dmc_load_program(display, dmc_id);
```
Measured per resume (function graph, inflated by tracing): 5 calls of about 4.0, 1.85, 2.05, 0.44 and 0.44 ms. Un-graphed waits: about 3.1, 1.0 and 1.0 ms.

**A7. A woken FIFO thread stays on its CPU unless the running task is itself RT.** `kernel/sched/rt.c`:
```c
1499 select_task_rq_rt(struct task_struct *p, int cpu, int flags)
…
1516 	 * If the current task on @p's runqueue is an RT task, then
1517 	 * try to see if we can wake this RT task up on another
1518 	 * runqueue. Otherwise simply start this RT task
1519 	 * on its current runqueue.
…
1541 	test = curr &&
1542 	       unlikely(rt_task(donor)) &&
1543 	       (curr->nr_cpus_allowed < 2 || donor->prio <= p->prio);
1544
1545 	if (test || !rt_task_fits_capacity(p, cpu)) {
1546 		int target = find_lowest_rq(p);
```
The capacity test cannot help either: `cpu_capacity` is 1024 on every CPU of the test machine.

**A8. The preemption request is immediate, but it waits for `preempt_enable()`.** `kernel/sched/rt.c`:
```c
1620 static void wakeup_preempt_rt(struct rq *rq, struct task_struct *p, int flags)
…
1631 	if (p->prio < donor->prio) {
1632 		resched_curr(rq);
```
Measured: the loop was switched in from within the `dmc_load_program` frame, at the moment preemption was re-enabled (`analysis/exploratory/graphstack.py`).

**A9. Real-time threads have no timer slack (H1b).** `kernel/sched/syscalls.c`:
```c
257 	/* rt-policy tasks do not have a timerslack */
258 	if (rt_or_dl_task_policy(p)) {
259 		p->timer_slack_ns = 0;
```
`kernel/time/hrtimer.c`: a sleep may expire anywhere up to the slack after its target.
```c
2176 	hrtimer_set_expires_range_ns(&t.timer, rqtp, current->timer_slack_ns);
```
Measured: default-policy timer slack 50,000 ns in every run; median wakeup latency 52.4 µs (E01) vs 2.1 µs (E03a).

**The traced chain [X].** One call-graph run (`dev-e03a-r1-20261128T101659`, 300 s, E03a conditions) recorded 27 waits above 500 µs, in 9 episodes. In all 27:
- At each wakeup, the kworker on the loop's CPU was inside `output_poll_execute → drm_helper_probe_detect_ctx → intel_hdmi_detect → intel_display_power_get → … → rpm_resume → pci_pm_runtime_resume → intel_runtime_resume → intel_display_power_resume → icl_display_core_init → intel_dmc_load_program → dmc_load_program`.
- The loop's timer interrupt fired inside `dmc_load_program`, and the loop was switched in from within that same frame, i.e. at its `preempt_enable()`. Stacks from `analysis/exploratory/graphstack.py`.

**Structure of a heavy poll.**
- Each of the 10 heavy polls in this run woke the GPU from runtime suspend: `intel_runtime_resume` took about 24 ms, out of about 41 ms for the whole poll. The light polls (about 15 µs) did not.
- Each resume ran five non-trivial DMC loads, lasting about 4.0, 1.85, 2.05, 0.44 and 0.44 ms under function-graph tracing, which inflates every traced write.
- The first three match the three waits of every stall episode. The un-graphed exploratory runs measured about 3.1, 1.0 and 1.0 ms, which is the better estimate of their real length. The two 0.44 ms loads delay the loop too, but stay under the 500 µs threshold.
- Placement: 9 of the 10 heavy polls ran on the loop's CPU (here the loop also sat on CPUs 6 and 7 for part of the run).

**What is now established on this machine (exploratory, development data):**
1. With the desktop logged out, the i915 GPU runtime-suspends and the driver polls connectors every 10–13 s.
2. A poll that finds the GPU suspended resumes it, which reloads the display microcontroller firmware with preemption disabled for up to about 3 ms at a time.
3. The poll's timer is expired by the one CPU that keeps its tick (the loop's), so the poll runs there.

## 2. The 2-second, 524 µs preemption [P], [X]
The formal observation and its limits are in RESULTS.md. Exploratory system-wide traces (`dev-e01-r1`, `dev-e03a-r1`) name one work item with that signature, `e1000_watchdog_task`: 150 runs in 300 s, median 524 µs, every 1.98 s. In the formal runs the attribution rests on the matching signature (duration, period, kworker), not on a workqueue event in the same trace.

**Source** (`drivers/net/ethernet/intel/e1000e/netdev.c` @ Ubuntu-7.0.0-44.44):
```c
5216 static void e1000_watchdog(struct timer_list *t)
…
5222 	schedule_work(&adapter->watchdog_task);
…
5227 static void e1000_watchdog_task(struct work_struct *work)
…
5460 		mod_timer(&adapter->watchdog_timer,
5461 			  round_jiffies(jiffies + 2 * HZ));
```
Test machine, read over SSH: the wired port `enp0s31f6` uses `e1000e` and its link is **down** (no cable; the machine uses Wi-Fi via iwlwifi). The watchdog checks the link every 2 s regardless.

**Why only the default policy suffers** [H], partly verified:
- At default policy, the kworker and the loop share the fair class, and the woken kworker is allowed to run first. The loop stays runnable on that CPU until the work item ends, about 524 µs. Not verified in the source: the EEVDF eligibility details that make the kworker win.
- At FIFO, the loop has priority over the kworker. The exploratory run confirms that it doesn't wait (above).
- The loop is only exposed when it is on that CPU while the work runs. That is common with a long busy-wait (E04 500 µs, E00) and rare when the loop sleeps 99 % of the time (E01). Why O1 r1 and r2 show it while E01 does not is unexplained.

## 3. ros2_control's loop and built-in statistics [P]
`controller_manager/src/ros2_control_node.cpp` @ 4.50.0:
```cpp
36   int const kSchedPriority = 50;
…
83     cm->get_logger(), "Spawning %s RT thread with scheduler priority: %d", cm->get_name(),
…
123      if (!realtime_tools::configure_sched_fifo(thread_priority))
…
151        auto const current_time = cm->get_trigger_clock()->now();
152        auto const measured_period = current_time - state.previous_time;
…
156        cm->read(cm->get_trigger_clock()->now(), measured_period);
157        cm->update(cm->get_trigger_clock()->now(), measured_period);
158        cm->write(cm->get_trigger_clock()->now(), measured_period);
```
The log says "RT thread" (line 83) *before* the FIFO attempt (line 123), which can fail.

`controller_manager/src/sleeping_policies.cpp` @ 4.50.0, overrun handling (late cycles are skipped in whole periods, never caught up):
```cpp
70    state.next_iteration_time += state.period;
71    const auto time_now = std::chrono::steady_clock::now();
72    if (config.manage_overruns && state.next_iteration_time < time_now)
…
80      const int overrun_count = static_cast<int>(std::ceil(time_diff / cm_period));
…
86      state.next_iteration_time += (overrun_count * state.period);
87    }
88    std::this_thread::sleep_until(state.next_iteration_time);
```
`controller_manager/src/controller_manager_parameters.yaml` @ 4.50.0: `update_rate` `default_value: 100` (lines 2–4).

`controller_manager/src/controller_manager.cpp` @ 4.50.0:
```cpp
684    periodicity_stats_.reset();            // in init; the only reset of this member
…
3293 void ControllerManager::read(const rclcpp::Time & time, const rclcpp::Duration & period)
3294 {
3295   periodicity_stats_.add_measurement(1.0 / period.seconds());
…
4815   const double periodicity_error = std::abs(cm_stats.average - get_update_rate());
…
4819   if (
4820     periodicity_error >
4821       params_->diagnostics.threshold.controller_manager.periodicity.mean_error.error ||
4822     cm_stats.standard_deviation >
4823       params_->diagnostics.threshold.controller_manager.periodicity.standard_deviation.error)
```
`libstatistics_collector` @ 1.7.4, `src/libstatistics_collector/moving_average_statistics/moving_average.cpp`. This is a running mean over all samples since the last reset, with no window:
```cpp
81  void MovingAverageStatistics::AddMeasurement(const double item)
…
85    if (!std::isnan(item)) {
86      count_++;
87      const double previous_average = average_;
88      average_ = previous_average + (item - previous_average) / count_;
```
`hardware_interface/src/hardware_component.cpp` @ 4.50.0: the hardware component's read-cycle periodicity, the `OneJoint.stats/read_cycle/periodicity` in the V3 snapshot, is the same mean of per-cycle rates:
```cpp
397       if (last_read_cycle_time_.get_clock_type() != RCL_CLOCK_UNINITIALIZED)
398       {
399         read_statistics_.periodicity->add_measurement(
400           1.0 / (time - last_read_cycle_time_).seconds());
401       }
```
`controller_manager_parameters.yaml` lines 87–117: the controller manager's periodicity `mean_error` and `standard_deviation` thresholds default to warn 5.0 and error 10.0 (Hz).

## 4. What the idle-state record means [P]
`drivers/cpuidle/cpuidle.c`. The event is emitted *before* entering, with the requested index:
```c
245 	/* Take note of the planned idle state. */
246 	sched_idle_set_state(target_state);
247
248 	trace_cpu_idle(index, dev->cpu);
```
`drivers/idle/intel_idle.c`: Meteor Lake states are MWAIT hints, with table latencies, and no `auto_demotion_disable_flags`:
```c
958  static struct cpuidle_state mtl_l_cstates[] __initdata = {
…
968  		.name = "C6",
969  		.desc = "MWAIT 0x20",
…
971  		.exit_latency = 140,
972  		.target_residency = 420,
…
1561 static const struct idle_cpu idle_cpu_mtl_l __initconst = {
1562 	.state_table = mtl_l_cstates,
1563 };
```
`kernel/time/hrtimer.c`. A timer runs once its soft expiry has passed, whenever the CPU's timer interrupt runs:
```c
1851 			if (basenow < hrtimer_get_softexpires(timer))
1852 				break;
```

## 5. How the loop sleeps (measured during bringup)
Measured during bringup, before any formal data. Under `strace -f --seccomp-bpf` (launch as child, so no sudo needed), the loop thread made ~1,000 calls per second of:
```
clock_nanosleep(CLOCK_REALTIME, 0, {tv_sec=0, tv_nsec=~914000}, …)
```
- The controller manager computes an absolute target on `steady_clock` and calls `std::this_thread::sleep_until`.
- The C++ library converts that into a *relative* sleep of (target − now), issued as a relative `clock_nanosleep` on `CLOCK_REALTIME` (glibc's `nanosleep` path).
- **The kernel never sees the absolute target.** It sees "sleep 914 µs".
- Consequences for the protocol (amended in protocol.md §1, before any data):
  - The kernel timer's expiry is the target plus the small gap between the library reading the clock and the kernel arming the timer, plus any delay if the thread is preempted in between.
  - The ~914 µs value under `strace` is not a measurement; `strace` adds its own per-call cost.

## 6. Exploratory runs [X]
Development runs on 2026-11-28, revision `3c4f130`, after the formal session and only to explain it. Same preconditions as the formal session. The system-wide traces have a larger overhead than the formal trace, so they serve attribution only and are never compared with formal latencies. The raw traces stay private, like the formal captures.

| Claim | Run | Value |
|---|---|---|
| Loop's CPU keeps its tick, handles most remote expiries | dev-e03a-r1-20261128T085831; dev-e03a-r2-20261128T091535 | 0 tick stops on the loop's CPU while the loop was there (r2: CPU 7's 1,972 all before the loop arrived); remote expiries 1,643 of 2,058 (80 %), 1,787 of 2,187 (82 %) |
| Waits occur inside the connector poll | same two runs | 12 and 18 waits > 500 µs, all during `output_poll_execute` |
| Default-policy wakeup leaves a busy CPU | dev-e01-r1-20261128T090706 | last CPU busy at 335 wakeups; woke elsewhere 335 times |
| FIFO wakeup stays on a busy CPU | the two dev-e03a runs | last CPU busy at 427 + 592 = 1,019 wakeups; woke there every time |
| Under load, polls rarely hit the loop's CPU | dev-e03b-r1-20261128T092407 | 19 remote expiries in total; 8 heavy polls on CPUs 11, 0, 1, never the loop's; no waits |
| Waits end at `preempt_enable()` in `dmc_load_program` | dev-e03a-r1-20261128T101659 (graph) | 27 of 27 waits |
| e1000e watchdog: 150 runs in 300 s, median 524 µs | dev-e01-r1, dev-e03a-r1 | section 2 |

None of these says what happened in the formal runs. There, the work item is not recorded; the link rests on the matching signature.
