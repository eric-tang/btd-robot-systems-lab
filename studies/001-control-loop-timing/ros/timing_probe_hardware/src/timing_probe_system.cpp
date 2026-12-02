#include "timing_probe_hardware/timing_probe_system.hpp"

#include <pthread.h>
#include <sched.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <unistd.h>

#include <charconv>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <system_error>

#include "pluginlib/class_list_macros.hpp"
#include "rclcpp/logging.hpp"

namespace timing_probe_hardware
{
namespace
{
using CallbackReturn = rclcpp_lifecycle::node_interfaces::LifecycleNodeInterface::CallbackReturn;

constexpr auto kDrainInterval = std::chrono::milliseconds(500);

inline int64_t now_ns()
{
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
           std::chrono::steady_clock::now().time_since_epoch())
    .count();
}

// Busy-wait so the injected delay does not itself depend on the scheduler (protocol §4).
inline void spin_until(int64_t deadline_ns)
{
  while (now_ns() < deadline_ns) {
  }
}

const char * policy_name(int policy)
{
  switch (policy & ~SCHED_RESET_ON_FORK) {
    case SCHED_OTHER: return "SCHED_OTHER";
    case SCHED_FIFO: return "SCHED_FIFO";
    case SCHED_RR: return "SCHED_RR";
    case SCHED_BATCH: return "SCHED_BATCH";
    case SCHED_IDLE: return "SCHED_IDLE";
    default: return "unknown";
  }
}

std::string param_or(
  const std::unordered_map<std::string, std::string> & params, const std::string & key,
  const std::string & fallback)
{
  const auto it = params.find(key);
  return it == params.end() ? fallback : it->second;
}

// Whole-string integer parse: "900us" or "0.5" are errors, not 900 or 0.
long parse_long(const std::string & key, const std::string & text)
{
  long value = 0;
  const auto * end = text.data() + text.size();
  const auto [ptr, ec] = std::from_chars(text.data(), end, value);
  if (ec != std::errc() || ptr != end) {
    throw std::invalid_argument(key + " must be an integer, got '" + text + "'");
  }
  return value;
}
}  // namespace

TimingProbeSystem::~TimingProbeSystem()
{
  try {
    stop_writer();
  } catch (...) {
    // A destructor must not throw; the info file keeps its last good contents.
  }
}

