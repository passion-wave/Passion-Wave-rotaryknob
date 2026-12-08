#pragma once
#define PW_TEST_INPUT 1  // the encoder path in rotaryknob-s3-ui-core.yaml reads it
// 4.1 beta.5: remote input for acceptance tests through a paired Home
// Assistant (pw_test_input action, v41-app.yaml): turn the knob, tap, hold
// and swipe through the real touchscreen path (Touchscreen::send_touches_,
// LVGL listeners included). The product has no USB, so the bench drives the
// knob this way. Loop thread only.
#include <algorithm>
#include <cstdlib>
#include <deque>
#include <string>

#include "esphome/components/touchscreen/touchscreen.h"
#include "esphome/core/hal.h"

namespace pw_test {

struct TouchDispatch : esphome::touchscreen::Touchscreen {
  static void point(Touchscreen &device, bool down, int x, int y) {
    auto &points = device.*(&TouchDispatch::touches_);
    device.*(&TouchDispatch::first_touch_) = points.empty();
    device.*(&TouchDispatch::need_update_) = false;
    device.*(&TouchDispatch::is_touched_) = false;
    if (down) {
      (device.*(&TouchDispatch::add_raw_touch_position_))(0, x, y, 0);
    } else {
      for (auto &[id, point] : points) point.state = esphome::touchscreen::STATE_RELEASED;
    }
    (device.*(&TouchDispatch::send_touches_))();
  }
};

class Input {
 public:
  // "rotate:<steps>", "tap:<x>,<y>", "hold:<x>,<y>", "swipe:<x1>,<y1>,<x2>,<y2>[,<ms>]".
  bool command(const std::string &text) {
    const auto colon = text.find(':');
    if (colon == std::string::npos) return false;
    const std::string verb = text.substr(0, colon);
    int v[5]{0, 0, 0, 0, 240};
    int count = 0;
    const char *p = text.c_str() + colon + 1;
    while (*p && count < 5) {
      char *end = nullptr;
      v[count++] = static_cast<int>(strtol(p, &end, 10));
      if (end == p) return false;
      p = *end == ',' ? end + 1 : end;
    }
    const uint32_t now = esphome::millis();
    if (verb == "rotate" && count == 1 && v[0] != 0 && std::abs(v[0]) <= 32) {
      this->encoder_ += v[0];
      return true;
    }
    if (!this->steps_.empty() || count < 2) return false;
    if (verb == "tap" || verb == "hold") {
      this->steps_.push_back({now, true, v[0], v[1]});
      this->steps_.push_back({now + (verb == "tap" ? 80u : 900u), false, v[0], v[1]});
      return true;
    }
    if (verb == "swipe" && count >= 4) {
      const int ms = std::max(60, std::min(v[4], 1500));
      constexpr int moves = 8;
      for (int i = 0; i <= moves; i++) {
        this->steps_.push_back({now + static_cast<uint32_t>(ms * i / moves), true,
                                v[0] + (v[2] - v[0]) * i / moves, v[1] + (v[3] - v[1]) * i / moves});
      }
      this->steps_.push_back({now + static_cast<uint32_t>(ms) + 20, false, v[2], v[3]});
      return true;
    }
    return false;
  }
  int take_encoder() {
    const int value = this->encoder_;
    this->encoder_ = 0;
    return value;
  }
  void poll(esphome::touchscreen::Touchscreen *touch) {
    const uint32_t now = esphome::millis();
    while (!this->steps_.empty() && static_cast<int32_t>(now - this->steps_.front().at) >= 0) {
      const auto step = this->steps_.front();
      this->steps_.pop_front();
      TouchDispatch::point(*touch, step.down, step.x, step.y);
    }
  }

 private:
  struct Step {
    uint32_t at;
    bool down;
    int x, y;
  };
  std::deque<Step> steps_;
  int encoder_{0};
};

inline Input input;

}  // namespace pw_test
