// The probe loaded as a real plugin through ros2_control's ResourceManager.
#include <gmock/gmock.h>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "hardware_interface/loaned_command_interface.hpp"
#include "hardware_interface/loaned_state_interface.hpp"
#include "hardware_interface/resource_manager.hpp"
#include "hardware_interface/types/lifecycle_state_names.hpp"
#include "lifecycle_msgs/msg/state.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_lifecycle/state.hpp"
#include "timing_probe_hardware/probe_record.hpp"

#include <unistd.h>

namespace fs = std::filesystem;
using timing_probe_hardware::ProbeRecord;

namespace
{
std::string urdf(const std::string & params, const std::string & rc_attrs = "")
{
  return R"(<?xml version="1.0"?>
<robot name="one_joint">
  <link name="base_link"/><link name="link1"/>
  <joint name="joint1" type="revolute">
    <parent link="base_link"/><child link="link1"/><axis xyz="0 0 1"/>
    <limit lower="-3.14" upper="3.14" effort="10" velocity="1"/>
  </joint>
  <ros2_control name="OneJoint" type="system" )" + rc_attrs + R"(>
    <hardware>
      <plugin>timing_probe_hardware/TimingProbeSystem</plugin>)" +
         params + R"(
    </hardware>
    <joint name="joint1">
      <command_interface name="position"/>
      <state_interface name="position"><param name="initial_value">0.0</param></state_interface>
    </joint>
  </ros2_control>
</robot>)";
}

std::string param(const std::string & name, const std::string & value)
{
  return "<param name=\"" + name + "\">" + value + "</param>";
}

class RM : public hardware_interface::ResourceManager
{
public:
  RM(rclcpp::Node::SharedPtr node, const std::string & description)
  : hardware_interface::ResourceManager(
      description, node->get_node_clock_interface(), node->get_node_logging_interface(), false,
      1000)
  {
  }
  void activate()
  {
    rclcpp_lifecycle::State active(
      lifecycle_msgs::msg::State::PRIMARY_STATE_ACTIVE, hardware_interface::lifecycle_state_names::ACTIVE);
    set_component_state("OneJoint", active);
  }
  void deactivate()
  {
    rclcpp_lifecycle::State inactive(
      lifecycle_msgs::msg::State::PRIMARY_STATE_INACTIVE,
      hardware_interface::lifecycle_state_names::INACTIVE);
    set_component_state("OneJoint", inactive);
  }
  bool is_active()
  {
    return get_components_status().at("OneJoint").state.label() ==
           hardware_interface::lifecycle_state_names::ACTIVE;
  }
  void write_only()
  {
    write(rclcpp::Time(0, 0, RCL_STEADY_TIME), rclcpp::Duration(0, 1000000));
  }
  void cycles(int count)
  {
    const rclcpp::Time t(0, 0, RCL_STEADY_TIME);
    const rclcpp::Duration period(0, 1000000);
    for (int i = 0; i < count; ++i) {
      read(t, period);
      write(t, period);
    }
  }
};

std::vector<ProbeRecord> load_records(const fs::path & path)
{
  std::ifstream in(path, std::ios::binary);
  std::vector<char> bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  std::vector<ProbeRecord> out;
  for (size_t off = 16; off + sizeof(ProbeRecord) <= bytes.size(); off += sizeof(ProbeRecord)) {
    ProbeRecord r{};
    std::memcpy(&r, bytes.data() + off, sizeof(r));
    out.push_back(r);
  }
  return out;
}

std::map<std::string, std::string> load_info(const fs::path & path)
{
  std::map<std::string, std::string> kv;
  std::ifstream in(path);
  std::string line;
  while (std::getline(in, line)) {
    const auto eq = line.find('=');
    if (eq != std::string::npos) {
      kv[line.substr(0, eq)] = line.substr(eq + 1);
    }
  }
  return kv;
}
}  // namespace

class TimingProbeSystem : public ::testing::Test
{
protected:
  static void SetUpTestSuite() { rclcpp::init(0, nullptr); }
  static void TearDownTestSuite() { rclcpp::shutdown(); }
  void SetUp() override
  {
    node_ = std::make_shared<rclcpp::Node>("test_timing_probe");
    dir_ = fs::temp_directory_path() / ("probe_test_" + std::to_string(::getpid()));
    fs::remove_all(dir_);
  }
  void TearDown() override { fs::remove_all(dir_); }
  rclcpp::Node::SharedPtr node_;
  fs::path dir_;
};

TEST_F(TimingProbeSystem, StateFollowsCommandLikeMockHardware)
{
  RM rm(node_, urdf(""));
  rm.activate();
  auto cmd = rm.claim_command_interface("joint1/position");
  auto state = rm.claim_state_interface("joint1/position");

  ASSERT_TRUE(cmd.set_value(0.5));
  rm.cycles(1);

  EXPECT_DOUBLE_EQ(state.get_optional().value(), 0.5);
}

TEST_F(TimingProbeSystem, RecordsOneTimestampedRecordPerCycle)
{
  RM rm(node_, urdf(param("output_dir", dir_.string())));
  rm.activate();
  rm.cycles(50);
  rm.deactivate();  // flushes and stops the writer thread

  const auto records = load_records(dir_ / "probe-records.bin");
  ASSERT_EQ(records.size(), 50u);
  for (size_t i = 0; i < records.size(); ++i) {
    const auto & r = records[i];
    EXPECT_EQ(r.seq, i);
    EXPECT_LE(r.read_enter_ns, r.read_exit_ns);
    EXPECT_LE(r.read_exit_ns, r.write_enter_ns);
    EXPECT_LE(r.write_enter_ns, r.write_exit_ns);
    EXPECT_GE(r.cpu, 0);
    if (i > 0) {
      EXPECT_GT(r.read_enter_ns, records[i - 1].write_exit_ns);
    }
  }
}

