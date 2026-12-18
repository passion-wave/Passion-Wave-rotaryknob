#pragma once
// 4.1 knob catalog and settings on the S3 (steps A3, A6).
//
// The catalog is the only source of approved media (E2). It is kept as its
// canonical JSON text in PSRAM and in NVS (namespace "pw41"); entries are
// materialized only while they are used, so the tight internal heap carries no
// second copy. Rules live in pw_catalog_core.h.

#include <esp_heap_caps.h>
#include <esp_random.h>
#include <mbedtls/sha256.h>
#include "pw_recovery.h"
#include <nvs.h>

#include <algorithm>
#include <cstring>
#include <functional>
#include <mutex>
#include <string>
#include <vector>

#include "esphome/components/json/json_util.h"
#include "esphome/core/log.h"
#include "pw_catalog_core.h"

namespace pw_catalog {

static const char *const CTAG = "pw_catalog";

template<class T> struct PsramAllocator {
  using value_type = T;
  PsramAllocator() = default;
  template<class U> PsramAllocator(const PsramAllocator<U> &) {}
  T *allocate(size_t n) {
    void *p = heap_caps_malloc(n * sizeof(T), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (p == nullptr) p = malloc(n * sizeof(T));
    return static_cast<T *>(p);
  }
  void deallocate(T *p, size_t) { heap_caps_free(p); }
};
template<class T, class U> bool operator==(const PsramAllocator<T> &, const PsramAllocator<U> &) { return true; }
template<class T, class U> bool operator!=(const PsramAllocator<T> &, const PsramAllocator<U> &) { return false; }
using pstring = std::basic_string<char, std::char_traits<char>, PsramAllocator<char>>;

inline bool nvs_read(const char *key, pstring *out) {
  nvs_handle_t h;
  if (nvs_open("pw41", NVS_READONLY, &h) != ESP_OK) return false;
  size_t len = 0;
  bool ok = nvs_get_blob(h, key, nullptr, &len) == ESP_OK && len > 0 && len <= MAX_JSON;
  if (ok) {
    out->resize(len);
    ok = nvs_get_blob(h, key, &(*out)[0], &len) == ESP_OK;
  }
  nvs_close(h);
  return ok;
}

inline bool nvs_write(const char *key, const char *data, size_t len) {
  nvs_handle_t h;
  if (nvs_open("pw41", NVS_READWRITE, &h) != ESP_OK) return false;
  const bool ok = nvs_set_blob(h, key, data, len) == ESP_OK && nvs_commit(h) == ESP_OK;
  nvs_close(h);
  return ok;
}

inline void nvs_erase(const char *key) {
  nvs_handle_t h;
  if (nvs_open("pw41", NVS_READWRITE, &h) != ESP_OK) return;
  nvs_erase_key(h, key);
  nvs_commit(h);
  nvs_close(h);
}

inline Item item_from(JsonObject o) {
  return Item{o["id"] | "", o["kind"] | "", o["title"] | "", o["cover"] | "", o["stream"] | "",
              static_cast<uint8_t>(o["routes"] | 0)};
}

// Builds canonical catalog JSON in PSRAM, one entry at a time. CONFIG_SPIRAM_
// USE_CAPS_ALLOC keeps plain malloc internal, so no list of all entries is
// ever held as std::string objects.
class Writer {
 public:
  Writer() { this->out_ = "{\"v\":1,\"items\":["; }
  // Returns "" or why the entry was refused.
  std::string add(Item item) {
    std::string error = validate(item);
    if (!error.empty()) return error;
    if (this->count_ >= MAX_ITEMS) return "limit";
    const std::string key = "{\"id\":\"" + json_escape(item.id) + "\"";
    if (this->out_.find(key.c_str()) != pstring::npos) return "duplicate";
    if (this->count_++) this->out_.push_back(',');
    append_json(this->out_, item);
    return "";
  }
  pstring finish() { return this->out_ + "]}"; }
  size_t count() const { return this->count_; }

 private:
  pstring out_;
  size_t count_{0};
};

class Store {
 public:
  void load() {
    pstring text;
    int count = 0, rejected = 0;
    if (nvs_read("catalog", &text) && this->replace_(text.data(), text.size(), &count, &rejected, false))
      ESP_LOGI(CTAG, "Catalog loaded: %d entries", count);
  }

  // Replace the whole catalog (import, migration, web save).
  bool replace(const char *data, size_t len, int *count, int *rejected) {
    return this->replace_(data, len, count, rejected, true);
  }

  // Calls f(const Item &) for every entry, in order, one at a time.
  template<class F> void for_each(F f) const {
    pstring copy;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      copy = this->json_;
    }
    if (copy.empty()) return;
    JsonDocument doc = esphome::json::parse_json(reinterpret_cast<const uint8_t *>(copy.data()), copy.size());
    for (JsonObject o : doc["items"].as<JsonArray>()) {
      Item item = item_from(o);
      if (validate(item).empty()) f(item);
    }
  }

  bool add(const Item &item, std::string *error) {
    Writer w;
    this->for_each([&](const Item &existing) { w.add(existing); });
    *error = w.add(item);
    return error->empty() && this->commit_(w, true);
  }

  // Appends several entries with one write. Duplicates and invalid entries
  // count as skipped; false only when nothing could be stored.
  bool add_all(const std::vector<Item> &items, int *added, int *skipped) {
    *added = *skipped = 0;
    Writer w;
    this->for_each([&](const Item &existing) { w.add(existing); });
    for (const Item &item : items) {
      if (w.add(item).empty()) (*added)++;
      else (*skipped)++;
    }
    return *added == 0 || this->commit_(w, true);
  }

  bool remove(const std::string &id) {
    Writer w;
    bool found = false;
    this->for_each([&](const Item &existing) {
      if (existing.id == id) found = true;
      else w.add(existing);
    });
    return found && this->commit_(w, true);
  }

  // Move an entry by `delta` places within the list.
  bool move(const std::string &id, int delta) {
    int index = -1, n = 0;
    this->for_each([&](const Item &existing) {
      if (existing.id == id) index = n;
      n++;
    });
    if (index < 0) return false;
    const int target = std::max(0, std::min(n - 1, index + delta));
    if (target == index) return false;
    // Order of old indices after the move; then write entries in that order.
    std::vector<int> order;
    for (int i = 0; i < n; i++)
      if (i != index) order.push_back(i);
    order.insert(order.begin() + target, index);
    Writer w;
    for (int want : order) {
      int i = 0;
      this->for_each([&](const Item &existing) {
        if (i++ == want) w.add(existing);
      });
    }
    return this->commit_(w, true);
  }

  std::string json() const {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->json_.empty() ? std::string("{\"v\":1,\"items\":[]}") : std::string(this->json_.c_str());
  }
  uint32_t version() const { return this->version_; }
  size_t size() const { return this->size_; }
  bool empty() const { return this->size_ == 0; }

 private:
  bool replace_(const char *data, size_t len, int *count, int *rejected, bool persist) {
    *count = *rejected = 0;
    if (len == 0 || len > MAX_JSON) return false;
    JsonDocument doc = esphome::json::parse_json(reinterpret_cast<const uint8_t *>(data), len);
    JsonArray array = doc["items"].as<JsonArray>();
    if (array.isNull()) return false;
    Writer w;
    for (JsonObject o : array) {
      if (!w.add(item_from(o)).empty()) (*rejected)++;
    }
    *count = static_cast<int>(w.count());
    return this->commit_(w, persist);
  }

  bool commit_(Writer &w, bool persist) {
    pstring text = w.finish();
    if (persist && !nvs_write("catalog", text.data(), text.size())) {
      ESP_LOGW(CTAG, "Catalog not saved (NVS)");
      return false;
    }
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->json_ = std::move(text);
    this->size_ = w.count();
    this->version_++;
    return true;
  }

  mutable std::mutex mutex_;
  pstring json_;
  size_t size_{0};
  uint32_t version_{0};
};

inline Store store;

// ------------------------------------------------------------- settings --

enum class Mode : uint8_t { SONOS = 0, MUSIC_ASSISTANT = 1 };

struct Settings {
  Mode mode{Mode::SONOS};
  std::string speaker_uuid;  // RINCON_...
  std::string speaker_name;
  uint32_t spotify_sn{0};    // Sonos Spotify account index (learned)
  std::string pin_hash;      // hex SHA-256 of salt + PIN, empty = no PIN yet
  std::string pin_salt;
  std::string recovery_hash;  // hex SHA-256 of salt + recovery code, empty = none yet
  std::string recovery_salt;
  std::string spotify_client_id;
  // beta.5: weather place for Sonos Direkt (web interface, Open-Meteo).
  std::string weather_place;
  double weather_lat{0}, weather_lon{0};
  uint32_t version{0};
  bool saved{false};  // settings exist in NVS (else defaults, see v41-app.yaml)
  // beta.13 (PW-WEB-004): the owner chose the operating mode on the page.
  // False on a new or reset knob; settings saved before beta.13 count as chosen.
  bool mode_chosen{false};

