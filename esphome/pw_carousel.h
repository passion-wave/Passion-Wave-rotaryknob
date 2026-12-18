#pragma once
// 4.1 beta.3: cover carousel on the full-screen cover (Music Assistant:
// page 6, Sonos Direkt: the Orbit cover screensaver). Model and rules are in
// pw_carousel_core.h; this file adds the preview pictures (downloaded and
// decoded on core 0 like pw_cover), the LVGL overlay and the provider hooks.
//
// Overlay layout on the 360 px round panel: the browsed cover (216 px) in the
// centre, its neighbours (96 px) peeking in at both edges, caption, title
// and artist below. No animation: each swipe redraws once.

#include <esp_heap_caps.h>
#include "pw_quiet.h"
#include <freertos/FreeRTOS.h>
#include <freertos/idf_additions.h>
#include <freertos/task.h>
#include <lvgl.h>

#include <algorithm>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#include "esphome/core/hal.h"
#include "esphome/core/log.h"
#include "pw_carousel_core.h"
#include "pw_cover.h"

namespace pw_carousel {

static constexpr const char *TAG = "pw_carousel";
static constexpr int BIG = 216;
static constexpr int PEEK = 96;
static constexpr size_t THUMBS = 5;  // decoded pictures kept (~110 KB each, PSRAM)

struct Thumb {
  lv_image_dsc_t big{}, peek{};
  uint16_t *big_px{nullptr}, *peek_px{nullptr};
  Thumb() = default;
  Thumb(const Thumb &) = delete;
  Thumb &operator=(const Thumb &) = delete;
  ~Thumb() {
    heap_caps_free(this->big_px);
    heap_caps_free(this->peek_px);
  }
  bool allocate() {
    this->big_px = static_cast<uint16_t *>(heap_caps_malloc(BIG * BIG * 2, MALLOC_CAP_SPIRAM));
    this->peek_px = static_cast<uint16_t *>(heap_caps_malloc(PEEK * PEEK * 2, MALLOC_CAP_SPIRAM));
    if (this->big_px == nullptr || this->peek_px == nullptr) return false;
    describe_(&this->big, this->big_px, BIG);
    describe_(&this->peek, this->peek_px, PEEK);
    return true;
  }

 private:
  static void describe_(lv_image_dsc_t *dsc, uint16_t *px, int side) {
    dsc->header.magic = LV_IMAGE_HEADER_MAGIC;
    dsc->header.cf = LV_COLOR_FORMAT_RGB565;
    dsc->header.w = side;
    dsc->header.h = side;
    dsc->header.stride = side * 2;
    dsc->data_size = side * side * 2;
    dsc->data = reinterpret_cast<const uint8_t *>(px);
  }
};

// Downloads and decodes the wanted previews in priority order on core 0.
// The loop owns the LVGL side; it only reads finished thumbs.
class Thumbs {
 public:
  void start() {
    if (this->task_ != nullptr) return;
    xTaskCreatePinnedToCoreWithCaps(&Thumbs::entry_, "pw_carousel", 8192, this, 1, &this->task_, 0,
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  }
  // Loop thread: URLs in priority order (browsed cover first).
  void want(const std::vector<std::string> &urls) {
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (urls == this->want_) return;
      this->want_ = urls;
    }
    if (this->task_ != nullptr) xTaskNotifyGive(this->task_);
  }
  std::shared_ptr<const Thumb> get(const std::string &url) {
    if (url.empty()) return nullptr;
    std::lock_guard<std::mutex> lock(this->mutex_);
    auto it = this->done_.find(url);
    return it == this->done_.end() ? nullptr : it->second;
  }
  // Bumped whenever a thumb finished: the overlay redraws.
  uint32_t version() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->version_;
  }

 private:
  static void entry_(void *arg) { static_cast<Thumbs *>(arg)->run_(); }

  void run_() {
    for (;;) {
      pw_quiet::hold();  // beta.13 (PW-FW-009)
      std::string url;
      {
        std::lock_guard<std::mutex> lock(this->mutex_);
        for (const auto &candidate : this->want_) {
          if (!candidate.empty() && this->done_.count(candidate) == 0 && this->failed_.count(candidate) == 0) {
            url = candidate;
            break;
          }
        }
      }
      if (url.empty()) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        continue;
      }
      const uint32_t started = esp_log_timestamp();
      size_t size = 0;
      uint8_t *data = pw_cover::Fetcher::download(url, &size);
      std::shared_ptr<Thumb> thumb;
      if (data != nullptr) {
        auto made = std::make_shared<Thumb>();
        if (made->allocate()) {
          memset(made->big_px, 0, BIG * BIG * 2);
          if (pw_cover::Fetcher::decode(data, size, made->big_px, BIG)) {
            pw_cover::shrink(made->big_px, made->peek_px, BIG, PEEK);
            thumb = made;
          }
        }
        heap_caps_free(data);
      }
      ESP_LOGI(TAG, "Preview %s after %u ms", thumb ? "ready" : "failed",
               static_cast<unsigned>(esp_log_timestamp() - started));
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (thumb == nullptr) {
        this->failed_[url] = true;
        if (this->failed_.size() > 32) this->failed_.clear();
        continue;
      }
      this->done_[url] = thumb;
      // Keep the wanted ones, then drop the oldest others.
      while (this->done_.size() > THUMBS) {
        auto victim = this->done_.end();
        for (auto it = this->done_.begin(); it != this->done_.end(); ++it) {
          if (std::find(this->want_.begin(), this->want_.end(), it->first) == this->want_.end()) {
            victim = it;
            break;
          }
        }
        if (victim == this->done_.end()) break;
        this->done_.erase(victim);  // LVGL drops its cache entry in Overlay::render
      }
      this->version_++;
    }
  }

  TaskHandle_t task_{nullptr};
  std::mutex mutex_;
  std::vector<std::string> want_;
  std::map<std::string, std::shared_ptr<Thumb>> done_;
  std::map<std::string, bool> failed_;
  uint32_t version_{0};
};