TEST_F(TimingProbeSystem, InjectedReadDelayAppearsInReadStage)
{
  RM rm(node_, urdf(param("output_dir", dir_.string()) + param("delay_us", "300")));
  rm.activate();
  rm.cycles(20);
  rm.deactivate();

  const auto records = load_records(dir_ / "probe-records.bin");
  ASSERT_EQ(records.size(), 20u);
  for (const auto & r : records) {
    EXPECT_GE(r.read_exit_ns - r.read_enter_ns, 300000);
    EXPECT_LT(r.write_exit_ns - r.write_enter_ns, 300000);  // delay only in the configured stage
  }
}

TEST_F(TimingProbeSystem, InfoFileReportsLoopThreadIdentity)
{
  RM rm(node_, urdf(param("output_dir", dir_.string())));
  rm.activate();
  long loop_tid = 0;
  std::thread loop([&]() {
    loop_tid = static_cast<long>(::gettid());
    rm.cycles(5);
  });
  loop.join();
  rm.deactivate();

  auto info = load_info(dir_ / "probe-info.txt");
  EXPECT_EQ(info["format_version"], "1");
  EXPECT_EQ(info["status"], "final");
  EXPECT_EQ(std::stol(info["loop_tid"]), loop_tid);
  EXPECT_NE(std::stol(info["loop_tid"]), static_cast<long>(::gettid()));
  EXPECT_EQ(info["loop_policy"], "SCHED_OTHER");
  EXPECT_EQ(info["loop_nice"], "0");
  EXPECT_GE(std::stol(info["loop_timer_slack_ns"]), 0);
  EXPECT_EQ(info["writer_policy"], "SCHED_IDLE");
  EXPECT_EQ(info["rw_rate"], "1000");
  EXPECT_EQ(info["records_written"], "5");
  EXPECT_EQ(info["records_dropped"], "0");
  EXPECT_EQ(info["records_lost_io"], "0");
  EXPECT_EQ(info["delay_us"], "0");
}

TEST_F(TimingProbeSystem, RejectsUnknownDelayStage)
{
  RM rm(node_, urdf(param("delay_stage", "update")));

  EXPECT_FALSE(rm.are_components_initialized());
}

TEST_F(TimingProbeSystem, RejectsNumbersWithTrailingCharacters)
{
  RM rm(node_, urdf(param("delay_us", "900us")));

  EXPECT_FALSE(rm.are_components_initialized());
}

TEST_F(TimingProbeSystem, RejectsAsyncComponentBecauseLoopThreadWouldBeWrong)
{
  RM rm(node_, urdf("", "is_async=\"true\""));

  EXPECT_FALSE(rm.are_components_initialized());
}

TEST_F(TimingProbeSystem, WriteWithoutReadIsFlaggedNotPairedWithStaleRead)
{
  RM rm(node_, urdf(param("output_dir", dir_.string())));
  rm.activate();
  rm.cycles(1);
  rm.write_only();
  rm.deactivate();

  const auto records = load_records(dir_ / "probe-records.bin");
  ASSERT_EQ(records.size(), 2u);
  EXPECT_EQ(records[0].flags & timing_probe_hardware::kFlagNoRead, 0u);
  EXPECT_NE(records[1].flags & timing_probe_hardware::kFlagNoRead, 0u);
  EXPECT_EQ(records[1].read_enter_ns, -1);
  EXPECT_EQ(records[1].read_exit_ns, -1);
}

TEST_F(TimingProbeSystem, DroppedRecordsAreCountedSoNothingIsSilentlyLost)
{
  RM rm(node_, urdf(param("output_dir", dir_.string()) + param("ring_capacity", "1")));
  rm.activate();
  rm.cycles(2000);
  rm.deactivate();

  const auto records = load_records(dir_ / "probe-records.bin");
  auto info = load_info(dir_ / "probe-info.txt");
  const auto dropped = std::stoul(info["records_dropped"]);
  EXPECT_GT(dropped, 0u);
  EXPECT_EQ(records.size() + dropped, 2000u);
  EXPECT_EQ(std::stoul(info["records_written"]), records.size());
  for (size_t i = 1; i < records.size(); ++i) {
    EXPECT_GT(records[i].seq, records[i - 1].seq);
  }
}

TEST_F(TimingProbeSystem, ReactivationKeepsCountsAndStatusTruthful)
{
  RM rm(node_, urdf(param("output_dir", dir_.string())));
  rm.activate();
  rm.cycles(10);
  rm.deactivate();
  EXPECT_EQ(load_info(dir_ / "probe-info.txt")["status"], "final");

  rm.activate();
  rm.cycles(10);
  std::this_thread::sleep_for(std::chrono::milliseconds(1500));  // writer publishes interim info
  EXPECT_EQ(load_info(dir_ / "probe-info.txt")["status"], "running");
  rm.deactivate();

  auto info = load_info(dir_ / "probe-info.txt");
  EXPECT_EQ(info["status"], "final");
  EXPECT_EQ(info["records_written"], "20");
  const auto records = load_records(dir_ / "probe-records.bin");
  ASSERT_EQ(records.size(), 20u);
  EXPECT_EQ(records.back().seq, 19u);
}

TEST_F(TimingProbeSystem, RefusesToOverwriteRecordsFromAnEarlierRun)
{
  fs::create_directories(dir_);
  std::ofstream(dir_ / "probe-records.bin") << "earlier run";
  RM rm(node_, urdf(param("output_dir", dir_.string())));
  rm.activate();

  EXPECT_FALSE(rm.is_active());
  std::ifstream in(dir_ / "probe-records.bin");
  std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  EXPECT_EQ(content, "earlier run");
}
