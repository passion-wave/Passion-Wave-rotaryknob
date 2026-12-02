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

  int theme() const { return index / 2; }
  bool day() const { return index % 2 != 0; }
  bool buddy() const { return theme() == 4; }
  int brightness_step() const { return buddy() ? 10 : 2; }
  int volume_step() const { return buddy() ? 5 : 2; }
  int brightness_limit() const { return buddy() && !day() ? 30 : 100; }
  int volume_limit() const { return buddy() ? (day() ? 50 : 30) : 100; }

  int brightness(int value) const {
    return std::clamp(value, buddy() ? 10 : 0, brightness_limit());
  }

  int volume(int value) const { return std::clamp(value, 0, volume_limit()); }
};

class Rotary {
 public:
  int scale(int steps, uint32_t now, const Profile &profile) {
    const uint32_t gap = now - this->last_;
    const int direction = steps > 0 ? 1 : -1;
    const bool continuous = this->direction_ == direction;
    this->last_ = now;
    this->direction_ = direction;
    if (!continuous || profile.buddy()) return steps;
    return steps * (gap < 30 ? 5 : gap < 60 ? 2 : 1);
  }

  void reset() { this->direction_ = 0; }

 private:
  uint32_t last_{0};
  int direction_{0};
};

}  // namespace orbit
