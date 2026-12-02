// Binary record format: the contract with analysis/records.py (see FORMAT.md).
#include <gtest/gtest.h>

#include <cstddef>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <vector>

#include <unistd.h>

#include "timing_probe_hardware/probe_record.hpp"
#include "timing_probe_hardware/record_file.hpp"

using timing_probe_hardware::ProbeRecord;
using timing_probe_hardware::RecordFile;

TEST(ProbeRecord, LayoutMatchesFormatDocument)
{
  EXPECT_EQ(sizeof(ProbeRecord), 48u);
  EXPECT_EQ(offsetof(ProbeRecord, seq), 0u);
  EXPECT_EQ(offsetof(ProbeRecord, read_enter_ns), 8u);
  EXPECT_EQ(offsetof(ProbeRecord, read_exit_ns), 16u);
  EXPECT_EQ(offsetof(ProbeRecord, write_enter_ns), 24u);
  EXPECT_EQ(offsetof(ProbeRecord, write_exit_ns), 32u);
  EXPECT_EQ(offsetof(ProbeRecord, cpu), 40u);
  EXPECT_EQ(offsetof(ProbeRecord, flags), 44u);
}

TEST(RecordFile, WritesHeaderThenRecords)
{
  const auto path = std::filesystem::temp_directory_path() /
    ("test_probe_records_" + std::to_string(::getpid()) + ".bin");
  std::filesystem::remove(path);
  {
    RecordFile file(path.string());
    ASSERT_TRUE(file.ok());
    ProbeRecord r{};
    r.seq = 7;
    r.read_enter_ns = 100;
    r.write_exit_ns = 400;
    r.cpu = 3;
    ASSERT_TRUE(file.append(&r, 1));
  }
  std::ifstream in(path, std::ios::binary);
  std::vector<char> bytes((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  ASSERT_EQ(bytes.size(), 16u + 48u);
  EXPECT_EQ(std::memcmp(bytes.data(), "S001PRB1", 8), 0);
  uint32_t version = 0, record_size = 0;
  std::memcpy(&version, bytes.data() + 8, 4);
  std::memcpy(&record_size, bytes.data() + 12, 4);
  EXPECT_EQ(version, 1u);
  EXPECT_EQ(record_size, 48u);
  ProbeRecord back{};
  std::memcpy(&back, bytes.data() + 16, sizeof(back));
  EXPECT_EQ(back.seq, 7u);
  EXPECT_EQ(back.read_enter_ns, 100);
  EXPECT_EQ(back.write_exit_ns, 400);
  EXPECT_EQ(back.cpu, 3);
  std::filesystem::remove(path);
}

TEST(RecordFile, RefusesToOverwriteAnExistingFile)
{
  const auto path = std::filesystem::temp_directory_path() /
    ("test_probe_exclusive_" + std::to_string(::getpid()) + ".bin");
  std::filesystem::remove(path);
  {
    RecordFile first(path.string());
    ASSERT_TRUE(first.ok());
  }
  RecordFile second(path.string());
  EXPECT_FALSE(second.ok());
  std::filesystem::remove(path);
}

TEST(RecordFile, ReportsWriteFailureOnFlush)
{
  // /dev/full accepts buffered writes but fails when data reaches the device.
  RecordFile file("/dev/full", RecordFile::Mode::kAllowExisting);
  ASSERT_TRUE(file.ok());
  ProbeRecord r{};
  file.append(&r, 1);
  EXPECT_FALSE(file.flush());
}
