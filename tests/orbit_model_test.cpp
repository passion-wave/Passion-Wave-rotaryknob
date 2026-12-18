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

  // beta.11 (PW-UI-009): Buddy reaches Timer/Wecker by swiping and leaves it the same way.
  using orbit::Page;
  const auto page = [](Page p) { return static_cast<int>(p); };
  const auto in = [](const auto &pages, Page p) {
    for (Page q : pages) if (q == p) return 1;
    return 0;
  };
  expect(in(orbit::buddy_swipe, Page::Time), 1, "buddy swipe has the time page");
  expect(in(orbit::buddy_menu, Page::Time), 1, "buddy menu has the time page");
  expect(page(orbit::adjacent_page(orbit::buddy_swipe, Page::Weather, 1)), page(Page::Time),
         "buddy: weather swipes on to time");
  expect(page(orbit::adjacent_page(orbit::buddy_swipe, Page::Time, -1)), page(Page::Weather),
         "buddy: time swipes back to weather");
  expect(page(orbit::adjacent_page(orbit::buddy_swipe, Page::Time, 1)), page(Page::Time),
         "buddy: the last page stops");
  expect(page(orbit::adjacent_page(orbit::adult_swipe, Page::Light, 1)), page(Page::Time),
         "adult order unchanged");
  expect(page(orbit::adjacent_page(orbit::buddy_swipe, Page::System, 1)), page(Page::System),
         "pages outside the order stay");
  // Every swipe page can be left by swiping in at least one direction.
  for (Page p : orbit::buddy_swipe)
    expect(orbit::adjacent_page(orbit::buddy_swipe, p, 1) != p ||
           orbit::adjacent_page(orbit::buddy_swipe, p, -1) != p, 1, "buddy page has a way out");

  // beta.11 (PW-UI-010): night window and brightness.
  orbit::NightMode night;
  // beta.13 (PW-UI-012): on by default, 20:00-07:00 at 5 %.
  expect(night.enabled, 1, "night mode on by default");
  expect(night.start, 20 * 60, "default start 20:00");
  expect(night.end, 7 * 60, "default end 07:00");
  expect(night.percent, 5, "default night brightness 5 %");
  expect(night.active(19 * 60 + 59), 0, "before the window");
  expect(night.active(20 * 60), 1, "window start");
  expect(night.active(0), 1, "midnight");
  expect(night.active(6 * 60 + 59), 1, "just before the end");
  expect(night.active(7 * 60), 0, "window end");
  expect(night.active(-1), 0, "no clock");
  night.start = 13 * 60;
  night.end = 15 * 60;  // same-day window (afternoon nap)
  expect(night.active(14 * 60), 1, "same-day window");
  expect(night.active(16 * 60), 0, "after same-day window");
  night.end = night.start;
  expect(night.active(13 * 60), 0, "empty window");

  expect(orbit::backlight_level(80, 100, false), 80, "full scale");
  expect(orbit::backlight_level(80, 10, false), 12, "10 % scale keeps the 12 % floor");
  expect(orbit::backlight_level(80, 0, false), 12, "scale below 10 clamps");
  expect(orbit::backlight_level(80, 50, false), 40, "half scale");
  expect(orbit::backlight_level(80, 100, false, 8), 8, "night target below the floor");
  expect(orbit::backlight_level(20, 100, false, 30), 30, "night target is the level");
  expect(orbit::backlight_level(80, 100, false, 1), 1, "night minimum 1 %");
  expect(orbit::backlight_level(80, 100, false, 0), 1, "night target never 0");
  // beta.13 (PW-UI-013): the clock's night colours stay in the same theme.
  for (int index = 0; index < 10; index++) {
    expect(orbit::night_palette_index(index) / 2, index / 2, "same theme at night");
    expect(orbit::night_palette_index(index) % 2, 0, "night variant");
  }
  // beta.13 (PW-UI-012): 1 % steps up to 5 %, then 5 % steps.
  expect(orbit::night_brightness_step(5, -1), 4, "5 down to 4");
  expect(orbit::night_brightness_step(2, -3), 1, "never below 1 %");
  expect(orbit::night_brightness_step(1, 1), 2, "1 up to 2");
  expect(orbit::night_brightness_step(4, 2), 10, "4 -> 5 -> 10");
  expect(orbit::night_brightness_step(10, -1), 5, "10 down to 5");
  expect(orbit::night_brightness_step(7, -1), 5, "7 down to 5, not 2");
  expect(orbit::night_brightness_step(98, 3), 100, "never above 100 %");
  expect(orbit::backlight_level(30, 100, true, 10), 10, "standby capped at night");
  expect(orbit::backlight_level(5, 100, true, 10), 5, "standby never brighter at night");

  // beta.12 (PW-UI-011): factory reset dialog on the System page.
  using Stage = orbit::FactoryReset::Stage;
  const auto stage = [](const orbit::FactoryReset &r) { return static_cast<int>(r.stage); };
  orbit::FactoryReset reset;
  for (int i = 0; i < 4; ++i) expect(reset.title_tap(1000 + i * 300, 42), 0, "four taps do not open");
  expect(reset.title_tap(2200, 42), 1, "fifth tap within the window opens");
  expect(stage(reset), static_cast<int>(Stage::Confirm), "dialog open");
  expect(reset.code, 42, "code kept");
  expect(reset.armed(), 0, "dial starts at 0, not armed");
  expect(reset.confirm(), 0, "confirm refused before the code");
  reset.turn(41);
  expect(reset.armed(), 0, "one short of the code");
  reset.turn(5);
  reset.turn(-4);
  expect(reset.armed(), 1, "armed exactly at the code");
  reset.turn(1);
  expect(reset.confirm(), 0, "past the code refused again");
  reset.turn(-1);
  expect(reset.confirm(), 1, "confirm at the code");
  expect(stage(reset), static_cast<int>(Stage::Waiting), "waits for the Bridge");
  reset.turn(-10);
  expect(reset.dial, 42, "turning ignored while waiting");
  reset.fail();
  expect(stage(reset), static_cast<int>(Stage::Failed), "Bridge did not answer");
  reset.cancel();
  expect(reset.open(), 0, "cancel closes");

  orbit::FactoryReset slow;
  for (int i = 0; i < 5; ++i) expect(slow.title_tap(1000 + i * 1200, 30), 0, "slow taps never open");
  orbit::FactoryReset late;
  for (int i = 0; i < 4; ++i) late.title_tap(1000 + i * 100, 30);
  expect(late.title_tap(6000, 30), 0, "a late fifth tap starts a new count");
  for (int i = 0; i < 3; ++i) late.title_tap(6100 + i * 100, 30);
  expect(late.title_tap(6500, 30), 1, "five fresh taps open");
  orbit::FactoryReset clamped;
  for (int i = 0; i < 5; ++i) clamped.title_tap(100 + i, 3);
  expect(clamped.code, orbit::FactoryReset::code_minimum, "code never below 10");
  clamped.turn(500);
  expect(clamped.dial, 99, "dial stops at 99");
  clamped.turn(-500);
  expect(clamped.dial, 0, "dial stops at 0");

  // Random play: one turn per tap pattern never confirms by accident unless
  // the exact code is dialled first.
  orbit::FactoryReset play;
  for (int i = 0; i < 5; ++i) play.title_tap(100 + i, 57);
  int accidental = 0;
  for (int step = -3; step <= 3; ++step) {
    play.dial = 0;
    for (int n = 0; n < 15; ++n) { play.turn(step); if (play.dial != 57 && play.confirm()) accidental++; }
  }
  expect(accidental, 0, "confirm only at the code");
  if (failures == 0) std::printf("OK\n");
  return failures == 0 ? 0 : 1;
}
