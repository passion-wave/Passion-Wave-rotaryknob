#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <string_view>

namespace orbit {

inline constexpr std::array<std::string_view, 10> profiles{
    "Glass · Nacht", "Glass · Tag", "Drive · Nacht", "Drive · Tag",
    "Precision · Nacht", "Precision · Tag", "Hearth · Nacht",
    "Hearth · Tag", "Buddy · Nacht", "Buddy · Tag"};
inline constexpr int default_profile = 4;
inline constexpr uint32_t send_delay_ms = 250;
inline constexpr uint32_t echo_hold_ms = 1500;

inline constexpr bool due(uint32_t now, uint32_t deadline) {
  return static_cast<int32_t>(now - deadline) >= 0;
}

constexpr int panel_backlight_percent(int preferred, bool standby) {
  return std::clamp(preferred, standby ? 0 : 40, 100);
}

// beta.11 (PW-UI-010): the parent's brightness scales the theme level from
// 10 % (was 30 %, too bright at night in a child's room) to 100 %.
inline constexpr int brightness_minimum = 10;
// The night target may go below the normal 12 % floor of active views.
// beta.13 (PW-UI-012): down to 1 %, in 1 % steps up to 5 %, above in 5 % steps.
inline constexpr int night_brightness_minimum = 1;
inline constexpr int night_brightness_fine_limit = 5;
inline constexpr int night_brightness_default = 5;

// One turn of the knob on the System page at night, step by step.
constexpr int night_brightness_step(int value, int steps) {
  value = std::clamp(value, night_brightness_minimum, 100);
  for (; steps > 0; steps--)
    value = std::min(100, value < night_brightness_fine_limit ? value + 1 : value + 5);
  for (; steps < 0; steps++)
    value = value > night_brightness_fine_limit
                ? std::max(night_brightness_fine_limit, value - 5)
                : std::max(night_brightness_minimum, value - 1);
  return value;
}

// beta.11 (PW-UI-010): night mode, from-to in minutes of the day with a
// target brightness. A window over midnight (20:00-07:00) is the usual case.
// beta.13 (PW-UI-012): on by default, 20:00-07:00 at 5 %.
struct NightMode {
  bool enabled{true};
  int start{20 * 60};
  int end{7 * 60};
  int percent{night_brightness_default};

  bool active(int minute) const {
    if (!enabled || minute < 0 || minute >= 24 * 60 || start == end) return false;
    return start < end ? minute >= start && minute < end : minute >= start || minute < end;
  }
};

// beta.13 (PW-UI-013): profiles come in night/day pairs (night first). In the
// night window the clock uses the night colours of the same theme: light
// digits on a dark ground, so a bright day theme no longer lights the room.
constexpr int night_palette_index(int index) { return index - index % 2; }

// Backlight duty for the theme level, the parent's scale and the night
// target (-1 = night mode not active). At night active views go to the
// target; standby never gets brighter than it.
constexpr int backlight_level(int theme_level, int scale, bool standby, int night = -1) {
  const int level = panel_backlight_percent(theme_level, standby) *
                    std::clamp(scale, brightness_minimum, 100) / 100;
  if (night >= 0) {
    const int target = std::clamp(night, night_brightness_minimum, 100);
    return standby ? std::min(level, target) : target;
  }
  return standby ? level : std::max(12, level);
}

// Pages and the order a horizontal swipe walks through them.
// beta.11 (PW-UI-009): Buddy reaches Timer/Wecker as a swipe page like the
// adult themes; the "Zeit" button on More, from where no swipe led back, is gone.
enum class Page { Weather, Light, Media, Time, More, Radar, Standby, Menu, Profiles, Avatars, System };
inline constexpr std::array<Page, 7> adult_menu{
    Page::Light, Page::Time, Page::Media, Page::Radar, Page::Weather, Page::More, Page::Standby};
inline constexpr std::array<Page, 6> buddy_menu{
    Page::Light, Page::More, Page::Media, Page::Weather, Page::Time, Page::Standby};
inline constexpr std::array<Page, 5> adult_swipe{
    Page::Light, Page::Time, Page::Media, Page::Weather, Page::More};
inline constexpr std::array<Page, 5> buddy_swipe{
    Page::Light, Page::More, Page::Media, Page::Weather, Page::Time};

// The neighbour in a swipe order; the ends stop. A page outside the order
// (System, Radar, ...) stays where it is: those leave with Back.
template <size_t N>
constexpr Page adjacent_page(const std::array<Page, N> &pages, Page current, int direction) {
  for (size_t i = 0; i < N; ++i) {
    if (pages[i] != current) continue;
    const int next = std::clamp(static_cast<int>(i) + direction, 0, static_cast<int>(N) - 1);
    return pages[next];
  }
  return current;
}

struct Temperature {
  uint16_t minimum{0};
  uint16_t maximum{0};
  uint16_t current{0};

