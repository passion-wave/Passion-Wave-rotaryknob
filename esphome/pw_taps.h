#pragma once
// 4.1 beta.5: five quick taps show the setup QR code (parents). Up to beta.4
// every touch start counted, so a few page swipes opened the QR code. A tap
// now only counts on release: short, hardly moved, not a swipe, and the five
// taps must follow each other quickly.
#include <cstdint>
#include <cstdlib>

namespace pw_taps {

struct Counter {
  static constexpr uint32_t MAX_PRESS_MS = 350;  // longer is a hold
  static constexpr int MAX_MOVE_PX = 20;         // more is a swipe
  static constexpr uint32_t MAX_GAP_MS = 600;    // between two taps
  static constexpr uint32_t WINDOW_MS = 3000;    // all five taps
  static constexpr int TAPS = 5;

  // Release of one touch; true when it completes the fifth tap.
  bool release(uint32_t now, uint32_t pressed_ms, int dx, int dy, bool swipe) {
    const bool tap = !swipe && pressed_ms <= MAX_PRESS_MS && std::abs(dx) <= MAX_MOVE_PX &&
                     std::abs(dy) <= MAX_MOVE_PX;
    if (!tap) {
      this->taps_ = 0;
      return false;
    }
    if (this->taps_ == 0 || now - this->last_ms_ > MAX_GAP_MS || now - this->first_ms_ > WINDOW_MS) {
      this->taps_ = 0;
      this->first_ms_ = now;
    }
    this->last_ms_ = now;
    if (++this->taps_ < TAPS) return false;
    this->taps_ = 0;
    return true;
  }

 private:
  uint32_t first_ms_{0}, last_ms_{0};
  int taps_{0};
};

inline Counter counter;
inline uint32_t press_ms = 0;
inline int press_x = 0, press_y = 0;

}  // namespace pw_taps
