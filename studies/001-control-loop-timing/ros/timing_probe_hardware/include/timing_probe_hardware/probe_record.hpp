#ifndef TIMING_PROBE_HARDWARE__PROBE_RECORD_HPP_
#define TIMING_PROBE_HARDWARE__PROBE_RECORD_HPP_

#include <cstdint>

namespace timing_probe_hardware
{
// One control cycle as seen from inside the hardware plugin. Layout is the file format
// (FORMAT.md): little-endian, 48 bytes, no padding. Times are steady_clock nanoseconds.
struct ProbeRecord
{
  uint64_t seq;
  int64_t read_enter_ns;
  int64_t read_exit_ns;
  int64_t write_enter_ns;
  int64_t write_exit_ns;
  int32_t cpu;     // CPU number at read entry
  uint32_t flags;  // bit 0: command read skipped (busy); bit 1: state write skipped (busy)
};
static_assert(sizeof(ProbeRecord) == 48, "ProbeRecord must stay 48 bytes (FORMAT.md)");

constexpr uint32_t kFlagCommandBusy = 1u << 0;
constexpr uint32_t kFlagStateBusy = 1u << 1;
constexpr uint32_t kFlagNoRead = 1u << 2;
}  // namespace timing_probe_hardware

#endif  // TIMING_PROBE_HARDWARE__PROBE_RECORD_HPP_
