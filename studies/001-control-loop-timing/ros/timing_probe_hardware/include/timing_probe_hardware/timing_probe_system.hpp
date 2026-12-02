#ifndef TIMING_PROBE_HARDWARE__TIMING_PROBE_SYSTEM_HPP_
#define TIMING_PROBE_HARDWARE__TIMING_PROBE_SYSTEM_HPP_

#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#include "hardware_interface/system_interface.hpp"
#include "timing_probe_hardware/probe_record.hpp"
#include "timing_probe_hardware/record_file.hpp"
#include "timing_probe_hardware/spsc_ring.hpp"

namespace timing_probe_hardware
{
// Study 001 timing probe (view V1). Behaves like mock hardware (state follows
// command), and records steady-clock timestamps at read/write entry and exit plus the CPU
// number, through a preallocated ring drained by a SCHED_IDLE writer thread.
//
// Hardware parameters (URDF <param>):
//   output_dir     directory for probe-records.bin and probe-info.txt; empty = no recording.
//                  An existing probe-records.bin is never overwritten (configure fails).
//   delay_us       busy-wait injected in the chosen stage, whole microseconds (default 0)
//   delay_stage    "read" (default) or "write"
//   ring_capacity  records buffered between loop and writer (default 131072, ~131 s at 1 kHz)
class TimingProbeSystem : public hardware_interface::SystemInterface
{
public:
  ~TimingProbeSystem() override;

  CallbackReturn on_init(const hardware_interface::HardwareComponentInterfaceParams & params) override;
  CallbackReturn on_configure(const rclcpp_lifecycle::State & previous_state) override;
  CallbackReturn on_activate(const rclcpp_lifecycle::State & previous_state) override;
  CallbackReturn on_deactivate(const rclcpp_lifecycle::State & previous_state) override;
  CallbackReturn on_cleanup(const rclcpp_lifecycle::State & previous_state) override;
  CallbackReturn on_shutdown(const rclcpp_lifecycle::State & previous_state) override;
  CallbackReturn on_error(const rclcpp_lifecycle::State & previous_state) override;

  hardware_interface::return_type read(const rclcpp::Time & time, const rclcpp::Duration & period) override;
  hardware_interface::return_type write(const rclcpp::Time & time, const rclcpp::Duration & period) override;

private:
  void start_writer();
  void request_writer_stop();  // safe from any thread, never blocks
  void stop_writer();          // joins; never call from the loop thread
  void writer_loop();
  void drain();
  void write_info(bool final);

  // configuration
  std::string output_dir_;
  int64_t delay_ns_ = 0;
  bool delay_in_read_ = true;
  size_t ring_capacity_ = 131072;

  // interface handles, resolved once in on_configure: (command, state) pairs to mirror
  std::vector<std::pair<hardware_interface::CommandInterface::SharedPtr,
    hardware_interface::StateInterface::SharedPtr>> mirrors_;

  // real-time side
  std::unique_ptr<SpscRing<ProbeRecord>> ring_;
  ProbeRecord current_{};
  bool read_seen_ = false;
  uint64_t seq_ = 0;
  bool recording_ = false;
  std::atomic<uint64_t> dropped_{0};

  // loop-thread identity, captured once from inside read()
  std::atomic<bool> identity_ready_{false};
  long loop_tid_ = 0;
  long loop_timer_slack_ns_ = -1;
  int loop_policy_ = -1;
  int loop_priority_ = -1;
  int loop_nice_ = 0;
  int loop_first_cpu_ = -1;

  // writer side
  std::unique_ptr<RecordFile> file_;
  std::vector<ProbeRecord> batch_;
  std::thread writer_;
  std::mutex writer_mutex_;
  std::condition_variable writer_cv_;
  bool writer_stop_ = false;           // guarded by writer_mutex_
  std::atomic<int> writer_policy_{-1};
  std::atomic<uint64_t> written_{0};
  std::atomic<uint64_t> lost_io_{0};
  bool write_failed_ = false;          // writer side only
  bool interim_info_written_ = false;  // writer side only
};
}  // namespace timing_probe_hardware

#endif  // TIMING_PROBE_HARDWARE__TIMING_PROBE_SYSTEM_HPP_
