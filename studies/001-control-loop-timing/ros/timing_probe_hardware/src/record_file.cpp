#include "timing_probe_hardware/record_file.hpp"

#include <cstring>

namespace timing_probe_hardware
{
RecordFile::RecordFile(const std::string & path, Mode mode)
{
  // Exclusive mode never overwrites an earlier run's data ("x": fail if the file exists).
  file_ = std::fopen(path.c_str(), mode == Mode::kExclusive ? "wbx" : "wb");
  if (!file_) {
    return;
  }
  char header[16];
  std::memcpy(header, "S001PRB1", 8);
  const uint32_t version = kVersion;
  const uint32_t record_size = sizeof(ProbeRecord);
  std::memcpy(header + 8, &version, 4);
  std::memcpy(header + 12, &record_size, 4);
  if (std::fwrite(header, 1, sizeof(header), file_) != sizeof(header)) {
    std::fclose(file_);
    file_ = nullptr;
  }
}

RecordFile::~RecordFile()
{
  if (file_) {
    std::fclose(file_);
  }
}

bool RecordFile::append(const ProbeRecord * records, size_t count)
{
  return file_ && std::fwrite(records, sizeof(ProbeRecord), count, file_) == count;
}

bool RecordFile::flush() { return file_ && std::fflush(file_) == 0; }
}  // namespace timing_probe_hardware
