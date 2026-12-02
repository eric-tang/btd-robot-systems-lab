#ifndef TIMING_PROBE_HARDWARE__SPSC_RING_HPP_
#define TIMING_PROBE_HARDWARE__SPSC_RING_HPP_

#include <atomic>
#include <cstddef>
#include <vector>

namespace timing_probe_hardware
{
// Bounded single-producer/single-consumer queue. Storage is allocated once in the
// constructor; push and pop never allocate, lock or block. A full ring refuses the push
// (the caller counts the drop) rather than overwriting data the consumer has not read.
template <typename T>
class SpscRing
{
public:
  explicit SpscRing(size_t min_capacity)
  : capacity_(round_up_pow2(min_capacity)), mask_(capacity_ - 1), slots_(capacity_)
  {
  }

  size_t capacity() const { return capacity_; }

  bool try_push(const T & value)
  {
    const size_t head = head_.load(std::memory_order_relaxed);
    if (head - tail_.load(std::memory_order_acquire) == capacity_) {
      return false;
    }
    slots_[head & mask_] = value;
    head_.store(head + 1, std::memory_order_release);
    return true;
  }

  bool try_pop(T & out)
  {
    const size_t tail = tail_.load(std::memory_order_relaxed);
    if (tail == head_.load(std::memory_order_acquire)) {
      return false;
    }
    out = slots_[tail & mask_];
    tail_.store(tail + 1, std::memory_order_release);
    return true;
  }

private:
  static size_t round_up_pow2(size_t n)
  {
    size_t p = 1;
    while (p < n) {
      p <<= 1;
    }
    return p;
  }

  const size_t capacity_;
  const size_t mask_;
  std::vector<T> slots_;
  alignas(64) std::atomic<size_t> head_{0};  // written by producer only
  alignas(64) std::atomic<size_t> tail_{0};  // written by consumer only
};
}  // namespace timing_probe_hardware

#endif  // TIMING_PROBE_HARDWARE__SPSC_RING_HPP_
