// Single-producer/single-consumer ring used between the control loop and the writer thread.
#include <gtest/gtest.h>

#include <cstdint>
#include <thread>

#include "timing_probe_hardware/spsc_ring.hpp"

using timing_probe_hardware::SpscRing;

TEST(SpscRing, PopsInPushOrder)
{
  SpscRing<int> ring(8);
  ASSERT_TRUE(ring.try_push(1));
  ASSERT_TRUE(ring.try_push(2));
  int v = 0;
  ASSERT_TRUE(ring.try_pop(v));
  EXPECT_EQ(v, 1);
  ASSERT_TRUE(ring.try_pop(v));
  EXPECT_EQ(v, 2);
  EXPECT_FALSE(ring.try_pop(v));
}

TEST(SpscRing, RefusesPushWhenFullInsteadOfOverwriting)
{
  SpscRing<int> ring(4);
  for (int i = 0; i < 4; ++i) {
    ASSERT_TRUE(ring.try_push(i));
  }
  EXPECT_FALSE(ring.try_push(99));
  int v = -1;
  ASSERT_TRUE(ring.try_pop(v));
  EXPECT_EQ(v, 0);  // oldest value survived
}

TEST(SpscRing, CapacityRoundsUpToPowerOfTwo)
{
  SpscRing<int> ring(5);
  EXPECT_EQ(ring.capacity(), 8u);
}

TEST(SpscRing, WrapsAroundManyTimes)
{
  SpscRing<int> ring(4);
  int v = 0;
  for (int i = 0; i < 1000; ++i) {
    ASSERT_TRUE(ring.try_push(i));
    ASSERT_TRUE(ring.try_pop(v));
    ASSERT_EQ(v, i);
  }
}

TEST(SpscRing, ConcurrentProducerAndConsumerPreserveEveryItemInOrder)
{
  constexpr uint64_t kItems = 2'000'000;
  SpscRing<uint64_t> ring(1024);
  std::thread producer([&ring]() {
    for (uint64_t i = 0; i < kItems; ++i) {
      while (!ring.try_push(i)) {
      }
    }
  });
  uint64_t expected = 0;
  uint64_t v = 0;
  while (expected < kItems) {
    if (ring.try_pop(v)) {
      ASSERT_EQ(v, expected);
      ++expected;
    }
  }
  producer.join();
  EXPECT_FALSE(ring.try_pop(v));
}