  bool configured() const {
    return mode == Mode::MUSIC_ASSISTANT || !speaker_uuid.empty();
  }
  const char *mode_name() const { return mode == Mode::SONOS ? "sonos" : "music_assistant"; }

  void load() {
    pstring text;
    if (!nvs_read("settings", &text)) return;
    this->saved = true;
    JsonDocument doc = esphome::json::parse_json(reinterpret_cast<const uint8_t *>(text.data()), text.size());
    this->mode = std::strcmp(doc["mode"] | "sonos", "music_assistant") == 0 ? Mode::MUSIC_ASSISTANT : Mode::SONOS;
    this->mode_chosen = doc["mode_chosen"] | true;
    this->speaker_uuid = doc["speaker_uuid"] | "";
    this->speaker_name = doc["speaker_name"] | "";
    this->spotify_sn = doc["sn"] | 0;
    this->pin_hash = doc["pin_hash"] | "";
    this->pin_salt = doc["pin_salt"] | "";
    this->recovery_hash = doc["recovery_hash"] | "";
    this->recovery_salt = doc["recovery_salt"] | "";
    this->spotify_client_id = doc["spotify_client_id"] | "";
    this->weather_place = doc["weather_place"] | "";
    this->weather_lat = doc["weather_lat"] | 0.0;
    this->weather_lon = doc["weather_lon"] | 0.0;
    this->version++;
  }

