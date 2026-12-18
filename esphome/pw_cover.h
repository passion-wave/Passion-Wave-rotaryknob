#pragma once
// 4.1 Sonos Direkt: fetch and decode cover art off the ESPHome loop.
//
// online_image opens its connection synchronously in the loop and decodes
// pixel by pixel there. Sonos answered /getaa for an uncached Spotify cover
// after 13 s, and a 640 px cover took 2.5 s to decode: the loop stalled and
// the task watchdog restarted the knob (progress log step 23). This task
// downloads the JPEG into PSRAM and decodes it on core 0 straight to the two
// sizes Orbit draws (368 px screensaver, 124 px media page), RGB565.
// JPEG (Sonos, Spotify) and PNG (many radio station logos).

#include <JPEGDEC.h>
#include "pw_quiet.h"
#include <pngle.h>
#include <esp_crt_bundle.h>
#include <esp_heap_caps.h>
#include <esp_http_client.h>
#include <freertos/FreeRTOS.h>
#include <freertos/idf_additions.h>
#include <freertos/task.h>
#include <lvgl.h>

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <new>
#include <string>

#include "esphome/core/log.h"

namespace pw_cover {

static constexpr const char *TAG = "pw_cover";
static constexpr size_t MAX_BYTES = 320 * 1024;
static constexpr int TIMEOUT_MS = 20000;
static constexpr int LARGE = 368;
static constexpr int SMALL = 124;

// One decoded cover. Owned through shared_ptr: the loop keeps the frame
// Orbit draws alive while the task already decodes the next one.
struct Frame {
  lv_image_dsc_t large{}, small{};
  uint16_t *large_px{nullptr}, *small_px{nullptr};
  std::string url;

