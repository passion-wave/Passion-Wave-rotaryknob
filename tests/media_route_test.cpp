// Host test for esphome/media_route.h (PW-MEDIA-014): shuffle and repeat.
#include <cstdio>
#include "../esphome/media_route.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL line %d: %s\n", __LINE__, #c); failures++; } } while (0)

int main() {
  using namespace media_route;
  {  // no route installed (bridge) or speaker gone: the tap changes nothing here
    CHECK(!mode(Mode::SHUFFLE, true));
    int calls = 0;
    bool reachable = false, last = false;
    route.play = [](const std::string &, const std::string &, const std::string &) { return 1U; };
    route.ready = [&] { return reachable; };
    route.mode = [&](Mode which, bool on) { calls++; last = on; return which == Mode::REPEAT_ONE; };
    CHECK(!mode(Mode::REPEAT_ONE, true) && calls == 0);
    reachable = true;
    CHECK(mode(Mode::REPEAT_ONE, true) && calls == 1 && last);
    CHECK(!mode(Mode::SHUFFLE, true));  // refused, for example radio
    route = {};
  }
  {  // a state from before the tap does not switch the button back
    ModeHold h;
    CHECK(h.report(1000, false, false));
    h.wish(2000, true, false);
    CHECK(!h.report(2200, false, false));
    CHECK(!h.expired(2300));
    CHECK(h.report(2600, true, false));   // confirmed
    CHECK(h.report(2700, false, false));  // later changes count at once
    CHECK(!h.expired(9000));
  }
  {  // refused by Home Assistant: back to the reported state, once
    ModeHold h;
    h.report(1000, false, true);
    h.wish(2000, true, true);
    CHECK(!h.report(2500, false, true));
    CHECK(!h.expired(4999));
    CHECK(h.expired(5000) && !h.shuffle && h.repeat_one);
    CHECK(!h.expired(6000));
  }
  {  // no answer at all since the start: nothing to fall back to
    ModeHold h;
    h.wish(100, true, false);
    CHECK(!h.expired(5000));
  }
  {  // millis() overflow
    ModeHold h;
    h.report(1, false, false);
    h.wish(0xFFFFFF00U, true, false);
    CHECK(!h.report(0x00000010U, false, false));
    CHECK(h.expired(0x00001000U));
  }
  if (failures) return 1;
  std::printf("OK\n");
  return 0;
}