CallbackReturn TimingProbeSystem::on_init(
  const hardware_interface::HardwareComponentInterfaceParams & params)
{
  if (SystemInterface::on_init(params) != CallbackReturn::SUCCESS) {
    return CallbackReturn::ERROR;
  }
  if (info_.is_async) {
    RCLCPP_ERROR(get_logger(),
      "is_async is not supported: read()/write() would run off the control-loop thread");
    return CallbackReturn::ERROR;
  }
  const auto & hw = info_.hardware_parameters;
  try {
    output_dir_ = param_or(hw, "output_dir", "");
    const long delay_us = parse_long("delay_us", param_or(hw, "delay_us", "0"));
    const std::string stage = param_or(hw, "delay_stage", "read");
    const long capacity = parse_long("ring_capacity", param_or(hw, "ring_capacity", "131072"));
    if (delay_us < 0 || capacity <= 0 || (stage != "read" && stage != "write")) {
      throw std::invalid_argument("delay_us >= 0, ring_capacity > 0, delay_stage read|write");
    }
    delay_ns_ = static_cast<int64_t>(delay_us) * 1000;
    delay_in_read_ = (stage == "read");
    ring_capacity_ = static_cast<size_t>(capacity);
  } catch (const std::exception & e) {
    RCLCPP_ERROR(get_logger(), "Invalid timing probe parameter: %s", e.what());
    return CallbackReturn::ERROR;
  }
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_configure(const rclcpp_lifecycle::State &)
{
  stop_writer();  // in case an error transition left one running
  mirrors_.clear();
  for (const auto & joint : info_.joints) {
    for (const auto & ci : joint.command_interfaces) {
      const std::string name = joint.name + "/" + ci.name;
      if (has_state(name)) {
        mirrors_.emplace_back(get_command_interface_handle(name), get_state_interface_handle(name));
      }
    }
  }
  ring_ = std::make_unique<SpscRing<ProbeRecord>>(ring_capacity_);
  batch_.resize(4096);
  seq_ = 0;
  read_seen_ = false;
  dropped_ = 0;
  written_ = 0;
  lost_io_ = 0;
  write_failed_ = false;
  file_.reset();
  recording_ = !output_dir_.empty();
  if (recording_) {
    std::error_code ec;
    std::filesystem::create_directories(output_dir_, ec);
    if (ec) {
      RCLCPP_ERROR(get_logger(), "Cannot create %s: %s", output_dir_.c_str(), ec.message().c_str());
      return CallbackReturn::ERROR;
    }
    file_ = std::make_unique<RecordFile>(output_dir_ + "/probe-records.bin");
    if (!file_->ok()) {
      RCLCPP_ERROR(get_logger(),
        "Cannot create %s/probe-records.bin (it must not exist yet)", output_dir_.c_str());
      file_.reset();
      return CallbackReturn::ERROR;
    }
  }
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_activate(const rclcpp_lifecycle::State &)
{
  if (recording_) {
    start_writer();
  }
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_deactivate(const rclcpp_lifecycle::State &)
{
  stop_writer();
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_cleanup(const rclcpp_lifecycle::State &)
{
  stop_writer();
  file_.reset();
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_shutdown(const rclcpp_lifecycle::State &)
{
  stop_writer();
  file_.reset();
  return CallbackReturn::SUCCESS;
}

CallbackReturn TimingProbeSystem::on_error(const rclcpp_lifecycle::State &)
{
  // May be called on the loop thread: only signal here; on_configure or the destructor joins.
  request_writer_stop();
  return CallbackReturn::SUCCESS;
}

hardware_interface::return_type TimingProbeSystem::read(
  const rclcpp::Time &, const rclcpp::Duration &)
{
  const int64_t enter = now_ns();
  current_ = ProbeRecord{};
  current_.seq = seq_;
  current_.read_enter_ns = enter;
  current_.cpu = sched_getcpu();

  if (!identity_ready_.load(std::memory_order_relaxed)) {
    loop_tid_ = static_cast<long>(::gettid());
    loop_timer_slack_ns_ = static_cast<long>(prctl(PR_GET_TIMERSLACK, 0, 0, 0, 0));
    loop_policy_ = sched_getscheduler(0);
    sched_param sp{};
    sched_getparam(0, &sp);
    loop_priority_ = sp.sched_priority;
    loop_nice_ = getpriority(PRIO_PROCESS, 0);
    loop_first_cpu_ = current_.cpu;
    identity_ready_.store(true, std::memory_order_release);
  }

  if (delay_in_read_ && delay_ns_ > 0) {
    spin_until(enter + delay_ns_);
  }

  for (const auto & [cmd, state] : mirrors_) {
    double value = 0.0;
    if (!get_command(cmd, value, false)) {
      current_.flags |= kFlagCommandBusy;
      continue;
    }
    if (std::isfinite(value) && !set_state(state, value, false)) {
      current_.flags |= kFlagStateBusy;
    }
  }
  current_.read_exit_ns = now_ns();
  read_seen_ = true;
  return hardware_interface::return_type::OK;
}

hardware_interface::return_type TimingProbeSystem::write(
  const rclcpp::Time &, const rclcpp::Duration &)
{
  const int64_t enter = now_ns();
  if (!read_seen_) {
    // No read() in this cycle: do not pair this write with an earlier cycle's read.
    current_ = ProbeRecord{};
    current_.seq = seq_;
    current_.read_enter_ns = -1;
    current_.read_exit_ns = -1;
    current_.cpu = sched_getcpu();
    current_.flags = kFlagNoRead;
  }
  current_.write_enter_ns = enter;
  if (!delay_in_read_ && delay_ns_ > 0) {
    spin_until(enter + delay_ns_);
  }
  current_.write_exit_ns = now_ns();
  if (recording_ && !ring_->try_push(current_)) {
    dropped_.fetch_add(1, std::memory_order_relaxed);
  }
  read_seen_ = false;
  ++seq_;
  return hardware_interface::return_type::OK;
}

void TimingProbeSystem::start_writer()
{
  stop_writer();  // never two writers; joins one left behind by an error transition
  {
    std::lock_guard<std::mutex> lock(writer_mutex_);
    writer_stop_ = false;
  }
  interim_info_written_ = false;
  writer_ = std::thread([this]() { writer_loop(); });
}

void TimingProbeSystem::request_writer_stop()
{
  {
    std::lock_guard<std::mutex> lock(writer_mutex_);
    writer_stop_ = true;
  }
  writer_cv_.notify_all();
}

void TimingProbeSystem::stop_writer()
{
  if (!writer_.joinable()) {
    return;
  }
  request_writer_stop();
  writer_.join();
  drain();
  write_info(true);
}

void TimingProbeSystem::writer_loop()
{
  try {
    // Never compete with the loop. SCHED_IDLE runs only when a CPU has nothing else to do and
    // is allowed without privileges; fall back to SCHED_BATCH at the lowest nice level.
    sched_param sp{};
    sp.sched_priority = 0;
    if (pthread_setschedparam(pthread_self(), SCHED_IDLE, &sp) != 0) {
      pthread_setschedparam(pthread_self(), SCHED_BATCH, &sp);
      setpriority(PRIO_PROCESS, static_cast<id_t>(::gettid()), 19);
    }
    writer_policy_ = sched_getscheduler(0);

    std::unique_lock<std::mutex> lock(writer_mutex_);
    while (!writer_stop_) {
      lock.unlock();
      drain();
      if (!interim_info_written_ && identity_ready_.load(std::memory_order_acquire)) {
        write_info(false);  // early, so a trace can filter by the loop thread ID during the run
        interim_info_written_ = true;
      }
      lock.lock();
      writer_cv_.wait_for(lock, kDrainInterval, [this]() { return writer_stop_; });
    }
  } catch (const std::exception & e) {
    // An exception escaping a std::thread would terminate the system under test.
    write_failed_ = true;
    RCLCPP_ERROR(get_logger(), "Timing probe writer stopped: %s", e.what());
  }
}

void TimingProbeSystem::drain()
{
  if (!ring_ || !file_) {
    return;
  }
  while (true) {
    size_t n = 0;
    while (n < batch_.size() && ring_->try_pop(batch_[n])) {
      ++n;
    }
    if (n == 0) {
      return;
    }
    if (write_failed_ || !file_->append(batch_.data(), n) || !file_->flush()) {
      // Sticky: after a failed write the file may hold a partial record; stop appending and
      // count everything from here on as lost, so nothing is reported as written that is not.
      write_failed_ = true;
      lost_io_.fetch_add(n, std::memory_order_relaxed);
      continue;
    }
    written_.fetch_add(n, std::memory_order_relaxed);
  }
}

void TimingProbeSystem::write_info(bool final)
{
  if (output_dir_.empty()) {
    return;
  }
  const std::string path = output_dir_ + "/probe-info.txt";
  const std::string tmp = path + ".tmp";
  std::ofstream out(tmp);
  out << "format_version=" << RecordFile::kVersion << "\n"
      << "status=" << (write_failed_ ? "error" : (final ? "final" : "running")) << "\n"
      << "pid=" << ::getpid() << "\n";
  if (identity_ready_.load(std::memory_order_acquire)) {
    out << "loop_tid=" << loop_tid_ << "\n"
        << "loop_policy=" << policy_name(loop_policy_) << "\n"
        << "loop_priority=" << loop_priority_ << "\n"
        << "loop_nice=" << loop_nice_ << "\n"
        << "loop_timer_slack_ns=" << loop_timer_slack_ns_ << "\n"
        << "loop_first_cpu=" << loop_first_cpu_ << "\n";
  }
  out << "writer_policy=" << policy_name(writer_policy_.load()) << "\n"
      << "rw_rate=" << info_.rw_rate << "\n"
      << "delay_us=" << delay_ns_ / 1000 << "\n"
      << "delay_stage=" << (delay_in_read_ ? "read" : "write") << "\n"
      << "ring_capacity=" << (ring_ ? ring_->capacity() : 0) << "\n"
      << "records_written=" << written_.load() << "\n"
      << "records_dropped=" << dropped_.load() << "\n"
      << "records_lost_io=" << lost_io_.load() << "\n";
  out.close();
  std::error_code ec;
  if (!out) {
    std::filesystem::remove(tmp, ec);  // keep the last good info file
    return;
  }
  std::filesystem::rename(tmp, path, ec);  // atomic replace; readers never see a partial file
}
}  // namespace timing_probe_hardware

PLUGINLIB_EXPORT_CLASS(timing_probe_hardware::TimingProbeSystem, hardware_interface::SystemInterface)
