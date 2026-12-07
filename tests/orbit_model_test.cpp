// Host test for the turn behaviour in esphome/orbit_model.h.
#include <cstdio>
#include "../esphome/orbit_model.h"

int main() {
  int failures = 0;
  auto expect = [&](int got, int want, const char *what) {
    if (got != want) { std::printf("FAIL %s: %d != %d\n", what, got, want); failures++; }
  };
  using orbit::Turn;
  orbit::Profile adult;
  orbit::Profile buddy;
  buddy.index = 8;
  // Fast continuous turn (20 ms between detents) per behaviour.
  auto fast = [&](Turn turn, const orbit::Profile &profile) {
    orbit::Rotary r;
    r.scale(1, 1000, profile, turn);
    return r.scale(1, 1020, profile, turn);
  };
  expect(fast(Turn::EVEN, adult), 1, "even never accelerates");
  expect(fast(Turn::DYNAMIC, adult), 5, "dynamic keeps the 4.0 curve");
  expect(fast(Turn::BOOST, adult), 8, "boost");
  expect(fast(Turn::BOOST, buddy), 1, "buddy never accelerates");
  orbit::Rotary r;
  expect(r.scale(1, 1000, adult, Turn::BOOST), 1, "first detent");
  expect(r.scale(-1, 1010, adult, Turn::BOOST), -1, "direction change resets");
  expect(r.scale(-1, 1090, adult, Turn::BOOST), -2, "boost at 80 ms");
  expect(r.scale(-1, 1170, adult, Turn::DYNAMIC), -1, "dynamic at 80 ms");
  expect(orbit::turn_factor(static_cast<Turn>(7), 10), 5, "unknown value acts dynamic");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