  Frame() = default;
  Frame(const Frame &) = delete;
  Frame &operator=(const Frame &) = delete;
  ~Frame() {
    heap_caps_free(this->large_px);
    heap_caps_free(this->small_px);
  }
  bool allocate() {
    this->large_px = static_cast<uint16_t *>(heap_caps_malloc(LARGE * LARGE * 2, MALLOC_CAP_SPIRAM));
    this->small_px = static_cast<uint16_t *>(heap_caps_malloc(SMALL * SMALL * 2, MALLOC_CAP_SPIRAM));
    if (this->large_px == nullptr || this->small_px == nullptr) return false;
    describe_(&this->large, this->large_px, LARGE);
    describe_(&this->small, this->small_px, SMALL);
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

// Nearest-neighbour sampling of the centred square of the decoded picture
// into a `target` px square, block by block as JPEGDEC hands the pixels out.
struct Sampler {
  uint16_t *out;
  int side;  // square edge in the (scaled) decoded picture
  int left;  // crop offsets in the decoded picture
  int top;
  int target{LARGE};
};

inline int draw_block(JPEGDRAW *block) {
  const auto *s = static_cast<const Sampler *>(block->pUser);
  const int target = s->target;
  for (int ty = 0; ty < target; ty++) {
    const int sy = s->top + ty * s->side / target;
    if (sy < block->y) continue;
    if (sy >= block->y + block->iHeight) break;
    const uint16_t *row = block->pPixels + (sy - block->y) * block->iWidth;
    for (int tx = 0; tx < target; tx++) {
      const int sx = s->left + tx * s->side / target;
      if (sx < block->x) continue;
      if (sx >= block->x + block->iWidthUsed) break;
      s->out[ty * target + tx] = row[sx - block->x];
    }
  }
  return 1;
}

// PNG: pngle hands out single pixels (or blocks while interlaced). Each
// covers the target pixels whose nearest source pixel it is; transparency is
// composited onto black, the Orbit background.
inline int target_first(int k, int side, int target) { return k <= 0 ? 0 : (k * target + side - 1) / side; }

inline void png_init(pngle_t *png, uint32_t w, uint32_t h) {
  auto *s = static_cast<Sampler *>(pngle_get_user_data(png));
  s->side = static_cast<int>(std::min(w, h));
  s->left = static_cast<int>(w - s->side) / 2;
  s->top = static_cast<int>(h - s->side) / 2;
}

inline void png_draw(pngle_t *png, uint32_t x, uint32_t y, uint32_t w, uint32_t h, const uint8_t rgba[4]) {
  const auto *s = static_cast<const Sampler *>(pngle_get_user_data(png));
  if (s->side <= 0) return;
  const int t = s->target;
  const int x0 = target_first(static_cast<int>(x) - s->left, s->side, t);
  const int x1 = std::min(t, target_first(static_cast<int>(x + w) - s->left, s->side, t));
  const int y0 = target_first(static_cast<int>(y) - s->top, s->side, t);
  const int y1 = std::min(t, target_first(static_cast<int>(y + h) - s->top, s->side, t));
  const uint32_t a = rgba[3];
  const uint16_t color = static_cast<uint16_t>(((rgba[0] * a / 255) >> 3) << 11 | ((rgba[1] * a / 255) >> 2) << 5 |
                                               ((rgba[2] * a / 255) >> 3));
  for (int ty = y0; ty < y1; ty++)
    for (int tx = x0; tx < x1; tx++) s->out[ty * t + tx] = color;
}

// Box filter from a `from` px square to a `to` px square (124 px from
// 368 px: the covering 3x3 block). Smoother than sampling the source again.
inline void shrink(const uint16_t *large, uint16_t *small, int from = LARGE, int to = SMALL) {
  for (int y = 0; y < to; y++) {
    for (int x = 0; x < to; x++) {
      const int x0 = x * from / to, x1 = std::max(x0 + 1, (x + 1) * from / to);
      const int y0 = y * from / to, y1 = std::max(y0 + 1, (y + 1) * from / to);
      uint32_t r = 0, g = 0, b = 0, n = 0;
      for (int yy = y0; yy < y1; yy++) {
        for (int xx = x0; xx < x1; xx++) {
          const uint16_t p = large[yy * from + xx];
          r += p >> 11;
          g += (p >> 5) & 0x3F;
          b += p & 0x1F;
          n++;
        }
      }
      small[y * to + x] = static_cast<uint16_t>(((r / n) << 11) | ((g / n) << 5) | (b / n));
    }
  }
}

class Fetcher {
 public:
  // Loop thread, once. The stack lives in PSRAM: the task never writes flash.
  void start() {
    if (this->task_ != nullptr) return;
    xTaskCreatePinnedToCoreWithCaps(&Fetcher::entry_, "pw_cover", 8192, this, 1, &this->task_, 0,
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  }

  // Loop thread: the cover that should be shown ("" for none).
  void want(const std::string &url) {
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (url == this->want_) return;
      this->want_ = url;
    }
    if (this->task_ != nullptr) xTaskNotifyGive(this->task_);
  }

  // Loop thread: last download/decode result for the HA diagnostic sensor
  // "S3 Cover Status" (4.1 beta.5: MA covers are checked without serial).
  std::string status() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->status_;
  }

  // Loop thread: the decoded cover for the wanted URL, nullptr while none.
  std::shared_ptr<const Frame> frame() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->frame_ == nullptr || this->want_.empty() || this->frame_->url != this->want_) return nullptr;
    return this->frame_;
  }

 public:
  // Shared with the cover carousel (pw_carousel.h).
  static uint8_t *download(const std::string &url, size_t *size) { return download_(url, size, nullptr); }
  // Decodes JPEG or PNG into a `target` px square (RGB565, centred crop).
  static bool decode(uint8_t *data, size_t size, uint16_t *out, int target) {
    int width = 0, height = 0;
    const bool png = size > 8 && memcmp(data, "\x89PNG", 4) == 0;
    return png ? decode_png_(data, size, out, &width, &height, target)
               : decode_jpeg_(data, size, out, &width, &height, target);
  }

 protected:
  static void entry_(void *arg) { static_cast<Fetcher *>(arg)->run_(); }