  bool supported() const { return minimum > 0 && maximum > minimum; }
  int clamp(int value) const {
    return supported() ? std::clamp(value, static_cast<int>(minimum),
                                  static_cast<int>(maximum)) : 0;
  }
};

struct Profile {
  int index{default_profile};
  int buddy_day_volume_limit{50};
  int buddy_night_volume_limit{30};

  int theme() const { return index / 2; }
  bool day() const { return index % 2 != 0; }
  bool buddy() const { return theme() == 4; }
  int brightness_step() const { return buddy() ? 10 : 2; }
  // 4.1: 2 % in every profile; 5 % per detent was too coarse for children (step 17).
  int volume_step() const { return 2; }
  int volume_limit() const {
    return buddy() ? (day() ? buddy_day_volume_limit : buddy_night_volume_limit) : 100;
  }

  int brightness(int value) const {
    return std::clamp(value, buddy() ? 10 : 0, 100);
  }

  int volume(int value) const { return std::clamp(value, 0, volume_limit()); }

  bool permits_transport(int confirmed_volume) const {
    const int limit = volume_limit();
    return limit == 100 || (confirmed_volume >= 0 && confirmed_volume <= limit);
  }
};

// Turn behaviour (select "Drehverhalten", web page): EVEN never
// accelerates, DYNAMIC is the 4.0 curve, BOOST reaches large changes with
// a short spin. Buddy never accelerates.
enum class Turn : uint8_t { EVEN = 0, DYNAMIC = 1, BOOST = 2 };
inline constexpr std::array<std::string_view, 3> turn_names{"Gleichmäßig", "Dynamisch", "Boost"};

constexpr int turn_factor(Turn turn, uint32_t gap) {
  switch (turn) {
    case Turn::EVEN: return 1;
    case Turn::BOOST: return gap < 30 ? 8 : gap < 60 ? 4 : gap < 100 ? 2 : 1;
    default: return gap < 30 ? 5 : gap < 60 ? 2 : 1;
  }
}

// beta.12 (PW-UI-011): factory reset on the knob, for a forgotten PIN. Five
// taps on the System title within a few seconds open the dialog; the reset
// is only offered once the knob is turned to the code it shows, so random
// touching and turning by a child does not reach it.
struct FactoryReset {
  enum class Stage : uint8_t { Idle, Confirm, Waiting, Failed };
  static constexpr int unlock_taps = 5;
  static constexpr uint32_t tap_window_ms = 4000;
  static constexpr int code_minimum = 10, code_maximum = 89;

  Stage stage{Stage::Idle};
  int code{0}, dial{0}, taps{0};
  uint32_t first_tap{0};

  // A tap on the title; true when it opens the dialog. `code` is the random
  // value the knob has to be turned to (clamped to 10-89).
  bool title_tap(uint32_t now, int new_code) {
    if (this->stage != Stage::Idle) return false;
    if (this->taps == 0 || now - this->first_tap > tap_window_ms) {
      this->taps = 0;
      this->first_tap = now;
    }
    if (++this->taps < unlock_taps) return false;
    this->taps = 0;
    this->stage = Stage::Confirm;
    this->code = std::clamp(new_code, code_minimum, code_maximum);
    this->dial = 0;
    return true;
  }
  void turn(int steps) {
    if (this->stage == Stage::Confirm) this->dial = std::clamp(this->dial + steps, 0, 99);
  }
  bool open() const { return this->stage != Stage::Idle; }
  bool armed() const { return this->stage == Stage::Confirm && this->dial == this->code; }
  // The confirm tap: only when armed; the reset then waits for the Bridge.
  bool confirm() {
    if (!this->armed()) return false;
    this->stage = Stage::Waiting;
    return true;
  }
  void fail() { this->stage = Stage::Failed; }
  void cancel() { *this = FactoryReset{}; }
};

class Rotary {
 public:
  int scale(int steps, uint32_t now, const Profile &profile, Turn turn = Turn::DYNAMIC) {
    const uint32_t gap = now - this->last_;
    const int direction = steps > 0 ? 1 : -1;
    const bool continuous = this->direction_ == direction;
    this->last_ = now;
    this->direction_ = direction;
    if (!continuous || profile.buddy()) return steps;
    return steps * turn_factor(turn, gap);
  }

  void reset() { this->direction_ = 0; }

 private:
  uint32_t last_{0};
  int direction_{0};
};

}  // namespace orbit
