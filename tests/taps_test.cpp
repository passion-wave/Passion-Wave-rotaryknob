// Host test for esphome/pw_taps.h (4.1 beta.5): swipes never count as taps.
#include <cstdio>
#include "../esphome/pw_taps.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

int main() {
  {  // five quick taps open the QR code
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 5; i++) opened = c.release(1000 + i * 300, 90, 2, -3, false);
    CHECK(opened);
  }
  {  // beta.4 bug: swipes counted (on_touch); now five swipes never open it
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 10; i++) opened = opened || c.release(1000 + i * 250, 180, 90, 4, true);
    CHECK(!opened);
  }
  {  // an unhandled slow swipe (moved, not flagged) is no tap either
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 10; i++) opened = opened || c.release(1000 + i * 250, 300, 0, 70, false);
    CHECK(!opened);
  }
  {  // a swipe between taps starts the count again
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 4; i++) opened = opened || c.release(1000 + i * 300, 90, 0, 0, false);
    opened = opened || c.release(2300, 150, 80, 0, true);
    opened = opened || c.release(2600, 90, 0, 0, false);
    CHECK(!opened);
  }
  {  // too slow: a gap over 600 ms starts again (beta.4 allowed 4 s for all)
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 5; i++) opened = opened || c.release(1000 + i * 700, 90, 0, 0, false);
    CHECK(!opened);
  }
  {  // a hold is no tap
    pw_taps::Counter c;
    bool opened = false;
    for (int i = 0; i < 5; i++) opened = opened || c.release(1000 + i * 300, 500, 0, 0, false);
    CHECK(!opened);
  }
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
