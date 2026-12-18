#pragma once
// 4.1 beta.5: weather for Sonos Direkt (no Home Assistant). The S3 asks
// Open-Meteo (no account, no key) every 30 minutes for the place chosen in
// the web interface and fills the same weather values the Bridge sends in
// Music Assistant mode. Runs on core 0, off the LVGL loop.
#include <atomic>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string>

#include <esp_crt_bundle.h>
#include <esp_heap_caps.h>
#include <esp_http_client.h>
#include <esp_log.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "esphome/components/json/json_util.h"
#include "pw_quiet.h"

namespace pw_weather {

static const char *const TAG = "pw_weather";
static constexpr size_t MAX_BYTES = 8 * 1024;
static constexpr uint32_t PERIOD_MS = 30 * 60 * 1000;
static constexpr uint32_t RETRY_MS = 2 * 60 * 1000;

// WMO weather interpretation code -> Home Assistant condition (as the Bridge).
inline const char *condition(int code) {
  if (code == 0) return "sunny";
  if (code <= 2) return "partlycloudy";
  if (code == 3) return "cloudy";
  if (code == 45 || code == 48) return "fog";
  if (code == 65 || code == 82) return "pouring";
  if (code == 66 || code == 67) return "snowy-rainy";
  if ((code >= 71 && code <= 77) || code == 85 || code == 86) return "snowy";
  if (code >= 95) return "lightning-rainy";
  if (code >= 51) return "rainy";
  return "partlycloudy";
}

struct Day {
  bool valid{false};
  float low{0}, high{0}, rain_mm{0};
  int code{0};
};

struct Data {
  bool valid{false};
  float temperature{0};
  int code{0};
  Day days[3];
  float hours[3]{-1, -1, -1};  // rain of the next three hours (mm), -1 unknown
};

// Open-Meteo request for one place; pure, host-testable.
inline std::string url(double lat, double lon) {
  char buffer[400];
  snprintf(buffer, sizeof(buffer),
           "https://api.open-meteo.com/v1/forecast?latitude=%.4f&longitude=%.4f"
           "&current=temperature_2m,weather_code&hourly=precipitation&forecast_hours=3"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum"
           "&forecast_days=3&timezone=auto",
           lat, lon);
  return buffer;
}

// Parses an Open-Meteo answer; false when the essentials are missing.
inline bool parse(const char *text, size_t size, Data *out) {
  JsonDocument doc = esphome::json::parse_json(reinterpret_cast<const uint8_t *>(text), size);
  JsonObjectConst current = doc["current"];
  if (current.isNull() || !current["temperature_2m"].is<float>()) return false;
  Data data;
  data.temperature = current["temperature_2m"].as<float>();
  data.code = current["weather_code"] | 0;
  JsonObjectConst daily = doc["daily"];
  for (int i = 0; i < 3 && !daily.isNull(); i++) {
    if (!daily["temperature_2m_max"][i].is<float>() || !daily["temperature_2m_min"][i].is<float>()) break;
    data.days[i].valid = true;
    data.days[i].high = daily["temperature_2m_max"][i].as<float>();
    data.days[i].low = daily["temperature_2m_min"][i].as<float>();
    data.days[i].rain_mm = daily["precipitation_sum"][i] | 0.0f;
    data.days[i].code = daily["weather_code"][i] | 0;
  }
  JsonArrayConst hourly = doc["hourly"]["precipitation"];
  for (int i = 0; i < 3 && !hourly.isNull() && i < static_cast<int>(hourly.size()); i++) {
    if (hourly[i].is<float>()) data.hours[i] = hourly[i].as<float>();
  }
  data.valid = data.days[0].valid;
  *out = data;
  return data.valid;
}

class Fetcher {
 public:
  // Loop thread: start once (Sonos Direkt only).
  void start() {
    if (this->task_ != nullptr) return;
    xTaskCreatePinnedToCoreWithCaps(&Fetcher::entry_, "pw_weather", 6144, this, 1, &this->task_, 0,
                                    MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  }
  // Loop thread: the place from the settings; a change fetches at once.
  void place(double lat, double lon) {
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (lat == this->lat_ && lon == this->lon_) return;
      this->lat_ = lat;
      this->lon_ = lon;
    }
    if (this->task_ != nullptr) xTaskNotifyGive(this->task_);
  }
  // Loop thread: increments with every new answer.
  uint32_t version() const { return this->version_.load(); }
  Data data() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->data_;
  }
  std::string status() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->status_;
  }

 protected:
  static void entry_(void *arg) { static_cast<Fetcher *>(arg)->run_(); }

  void run_() {
    uint32_t wait = 0;
    for (;;) {
      ulTaskNotifyTake(pdTRUE, wait == 0 ? 0 : pdMS_TO_TICKS(wait));
      pw_quiet::hold();  // beta.13 (PW-FW-009)
      double lat, lon;
      {
        std::lock_guard<std::mutex> lock(this->mutex_);
        lat = this->lat_;
        lon = this->lon_;
      }
      if (lat == 0 && lon == 0) {  // no place chosen yet
        this->note_("kein Ort gewählt");
        wait = PERIOD_MS;
        continue;
      }
      Data data;
      const bool ok = this->fetch_(url(lat, lon), &data);
      if (ok) {
        std::lock_guard<std::mutex> lock(this->mutex_);
        this->data_ = data;
        this->version_++;
      }
      wait = ok ? PERIOD_MS : RETRY_MS;
    }
  }

  bool fetch_(const std::string &address, Data *out) {
    const uint32_t started = esp_log_timestamp();
    esp_http_client_config_t cfg{};
    cfg.url = address.c_str();
    cfg.timeout_ms = 15000;
    cfg.crt_bundle_attach = esp_crt_bundle_attach;
    cfg.buffer_size = 1024;
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (client == nullptr) return false;
    bool ok = false;
    int status = 0;
    size_t used = 0;
    char *text = static_cast<char *>(heap_caps_malloc(MAX_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
    if (text != nullptr && esp_http_client_open(client, 0) == ESP_OK) {
      esp_http_client_fetch_headers(client);
      status = esp_http_client_get_status_code(client);
      while (status == 200 && used < MAX_BYTES) {
        const int n = esp_http_client_read(client, text + used, MAX_BYTES - used);
        if (n <= 0) break;
        used += n;
      }
      ok = status == 200 && used > 0 && used < MAX_BYTES && parse(text, used, out);
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    if (text != nullptr) heap_caps_free(text);
    char line[96];
    snprintf(line, sizeof(line), "%s HTTP %d %u B %u ms", ok ? "Wetter aktiv" : "Fehler", status,
             static_cast<unsigned>(used), static_cast<unsigned>(esp_log_timestamp() - started));
    this->note_(line);
    ESP_LOGW(TAG, "%s", line);
    return ok;
  }

  void note_(const std::string &line) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->status_ = line;
  }

  TaskHandle_t task_{nullptr};
  std::mutex mutex_;
  double lat_{0}, lon_{0};
  Data data_;
  std::atomic<uint32_t> version_{0};
  std::string status_{"bereit"};
};

inline Fetcher fetcher;

}  // namespace pw_weather
