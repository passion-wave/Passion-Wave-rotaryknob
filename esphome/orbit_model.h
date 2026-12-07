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
