#pragma once

// Compiled only by hil-s3.yaml.
#include "esphome/components/touchscreen/touchscreen.h"
#include <driver/usb_serial_jtag.h>
#include <esp_heap_caps.h>
#include <esp_random.h>
#include <esp_system.h>
#include <esp_timer.h>
#include <lvgl.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <sys/time.h>

namespace pw_hil {

// Form base-class member pointers from a derived context. Injection shares
// Touchscreen::send_touches_ with the real driver, including LVGL listeners.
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

class Lab {
 public:
  static constexpr int width = 360;
  static constexpr int height = 360;
  static constexpr size_t frame_size = width * height * 2;

  void begin() {
    usb_serial_jtag_driver_config_t usb{.tx_buffer_size = 4096, .rx_buffer_size = 512};
    if (usb_serial_jtag_driver_install(&usb) != ESP_OK) return;
    online_ = true;
    boot_ = esp_random();
    auto *display = lv_display_get_default();
    if (!display || lv_display_get_horizontal_resolution(display) != width ||
        lv_display_get_vertical_resolution(display) != height ||
        lv_display_get_color_format(display) != LV_COLOR_FORMAT_RGB565 ||
        lv_display_get_render_mode(display) != LV_DISPLAY_RENDER_MODE_PARTIAL) return;
    frame_ = static_cast<uint16_t *>(heap_caps_malloc(frame_size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (!frame_) return;
    lv_display_add_event_cb(display, copy_flush, LV_EVENT_FLUSH_START, this);
    lv_display_add_event_cb(display, finish_refresh, LV_EVENT_REFR_READY, this);
    lv_obj_invalidate(lv_display_get_screen_active(display));
  }

  int take_encoder() {
    const int value = encoder_;
    encoder_ = 0;
    if (value) mark_input();
    return value;
  }

  void log(const char *message) {
    // ESPHome's on_message callback is dispatched on the main loop.
    if (!online_) return;
    char line[270];
    const int size = snprintf(line, sizeof(line), "LOG %.255s\n", message);
    usb_serial_jtag_write_bytes(line, size, 0);
  }

  template<typename Fixture, typename State>
  void poll(esphome::touchscreen::Touchscreen *touch, Fixture fixture, State state) {
    if (!online_) return;
    if (pressed_ && uptime_ms() - pressed_at_ > 2000) {
      TouchDispatch::point(*touch, false, 0, 0);
      pressed_ = false;
    }
    uint8_t bytes[64];
    const int count = usb_serial_jtag_read_bytes(bytes, sizeof(bytes), 0);
    for (int i = 0; i < count; ++i) {
      const auto byte = bytes[i];
      if (byte == '\n') {
        line_[used_] = 0;
        if (!overflow_) dispatch(touch, fixture, state);
        used_ = 0;
        overflow_ = false;
      } else if (byte != '\r') {
        if (used_ + 1 < sizeof(line_)) line_[used_++] = byte;
        else overflow_ = true;
      }
    }
  }

 private:
  static uint64_t uptime_ms() { return esp_timer_get_time() / 1000; }

  static void copy_flush(lv_event_t *event) {
    auto &self = *static_cast<Lab *>(lv_event_get_user_data(event));
    auto *display = static_cast<lv_display_t *>(lv_event_get_current_target(event));
    const auto &area = *static_cast<const lv_area_t *>(lv_event_get_param(event));
    const auto *tile = lv_display_get_buf_active(display);
    if (!tile || area.x1 < 0 || area.x2 >= width || area.y1 < 0 || area.y2 >= height) return;
    const size_t row_size = lv_area_get_width(&area) * sizeof(uint16_t);
    for (int y = area.y1; y <= area.y2; ++y) {
      memcpy(self.frame_ + y * width + area.x1,
             tile->data + (y - area.y1) * tile->header.stride, row_size);
    }
    self.flushed_ = true;
  }

  static void finish_refresh(lv_event_t *event) {
    auto &self = *static_cast<Lab *>(lv_event_get_user_data(event));
    if (!self.flushed_) return;
    self.flushed_ = false;
    ++self.frames_;
    if (self.input_us_) {
      self.latency_us_ = esp_timer_get_time() - self.input_us_;
      self.input_us_ = 0;
    }
  }

  void mark_input() {
    input_us_ = esp_timer_get_time();
    latency_us_ = 0;
    ++inputs_;
  }

  static bool send(const void *source, size_t size) {
    auto *bytes = static_cast<const uint8_t *>(source);
    while (size) {
      const int written = usb_serial_jtag_write_bytes(
          bytes, std::min<size_t>(size, 4096), pdMS_TO_TICKS(100));
      if (written <= 0) return false;
      bytes += written;
      size -= written;
    }
    return true;
  }

  static bool reply(unsigned seq, const char *json) {
    char header[770];
    const int size = snprintf(header, sizeof(header), "\nPW1 %u %s\n", seq, json);
    return size > 0 && size < static_cast<int>(sizeof(header)) && send(header, size);
  }

  template<typename Fixture, typename State>
  void dispatch(esphome::touchscreen::Touchscreen *touch, Fixture fixture, State state) {
    unsigned seq = 0;
    char op = 0, trailing = 0;
    int a = 0, b = 0, c = 0;
    const int args = sscanf(line_, "PW1 %u %c %d %d %d %c", &seq, &op, &a, &b, &c, &trailing);
    if (args < 2) return;

    if (op == 'S' && args == 2) {
      char fields[535], json[760];
      state(fields, sizeof(fields));
      snprintf(json, sizeof(json),
               "{\"ok\":true,\"protocol\":1,\"boot\":%lu,\"reset\":%d,\"ms\":%llu,"
               "\"heap\":%u,\"heap_min\":%u,\"psram\":%u,\"frames\":%lu,"
               "\"inputs\":%lu,\"render_us\":%lu,%s}",
               static_cast<unsigned long>(boot_), esp_reset_reason(),
               static_cast<unsigned long long>(uptime_ms()),
               heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               heap_caps_get_free_size(MALLOC_CAP_SPIRAM), static_cast<unsigned long>(frames_),
               static_cast<unsigned long>(inputs_), static_cast<unsigned long>(latency_us_), fields);
      reply(seq, json);
      return;
    }
    if (op == 'P' && args == 2 && frame_ && frames_) {
      if (reply(seq, "{\"ok\":true,\"format\":\"rgb565le\",\"bytes\":259200,\"width\":360,\"height\":360}")) {
        send(frame_, frame_size);
      }
      return;
    }
    if (op == 'E' && args == 3 && a >= -32 && a <= 32 && a && !encoder_) {
      encoder_ = a;
    } else if (op == 'T' && args == 5 && a >= 0 && a <= 2 &&
               b >= 0 && b < width && c >= 0 && c < height &&
               (a == 0 ? !pressed_ && !touch->get_touch().has_value() : pressed_)) {
      mark_input();
      pressed_ = a != 2;
      if (a == 0) pressed_at_ = uptime_ms();
      TouchDispatch::point(*touch, pressed_, b, c);
    } else if ((op == 'F' && args == 3 && a >= 0 && a < 100 && a % 10 != 5 && a % 10 < 9) ||
               (op == 'L' && args == 2) || (op == 'A' && args == 3 && a >= 0 && a <= 2) ||
               (op == 'M' && args == 3 && a >= 0 && a <= 4)) {
      fixture(op, a);
    } else {
      reply(seq, "{\"ok\":false,\"error\":\"invalid or unavailable command\"}");
      return;
    }
    reply(seq, "{\"ok\":true}");
  }

  uint16_t *frame_{nullptr};
  char line_[96]{};
  size_t used_{0};
  uint64_t pressed_at_{0};
  int64_t input_us_{0};
  uint32_t boot_{0}, frames_{0}, inputs_{0}, latency_us_{0};
  int encoder_{0};
  bool online_{false}, flushed_{false}, pressed_{false}, overflow_{false};
};

inline Lab lab;
}  // namespace pw_hil
