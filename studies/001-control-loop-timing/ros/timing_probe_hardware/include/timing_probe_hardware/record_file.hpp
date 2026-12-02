#ifndef TIMING_PROBE_HARDWARE__RECORD_FILE_HPP_
#define TIMING_PROBE_HARDWARE__RECORD_FILE_HPP_

#include <cstddef>
#include <cstdio>
#include <string>

#include "timing_probe_hardware/probe_record.hpp"

namespace timing_probe_hardware
{
// Binary record file (FORMAT.md): 16-byte header ("S001PRB1", version, record size),
// then ProbeRecords back to back. Used only by the non-real-time writer thread.
class RecordFile
{
public:
  static constexpr uint32_t kVersion = 1;

  enum class Mode { kExclusive, kAllowExisting };
  explicit RecordFile(const std::string & path, Mode mode = Mode::kExclusive);
  ~RecordFile();
  RecordFile(const RecordFile &) = delete;
  RecordFile & operator=(const RecordFile &) = delete;

  bool ok() const { return file_ != nullptr; }
  bool append(const ProbeRecord * records, size_t count);
  bool flush();  // make appended records visible to other readers of the file

private:
  std::FILE * file_ = nullptr;
};
}  // namespace timing_probe_hardware

#endif  // TIMING_PROBE_HARDWARE__RECORD_FILE_HPP_