// Where the queue comes from. Set once at boot by v41-app.yaml.
struct Provider {
  std::function<void(int start, int count)> request;     // ask for a page (-1: around the playing track)
  std::function<bool(int index, const Entry &entry)> play;  // start a queue entry
};

class Carousel {
 public:
  // Fonts of the active Orbit theme.
  struct Typography {
    const lv_font_t *title;
    const lv_font_t *caption;
  };

  Model model;
  Thumbs thumbs;
  Provider provider;
  // A browsable queue plays (set by v41-app.yaml every loop pass).
  bool browsable{false};
  // Playing queue index when the knob knows it itself (Sonos Direkt), else -1.
  int playing_hint{-1};
  // The answer pages through the radio list, not a queue (beta.4).
  bool stations{false};
  // Fonts of the active Orbit theme (set at boot).
  std::function<Typography()> fonts;

  bool visible() const { return this->root_ != nullptr && !lv_obj_has_flag(this->root_, LV_OBJ_FLAG_HIDDEN); }
  bool available() const { return this->browsable && this->provider.request; }

  // Swipe on the full-screen cover. False when there is nothing to browse.
  bool open(int delta) {
    if (!this->available()) return false;
    this->thumbs.start();
    this->build_();
    this->model.open(delta, esphome::millis());
    lv_obj_clear_flag(this->root_, LV_OBJ_FLAG_HIDDEN);
    lv_obj_move_foreground(this->root_);
    this->render_();  // at once: the swipe should feel direct
    ESP_LOGI(TAG, "Open at %+d", delta);
    return true;
  }
  void step(int delta) {
    if (this->model.step(delta, esphome::millis())) this->render_();
  }
  void close() {
    this->model.close();
    if (this->root_ != nullptr) lv_obj_add_flag(this->root_, LV_OBJ_FLAG_HIDDEN);
    this->thumbs.want({});
  }
  // Tap: start the browsed track (or just close on the playing one).
  void activate() {
    const int target = this->model.target();
    const Entry *entry = target >= 0 ? this->model.entry(target) : nullptr;
    const bool other = this->model.offset() != 0;
    bool started = false;
    if (other && entry != nullptr && this->provider.play) started = this->provider.play(target, *entry);
    ESP_LOGI(TAG, "Tap on %d (%+d): %s", target, this->model.offset(),
             !other ? "playing track" : started ? "started" : "not started");
    this->close();
  }

  // Provider answers (loop thread).
  void queue(int current, int total, uint32_t generation) {
    if (total <= 0 || current < 0) {  // nothing to browse (radio, empty queue)
      ESP_LOGI(TAG, "No browsable queue");
      this->close();
      return;
    }
    this->model.set_queue(current, total, generation);
    this->dirty_ = true;
  }
  void entry(int index, Entry entry) {
    this->model.put(index, std::move(entry));
    this->dirty_ = true;
  }
  void answered(int start) { this->model.answered(start); }

  // Loop thread, every pass.
  void loop() {
    if (!this->model.is_open()) return;
    const uint32_t now = esphome::millis();
    if (this->model.expired(now) || !this->available()) {
      ESP_LOGI(TAG, "Back to the playing track");
      this->close();
      return;
    }
    int start = 0, count = 0;
    if (this->provider.request && this->model.next_request(&start, &count, now)) this->provider.request(start, count);
    if (this->thumbs.version() != this->thumbs_seen_) {
      this->thumbs_seen_ = this->thumbs.version();
      this->dirty_ = true;
    }
    if (this->dirty_) {
      this->render_();
    }
  }