  bool save() {
    // Also runs on the web server task (4 KB stack): short statements only,
    // see Handler::status_() in pw_web.h.
    std::string text;
    text.reserve(512);
    const auto field = [&text](const char *key, const std::string &value, bool quoted) {
      text += text.empty() ? "{\"" : ",\"";
      text += key;
      text += quoted ? "\":\"" : "\":";
      text += value;
      if (quoted) text += '"';
    };
    field("mode", this->mode_name(), true);
    field("mode_chosen", this->mode_chosen ? "true" : "false", false);
    field("speaker_uuid", json_escape(this->speaker_uuid), true);
    field("speaker_name", json_escape(this->speaker_name), true);
    field("sn", std::to_string(this->spotify_sn), false);
    field("pin_hash", this->pin_hash, true);
    field("pin_salt", this->pin_salt, true);
    field("recovery_hash", this->recovery_hash, true);
    field("recovery_salt", this->recovery_salt, true);
    field("spotify_client_id", json_escape(this->spotify_client_id), true);
    field("weather_place", json_escape(this->weather_place), true);
    field("weather_lat", coordinate_(this->weather_lat), false);
    field("weather_lon", coordinate_(this->weather_lon), false);
    text += '}';
    this->version++;
    this->saved = true;
    return nvs_write("settings", text.data(), text.size());
  }

  static std::string coordinate_(double value) {
    char buffer[24];
    snprintf(buffer, sizeof(buffer), "%.4f", value);
    return buffer;
  }

  static std::string hex_(const uint8_t *data, size_t len) {
    static const char *const H = "0123456789abcdef";
    std::string out;
    for (size_t i = 0; i < len; i++) {
      out += H[data[i] >> 4];
      out += H[data[i] & 15];
    }
    return out;
  }

  static std::string hash_(const std::string &salt, const std::string &pin) {
    uint8_t digest[32];
    const std::string input = salt + ":" + pin;
    mbedtls_sha256(reinterpret_cast<const unsigned char *>(input.data()), input.size(), digest, 0);
    return hex_(digest, sizeof(digest));
  }

  static std::string random_hex(size_t bytes) {
    std::vector<uint8_t> buf(bytes);
    esp_fill_random(buf.data(), buf.size());
    return hex_(buf.data(), buf.size());
  }

  void set_pin(const std::string &pin) {
    this->pin_salt = random_hex(8);
    this->pin_hash = hash_(this->pin_salt, pin);
  }
  bool check_pin(const std::string &pin) const {
    return !this->pin_hash.empty() && hash_(this->pin_salt, pin) == this->pin_hash;
  }

  // New recovery code for the parents; the knob keeps only its hash. The
  // caller saves and shows the returned code exactly once.
  std::string new_recovery_code() {
    uint8_t random[pw_recovery::RANDOM_BYTES];
    esp_fill_random(random, sizeof(random));
    const std::string code = pw_recovery::format(random, sizeof(random));
    this->recovery_salt = random_hex(8);
    this->recovery_hash = hash_(this->recovery_salt, pw_recovery::normalize(code));
    return code;
  }
  bool check_recovery(const std::string &typed) const {
    const std::string code = pw_recovery::normalize(typed);
    return !this->recovery_hash.empty() && !code.empty() &&
           hash_(this->recovery_salt, code) == this->recovery_hash;
  }
};

inline Settings settings;

}  // namespace pw_catalog