  void run_() {
    for (;;) {
      ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
      pw_quiet::hold();  // beta.13 (PW-FW-009)
      std::string url;
      {
        std::lock_guard<std::mutex> lock(this->mutex_);
        url = this->want_;
        // Back to the cover already decoded (the URL was briefly empty).
        if (this->frame_ != nullptr && this->frame_->url == url) continue;
      }
      if (url.empty()) continue;
      this->note_("lade " + url.substr(0, 60));
      size_t size = 0;
      uint8_t *jpeg = nullptr;
      // 4.1 beta.4: Music Assistant covers come this way too; a busy image
      // proxy or a Wi-Fi hiccup must not leave the track without a cover
      // until the next song. Up to three tries while the URL stays wanted.
      for (int attempt = 0; attempt < 3 && jpeg == nullptr; attempt++) {
        if (attempt > 0) {
          vTaskDelay(pdMS_TO_TICKS(2000 * attempt));
          std::lock_guard<std::mutex> lock(this->mutex_);
          if (this->want_ != url) break;
        }
        const uint32_t started = esp_log_timestamp();
        int http = 0;
        jpeg = this->download_(url, &size, &http);
        char line[96];
        snprintf(line, sizeof(line), "%s HTTP %d %u B %u ms (Versuch %d)", jpeg ? "geladen" : "Fehler", http,
                 static_cast<unsigned>(size), static_cast<unsigned>(esp_log_timestamp() - started), attempt + 1);
        this->note_(line);
      }
      if (jpeg == nullptr) continue;  // keep the previous picture
      const uint32_t decode_started = esp_log_timestamp();
      std::shared_ptr<Frame> frame = this->decode_(jpeg, size);
      heap_caps_free(jpeg);
      {
        char line[96];
        snprintf(line, sizeof(line), "%s %u B decode=%u ms", frame ? "Cover aktiv" : "nicht dekodierbar",
                 static_cast<unsigned>(size), static_cast<unsigned>(esp_log_timestamp() - decode_started));
        this->note_(line);
      }
      if (frame == nullptr) continue;
      frame->url = url;
      std::lock_guard<std::mutex> lock(this->mutex_);
      this->frame_ = frame;
    }
  }

  std::shared_ptr<Frame> decode_(uint8_t *data, size_t size) {
    const uint32_t started = esp_log_timestamp();
    auto frame = std::make_shared<Frame>();
    if (!frame->allocate()) return nullptr;
    memset(frame->large_px, 0, LARGE * LARGE * 2);
    const bool png = size > 8 && memcmp(data, "\x89PNG", 4) == 0;
    int width = 0, height = 0;
    const bool ok = png ? decode_png_(data, size, frame->large_px, &width, &height)
                        : decode_jpeg_(data, size, frame->large_px, &width, &height);
    if (ok) shrink(frame->large_px, frame->small_px);
    ESP_LOGW(TAG, "Cover %s: %s %dx%d after %u ms", ok ? "decoded" : "not decodable", png ? "PNG" : "JPEG", width,
             height, static_cast<unsigned>(esp_log_timestamp() - started));
    return ok ? frame : nullptr;
  }