 private:
  void build_() {
    if (this->root_ != nullptr) return;
    this->root_ = lv_obj_create(lv_layer_top());
    lv_obj_remove_style_all(this->root_);
    lv_obj_set_size(this->root_, 360, 360);
    lv_obj_set_pos(this->root_, 0, 0);
    lv_obj_set_style_bg_color(this->root_, lv_color_black(), 0);
    lv_obj_set_style_bg_opa(this->root_, LV_OPA_COVER, 0);
    // Absorbs LVGL clicks so the cover page below does not react; the
    // touch handler in rotaryknob-s3-ui-core.yaml routes taps and swipes.
    lv_obj_add_flag(this->root_, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_clear_flag(this->root_, LV_OBJ_FLAG_SCROLLABLE);
    const auto box = [this](int x, int y, int side) {
      lv_obj_t *o = lv_obj_create(this->root_);
      lv_obj_remove_style_all(o);
      lv_obj_set_size(o, side, side);
      lv_obj_set_pos(o, x, y);
      lv_obj_set_style_bg_color(o, lv_color_hex(0x1C2230), 0);
      lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
      lv_obj_set_style_radius(o, side / 12, 0);
      lv_obj_clear_flag(o, static_cast<lv_obj_flag_t>(LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE));
      return o;
    };
    const auto image = [this](int x, int y) {
      lv_obj_t *o = lv_image_create(this->root_);
      lv_obj_set_pos(o, x, y);
      lv_obj_clear_flag(o, LV_OBJ_FLAG_CLICKABLE);
      lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
      return o;
    };
    this->slots_[0] = {box(-46, 96, PEEK), image(-46, 96)};
    this->slots_[1] = {box(72, 36, BIG), image(72, 36)};
    this->slots_[2] = {box(310, 96, PEEK), image(310, 96)};
    const auto label = [this](int y, int width, lv_color_t colour) {
      lv_obj_t *o = lv_label_create(this->root_);
      lv_obj_set_width(o, width);
      lv_obj_set_pos(o, (360 - width) / 2, y);
      lv_label_set_long_mode(o, LV_LABEL_LONG_DOT);
      lv_obj_set_style_text_align(o, LV_TEXT_ALIGN_CENTER, 0);
      lv_obj_set_style_text_color(o, colour, 0);
      lv_label_set_text(o, "");
      return o;
    };
    this->caption_ = label(258, 240, lv_color_hex(0x9AA4B8));
    this->title_ = label(280, 250, lv_color_white());
    this->artist_ = label(310, 200, lv_color_hex(0xC8CED8));
  }

  void render_() {
    this->dirty_ = false;
    if (this->root_ == nullptr) return;
    if (this->fonts) {
      const Typography type = this->fonts();
      if (type.caption != nullptr) lv_obj_set_style_text_font(this->caption_, type.caption, 0);
      if (type.caption != nullptr) lv_obj_set_style_text_font(this->artist_, type.caption, 0);
      if (type.title != nullptr) lv_obj_set_style_text_font(this->title_, type.title, 0);
    }
    const int target = this->model.target();
    std::vector<std::string> wanted;
    for (int i = 0; i < 3; i++) {
      const int index = target < 0 ? -1 : target + i - 1;
      const Entry *entry = index >= 0 ? this->model.entry(index) : nullptr;
      Slot &slot = this->slots_[i];
      // Edge slots stay empty beyond the queue.
      const bool exists = target >= 0 && index >= 0 && index < this->model.total();
      if (exists) lv_obj_clear_flag(slot.box, LV_OBJ_FLAG_HIDDEN);
      else lv_obj_add_flag(slot.box, LV_OBJ_FLAG_HIDDEN);
      std::shared_ptr<const Thumb> thumb = entry != nullptr ? this->thumbs.get(entry->art) : nullptr;
      const lv_image_dsc_t *dsc = thumb ? (i == 1 ? &thumb->big : &thumb->peek) : nullptr;
      if (dsc != nullptr) {
        lv_image_set_src(slot.image, dsc);
        lv_obj_clear_flag(slot.image, LV_OBJ_FLAG_HIDDEN);
      } else {
        lv_obj_add_flag(slot.image, LV_OBJ_FLAG_HIDDEN);
      }
      if (slot.shown != nullptr && slot.shown != dsc) lv_image_cache_drop(slot.shown);
      slot.shown = dsc;
      slot.thumb = thumb;  // keeps the pixels alive while LVGL draws them
    }
    // Browsed cover first, then its neighbours, then one further each way.
    for (int extra : {0, 1, -1, 2, -2}) {
      const Entry *entry = target >= 0 ? this->model.entry(target + extra) : nullptr;
      if (entry != nullptr && !entry->art.empty()) wanted.push_back(entry->art);
    }
    this->thumbs.want(wanted);
    const Entry *entry = target >= 0 ? this->model.entry(target) : nullptr;
    lv_label_set_text(this->caption_, caption(this->model.offset(), this->stations).c_str());
    lv_label_set_text(this->title_, entry != nullptr ? entry->title.c_str() : "Lade …");
    lv_label_set_text(this->artist_, entry != nullptr ? entry->artist.c_str() : "");
  }

  struct Slot {
    lv_obj_t *box{nullptr};
    lv_obj_t *image{nullptr};
    const lv_image_dsc_t *shown{nullptr};
    std::shared_ptr<const Thumb> thumb;
  };
  lv_obj_t *root_{nullptr};
  Slot slots_[3];
  lv_obj_t *caption_{nullptr};
  lv_obj_t *title_{nullptr};
  lv_obj_t *artist_{nullptr};
  bool dirty_{false};
  uint32_t thumbs_seen_{0};
};

inline Carousel carousel;

}  // namespace pw_carousel