  static bool decode_jpeg_(uint8_t *data, size_t size, uint16_t *out, int *width, int *height, int target = LARGE) {
    // JPEGDEC is ~25 KB: PSRAM, never the small internal heap.
    void *memory = heap_caps_malloc(sizeof(JPEGDEC), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (memory == nullptr) return false;
    auto *decoder = new (memory) JPEGDEC();
    bool ok = decoder->openRAM(data, static_cast<int>(size), &draw_block) != 0;
    if (ok) {
      *width = decoder->getWidth();
      *height = decoder->getHeight();
      // Largest JPEG scale that still leaves at least `target` px.
      int scale = 1;
      while (scale < 8 && std::min(*width, *height) / (scale * 2) >= target) scale *= 2;
      const int options = scale == 8   ? JPEG_SCALE_EIGHTH
                          : scale == 4 ? JPEG_SCALE_QUARTER
                          : scale == 2 ? JPEG_SCALE_HALF
                                       : 0;
      const int w = *width / scale, h = *height / scale, side = std::min(w, h);
      Sampler sampler{out, side, (w - side) / 2, (h - side) / 2, target};
      decoder->setPixelType(RGB565_LITTLE_ENDIAN);  // as ESPHome's images for LVGL
      decoder->setUserPointer(&sampler);
      ok = side > 0 && decoder->decode(0, 0, options) != 0;
      decoder->close();
    }
    decoder->~JPEGDEC();
    heap_caps_free(memory);
    return ok;
  }

  static bool decode_png_(const uint8_t *data, size_t size, uint16_t *out, int *width, int *height, int target = LARGE) {
    pngle_t *png = pngle_new();  // its inflate window lands in PSRAM (malloc >= 4 KB)
    if (png == nullptr) return false;
    Sampler sampler{out, 0, 0, 0, target};
    pngle_set_user_data(png, &sampler);
    pngle_set_init_callback(png, &png_init);
    pngle_set_draw_callback(png, &png_draw);
    size_t used = 0;
    while (used < size) {
      const int n = pngle_feed(png, data + used, size - used);
      if (n <= 0) break;
      used += n;
    }
    *width = static_cast<int>(pngle_get_width(png));
    *height = static_cast<int>(pngle_get_height(png));
    pngle_destroy(png);
    return used == size && sampler.side > 0;
  }

  void note_(const std::string &line) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->status_ = line;
  }

  static uint8_t *download_(const std::string &url, size_t *size, int *http) {
    const uint32_t started = esp_log_timestamp();
    esp_http_client_config_t cfg{};
    cfg.url = url.c_str();
    cfg.timeout_ms = TIMEOUT_MS;
    cfg.crt_bundle_attach = esp_crt_bundle_attach;
    cfg.buffer_size = 2048;
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (client == nullptr) return nullptr;
    uint8_t *data = nullptr;
    int status = 0;
    int64_t length = 0;
    for (int redirects = 0; redirects < 4; redirects++) {
      if (esp_http_client_open(client, 0) != ESP_OK) break;
      length = esp_http_client_fetch_headers(client);
      status = esp_http_client_get_status_code(client);
      if (status < 300 || status >= 400 || esp_http_client_set_redirection(client) != ESP_OK) break;
      esp_http_client_close(client);
    }
    size_t used = 0;
    if (status == 200 && length >= 0 && static_cast<size_t>(length) <= MAX_BYTES) {
      const size_t capacity = length > 0 ? static_cast<size_t>(length) : MAX_BYTES;
      data = static_cast<uint8_t *>(heap_caps_malloc(capacity, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
      while (data != nullptr && used < capacity) {
        const int n = esp_http_client_read(client, reinterpret_cast<char *>(data) + used, capacity - used);
        if (n <= 0) break;
        used += n;
      }
      // Only JPEG (FF D8) and PNG (89 'PNG') reach the decoders.
      const bool known = used >= 4 && ((data[0] == 0xFF && data[1] == 0xD8) || memcmp(data, "\x89PNG", 4) == 0);
      if (data != nullptr && (!known ||
                              (length > 0 && used != static_cast<size_t>(length)))) {
        heap_caps_free(data);
        data = nullptr;
      }
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    ESP_LOGW(TAG, "Cover %s: HTTP %d, %u bytes after %u ms", data != nullptr ? "fetched" : "failed", status,
             static_cast<unsigned>(used), static_cast<unsigned>(esp_log_timestamp() - started));
    *size = used;
    if (http != nullptr) *http = status;
    return data;
  }

  TaskHandle_t task_{nullptr};
  std::mutex mutex_;
  std::string want_;
  std::shared_ptr<Frame> frame_;
  std::string status_{"bereit"};
};

inline Fetcher fetcher;

// Loop thread: the full-screen cover (page 6) shows this 368 px frame; set
// together with Orbit's cover in v41-app.yaml, nullptr while none.
inline const lv_image_dsc_t *shown_large = nullptr;
inline const lv_image_dsc_t *shown_small = nullptr;

}  // namespace pw_cover
