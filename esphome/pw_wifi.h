#pragma once
// 4.1 beta.9: remembered Wi-Fi networks on both chips (ESPHome side).
//
// pw_wifi_core.h holds the book and its rules. This file connects it to
// ESPHome's Wi-Fi component, the preferences and the UART link:
//
//  * boot()   before Wi-Fi starts: load the book, take over a network that
//             ESPHome saved itself (Improv, older firmware) and hand every
//             remembered network to ESPHome, which then joins whichever is
//             in range.
//  * loop()   learn the network ESPHome joined (Improv, web page), give the
//             full list back to ESPHome when it stays offline, and keep the
//             other chip's book equal over the link.
//  * the web page (S3) asks through request_*(); the HTTP thread never
//             touches the Wi-Fi component itself.

#include <atomic>
#include <mutex>
#include <string>
#include <vector>

#include <esp_event.h>
#include <esp_wifi.h>

#include "dual_mcu_link.h"
#include "esphome/components/wifi/wifi_component.h"
#include "esphome/core/application.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"
#include "esphome/core/preferences.h"
#include "pw_wifi_core.h"
#ifdef USE_CAPTIVE_PORTAL
#include "esphome/components/captive_portal/captive_portal.h"
#endif

namespace pw_wifi {

static const char *const TAG = "pw_wifi";
// ESPHome stores an Improv/captive-portal network under this key while no
// network is compiled in (wifi_component.cpp), otherwise under the build hash.
// Wi-Fi events are rare and needed in field logs: logged as warnings (the S3
// logs WARN and above).
constexpr uint32_t ESPHOME_SAVED_KEY = 88491487UL;

struct Snapshot {
  bool connected{false};
  bool ap_active{false};
  std::string ssid;           // joined network
  std::string ip;
  std::string ap_ssid, ap_password;
  std::vector<Network> saved;  // live networks, newest first (passwords stay here)
  std::string scan_json{"[]"};
  std::string attempt_ssid;
  std::string attempt{"idle"};  // idle, connecting, connected, failed
  std::string reason;           // failed: password, not_found, no_address, other
  bool holding_ap{false};       // connected; the setup access point still shows the result
  bool failed_recently{false};
  bool peer_seen{false}, peer_same{false}, peer_connected{false};
  uint8_t peer_live{0};
  uint32_t digest{0};
  Prompt prompt{Prompt::NONE};
  std::string last_ssid;  // for "<network> not found"
};

class Manager {
 public:
  // ---- ESPHome loop thread ----

  // on_boot with a priority above Wi-Fi (250).
  void boot() {
    this->pref_ = esphome::global_preferences->make_preference<Book::Blob>(esphome::fnv1_hash("pw_wifi_book_v1"), true);
    auto *blob = new Book::Blob();  // ~1.2 KB, keep it off the stack
    const bool loaded = this->pref_.load(blob) && this->book_.from_blob(*blob);
    delete blob;
    // Networks ESPHome saved itself: the legacy key (Improv on an empty
    // chip, every knob up to beta.8) only once, the build key every time
    // (Improv on a chip that already had networks).
    bool changed = false;
    if (!loaded) changed |= this->adopt_(ESPHOME_SAVED_KEY);
    changed |= this->adopt_(esphome::App.get_config_version_hash());
    // ESPHome would replace the whole list with that one saved network at
    // start. An entry of another size makes its load fail (length check).
    this->invalidate_build_key_();
    if (changed) this->save_();
    auto *wifi = esphome::wifi::global_wifi_component;
    if (wifi == nullptr) return;
    if (wifi->has_sta()) {
      // A maintainer profile with a compiled-in network keeps its list.
      ESP_LOGW(TAG, "Compiled network present; remembered networks are not applied");
      this->compiled_ = true;
    } else if (!this->book_.empty()) {
      this->apply_(false);
    }
    this->booted_ms_ = esphome::millis();
    ESP_LOGW(TAG, "%u networks remembered (digest %08x)", static_cast<unsigned>(this->book_.live_count()),
             static_cast<unsigned>(this->book_.digest()));
  }

  // Every 500 ms. link_up: the other chip answers on the UART.
  void loop(bool link_up) {
    auto *wifi = esphome::wifi::global_wifi_component;
    if (wifi == nullptr) return;
    const uint32_t now = esphome::millis();
    this->watch_events_();
    this->take_requests_(wifi, now);
    const bool disabled = wifi->is_disabled();
    const bool connected = !disabled && wifi->is_connected();

    if (connected) {
      const auto sta = wifi->get_sta();
      const std::string ssid(sta.get_ssid().c_str(), sta.get_ssid().size());
      const std::string password(sta.get_password().c_str(), sta.get_password().size());
      if (!this->was_connected_) {
        ESP_LOGW(TAG, "Joined '%s'", ssid.c_str());
        if (this->attempt_ == Attempt::CONNECTING || this->setup_seen_) this->joined_ms_ = now;
        if (this->attempt_ == Attempt::CONNECTING) {
          this->attempt_ = Attempt::CONNECTED;
          this->watch_.succeed();
        }
        this->setup_seen_ = false;
      }
      if (!ssid.empty() && !this->compiled_ && this->sim_until_ == 0 && this->book_.remember(ssid, password)) {
        ESP_LOGW(TAG, "Remembering '%s' (%u networks)", ssid.c_str(), static_cast<unsigned>(this->book_.live_count()));
        this->save_();
        this->invalidate_build_key_();
        this->sync_due_ = true;
      }
      if (!ssid.empty()) this->last_ssid_ = ssid;
      this->offline_since_ = 0;
    } else {
      if (this->was_connected_ || this->offline_since_ == 0) this->offline_since_ = now;
      if (wifi->is_ap_active()) this->setup_seen_ = true;
      // A network ESPHome got from elsewhere (Improv) that is not in the book.
      const auto sta = wifi->get_sta();
      const std::string selected(sta.get_ssid().c_str(), sta.get_ssid().size());
      if (!selected.empty() && !this->book_.has(selected)) this->active_digest_ = 0;
    }
    this->was_connected_ = connected;
    const bool ap = wifi->is_ap_active();
    if (ap != this->was_ap_) {
      ESP_LOGW(TAG, "Setup access point %s", ap ? "on" : "off");
      this->was_ap_ = ap;
    }

    // Web page: a network that refused the knob or did not answer in time.
    if (this->attempt_ == Attempt::CONNECTING) {
      const Failure failure = this->watch_.poll(now);
      if (failure != Failure::NONE) {
        this->reason_ = failure_name(failure);
        ESP_LOGW(TAG, "'%s' did not connect (%s)", this->attempt_ssid_.c_str(), this->reason_.c_str());
        this->attempt_ = Attempt::FAILED;
        this->failed_ms_ = now;
        this->active_digest_ = 0;  // back to the remembered networks
      }
    }
    this->hold_ap_(wifi, connected, now);
    // Test hook: the simulated outage ends.
    if (this->sim_until_ != 0 && static_cast<int32_t>(now - this->sim_until_) >= 0) {
      ESP_LOGW(TAG, "Simulated outage over: remembered networks again");
      this->sim_until_ = 0;
      this->sim_empty_ = false;
      this->active_digest_ = 0;
      this->rebuild_ms_ = 0;
    }
    // Offline with a list that is not the remembered one (a single network
    // from Improv or the page, or new networks from the other chip): give
    // ESPHome every remembered network again.
    if (!connected && !disabled && !this->compiled_ && this->sim_until_ == 0 &&
        this->attempt_ != Attempt::CONNECTING && !this->book_.empty() &&
        this->active_digest_ != this->book_.live_digest() && this->offline_since_ != 0 &&
        now - this->offline_since_ > REBUILD_AFTER_MS && now - this->rebuild_ms_ > REBUILD_AFTER_MS) {
      this->rebuild_ms_ = now;
      this->apply_(true);
    }

    this->reopen_ap_(wifi, connected, disabled, now);
    this->link_(link_up, connected, wifi->is_ap_active(), now);
    this->publish_(wifi, connected, now);
  }

  // Wi-Fi's on_connect: ESPHome has just switched the setup access point off.
  // The phone on it is still waiting for the result, so it returns at once.
  void on_connect() {
    // loop() may have seen the connection first.
    const bool just_joined = this->attempt_ == Attempt::CONNECTED && esphome::millis() - this->joined_ms_ < 3000;
    if (this->compiled_ || (this->attempt_ != Attempt::CONNECTING && !just_joined)) return;
    if (esp_wifi_set_mode(WIFI_MODE_APSTA) != ESP_OK) return;
    this->hold_until_ = esphome::millis() + HOLD_AP_MS;
    if (this->hold_until_ == 0) this->hold_until_ = 1;
    start_portal_();
    ESP_LOGW(TAG, "Setup access point stays on to show the result");
  }

  // The phone is done with the setup access point (page button or a tap on
  // the display).
  void request_finish() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->finish_requested_ = true;
  }

  // A WIFI_SYNC or WIFI_NETWORK frame from the other chip.
  void on_frame(dual_mcu::MessageType type, const uint8_t *data, size_t size) {
    const uint32_t now = esphome::millis();
    if (type == dual_mcu::MessageType::WIFI_SYNC) {
      Sync sync;
      if (!decode_sync(data, size, &sync)) return;
      this->peer_ = sync;
      this->peer_ms_ = now;
      this->peer_seen_ = true;
      if (sync.digest != this->book_.digest() && now - this->pushed_ms_ > PUSH_GAP_MS) this->push_due_ = true;
    } else if (type == dual_mcu::MessageType::WIFI_NETWORK) {
      Network n;
      if (!decode_network(data, size, &n)) return;
      if (this->book_.merge(n)) {
        ESP_LOGW(TAG, "%s '%s' from the other chip", n.deleted ? "Forgetting" : "Remembering", n.ssid.c_str());
        this->save_due_ms_ = now + 1500;  // one flash write for a burst of frames
        this->sync_due_ = true;
      }
    }
  }

  // Test hook (API action): Wi-Fi lost for `seconds`, or with empty=true as
  // if the chip had never been set up. The book itself is not touched.
  void simulate(int seconds, bool empty) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->sim_request_ = std::max(10, std::min(seconds, 900));
    this->sim_request_empty_ = empty;
  }

  // ---- HTTP thread (web page) ----

  void request_connect(const std::string &ssid, const std::string &password) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->requests_.push_back({Request::CONNECT, ssid, password});
    this->touched_ms_ = esphome::millis();
  }
  void request_remember(const std::string &ssid, const std::string &password) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->requests_.push_back({Request::REMEMBER, ssid, password});
  }
  void request_forget(const std::string &ssid) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->requests_.push_back({Request::FORGET, ssid, ""});
  }
  // The setup page is open: the knob stays awake.
  void touch() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->touched_ms_ = esphome::millis();
  }
  bool touched_recently() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->touched_ms_ != 0 && esphome::millis() - this->touched_ms_ < 30000;
  }
  Snapshot snapshot() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->snapshot_;
  }

 private:
  static constexpr uint32_t REBUILD_AFTER_MS = 30000;
  static constexpr uint32_t SYNC_EVERY_MS = 10000;
  static constexpr uint32_t PUSH_GAP_MS = 4000;
  static constexpr uint32_t PEER_TIMEOUT_MS = 35000;
  static constexpr uint32_t REOPEN_AP_AFTER_MS = 70000;  // ESPHome's own fallback comes at 60 s

  enum class Attempt : uint8_t { IDLE, CONNECTING, CONNECTED, FAILED };
  struct Request {
    enum Kind : uint8_t { CONNECT, REMEMBER, FORGET } kind;
    std::string ssid, password;
  };

  // ESPHome 2026.7 builds its fallback access point once per boot
  // (ap_setup_ is never reset): after one outage and a reconnect, a second
  // outage opened no access point and the knob could not be set up again.
  // The access point configuration and its DHCP server stay with ESP-IDF, so
  // switching the radio back to AP+STA brings it back; ESPHome switches it
  // off again on the next connection, as after its own fallback.
  void reopen_ap_(esphome::wifi::WiFiComponent *wifi, bool connected, bool disabled, uint32_t now) {
    if (connected || disabled || this->compiled_ || !wifi->has_ap() || wifi->is_ap_active()) return;
    if (this->offline_since_ == 0 || now - this->offline_since_ < REOPEN_AP_AFTER_MS) return;
    if (this->reopen_ms_ != 0 && now - this->reopen_ms_ < REOPEN_AP_AFTER_MS) return;
    this->reopen_ms_ = now;
    wifi_mode_t mode = WIFI_MODE_NULL;
    if (esp_wifi_get_mode(&mode) != ESP_OK) return;
    const wifi_mode_t next = mode == WIFI_MODE_STA ? WIFI_MODE_APSTA : mode == WIFI_MODE_NULL ? WIFI_MODE_AP : mode;
    if (next == mode) return;
    const esp_err_t err = esp_wifi_set_mode(next);
    ESP_LOGW(TAG, "Reopening the setup access point: %s", esp_err_to_name(err));
    if (err == ESP_OK) start_portal_();
  }

  // DNS answers for the phone's captive-portal check.
  static void start_portal_() {
#ifdef USE_CAPTIVE_PORTAL
    if (esphome::captive_portal::global_captive_portal != nullptr &&
        !esphome::captive_portal::global_captive_portal->is_active())
      esphome::captive_portal::global_captive_portal->start();
#endif
  }

  // Ends the access point that on_connect() kept for the result.
  void hold_ap_(esphome::wifi::WiFiComponent *wifi, bool connected, uint32_t now) {
    bool finish = false;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      finish = this->finish_requested_;
      this->finish_requested_ = false;
    }
    if (this->hold_until_ == 0) return;
    if (!connected) {  // lost again: the access point is needed for the setup
      this->hold_until_ = 0;
      return;
    }
    const uint32_t soon = now + HOLD_AP_AFTER_FINISH_MS;
    if (finish && static_cast<int32_t>(this->hold_until_ - soon) > 0) this->hold_until_ = soon == 0 ? 1 : soon;
    if (static_cast<int32_t>(now - this->hold_until_) < 0) return;
    this->hold_until_ = 0;
#ifdef USE_CAPTIVE_PORTAL
    if (esphome::captive_portal::global_captive_portal != nullptr &&
        esphome::captive_portal::global_captive_portal->is_active())
      esphome::captive_portal::global_captive_portal->end();
#endif
    esp_wifi_set_mode(WIFI_MODE_STA);
    ESP_LOGW(TAG, "Setup finished, access point off");
  }

  // Why a network refused the knob: ESPHome logs the reason but keeps it.
  // The event task only stores numbers; the loop draws the conclusions.
  void watch_events_() {
    if (!this->events_registered_) {
      this->events_registered_ =
          esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, &Manager::on_event_, this) == ESP_OK &&
          esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_CONNECTED, &Manager::on_event_, this) == ESP_OK;
    }
    while (this->events_read_ != this->events_written_.load(std::memory_order_acquire)) {
      const int event = this->events_[this->events_read_++ % EVENTS].load(std::memory_order_relaxed);
      if (event < 0) {
        this->watch_.on_associated();
      } else {
        this->watch_.on_disconnect(event);
      }
    }
  }
  static void on_event_(void *arg, esp_event_base_t, int32_t id, void *data) {
    auto *self = static_cast<Manager *>(arg);
    const int event =
        id == WIFI_EVENT_STA_CONNECTED ? -1 : static_cast<wifi_event_sta_disconnected_t *>(data)->reason;
    const uint32_t slot = self->events_written_.load(std::memory_order_relaxed);
    self->events_[slot % EVENTS].store(event, std::memory_order_relaxed);
    self->events_written_.store(slot + 1, std::memory_order_release);
  }

  bool adopt_(uint32_t key) {
    auto pref = esphome::global_preferences->make_preference<esphome::wifi::SavedWifiSettings>(key, true);
    esphome::wifi::SavedWifiSettings saved{};
    if (!pref.load(&saved)) return false;
    const std::string ssid(saved.ssid, strnlen(saved.ssid, sizeof(saved.ssid)));
    const std::string password(saved.password, strnlen(saved.password, sizeof(saved.password)));
    if (!this->book_.remember(ssid, password)) return false;
    ESP_LOGW(TAG, "Took over '%s' saved by ESPHome", ssid.c_str());
    return true;
  }

  void invalidate_build_key_() {
    auto pref = esphome::global_preferences->make_preference<uint8_t>(esphome::App.get_config_version_hash(), true);
    uint8_t marker = 0;
    pref.save(&marker);
  }

  void save_() {
    auto *blob = new Book::Blob();
    this->book_.to_blob(blob);
    this->pref_.save(blob);
    delete blob;
    esphome::global_preferences->sync();
    this->save_due_ms_ = 0;
  }

  // Hands the remembered networks (or the simulation's) to ESPHome.
  void apply_(bool running) {
    auto *wifi = esphome::wifi::global_wifi_component;
    std::vector<Network> list = this->book_.live();
    if (this->sim_until_ != 0) {
      // A network that is never in range: ESPHome keeps searching and opens
      // its setup access point, exactly as after losing the real one.
      list = {Network{"pw-outage-test-" + std::to_string(esphome::millis() % 100000), "pw-outage-test", 0, false}};
    }
    if (list.empty()) return;
    wifi->clear_sta();
    wifi->init_sta(list.size());
    for (const auto &n : list) {
      esphome::wifi::WiFiAP ap;
      ap.set_ssid(n.ssid);
      ap.set_password(n.password);
      wifi->add_sta(ap);
    }
    this->active_digest_ = this->sim_until_ != 0 ? 0 : this->book_.live_digest();
    if (!running) return;
    if (this->sim_until_ != 0) {
      // Leaves the current network at once, as Improv does with a new one.
      esphome::wifi::WiFiAP ap;
      ap.set_ssid(list.front().ssid);
      ap.set_password(list.front().password);
      wifi->start_connecting(ap);
    } else {
      // Scan again so ESPHome picks the best remembered network in range.
      wifi->start_scanning();
    }
    ESP_LOGW(TAG, "Wi-Fi list: %u networks%s", static_cast<unsigned>(list.size()),
             this->sim_until_ != 0 ? " (outage test)" : "");
  }

  void take_requests_(esphome::wifi::WiFiComponent *wifi, uint32_t now) {
    std::vector<Request> requests;
    int sim = 0;
    bool sim_empty = false;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      requests.swap(this->requests_);
      sim = this->sim_request_;
      sim_empty = this->sim_request_empty_;
      this->sim_request_ = 0;
    }
    if (sim > 0 && !this->compiled_ && !wifi->is_disabled()) {
      ESP_LOGW(TAG, "Outage test for %d s%s", sim, sim_empty ? " (as never set up)" : "");
      this->sim_until_ = now + static_cast<uint32_t>(sim) * 1000;
      this->sim_empty_ = sim_empty;
      this->apply_(true);
    }
    for (const auto &r : requests) {
      if (r.kind == Request::CONNECT) {
        if (!valid_ssid(r.ssid) || !valid_password(r.password) || wifi->is_disabled()) continue;
        // As Improv does: this one network, at once. It is remembered (and
        // reaches the other chip) only once it connected.
        ESP_LOGW(TAG, "Web page: connecting to '%s'", r.ssid.c_str());
        esphome::wifi::WiFiAP ap;
        ap.set_ssid(r.ssid);
        ap.set_password(r.password);
        wifi->set_sta(ap);
        wifi->start_connecting(ap);
        this->active_digest_ = 0;
        this->attempt_ = Attempt::CONNECTING;
        this->attempt_ssid_ = r.ssid;
        this->watch_events_();  // drop what happened before this attempt
        this->watch_.begin(now);
        this->reason_.clear();
        this->sim_until_ = 0;
      } else if (r.kind == Request::REMEMBER) {
        // Set up ahead (the holiday network at home): stored untested.
        if (this->book_.remember(r.ssid, r.password)) {
          ESP_LOGW(TAG, "Web page: remembering '%s'", r.ssid.c_str());
          this->save_();
          this->sync_due_ = true;
        }
      } else if (this->book_.forget(r.ssid)) {
        ESP_LOGW(TAG, "Web page: forgetting '%s'", r.ssid.c_str());
        this->save_();
        this->sync_due_ = true;
      }
    }
  }

  void link_(bool link_up, bool connected, bool ap_active, uint32_t now) {
    if (this->save_due_ms_ != 0 && static_cast<int32_t>(now - this->save_due_ms_) >= 0) this->save_();
    if (!link_up) return;
    if (this->push_due_ && now - this->pushed_ms_ > PUSH_GAP_MS) {
      this->push_due_ = false;
      this->pushed_ms_ = now;
      uint8_t frame[MAX_NETWORK_FRAME];
      for (const auto &n : this->book_.entries()) {
        const size_t size = encode_network(n, frame);
        if (size > 0) dual_mcu::link.send(dual_mcu::MessageType::WIFI_NETWORK, frame, static_cast<uint8_t>(size));
      }
      this->sync_due_ = true;
    }
    if (this->sync_due_ || now - this->synced_ms_ > SYNC_EVERY_MS) {
      this->sync_due_ = false;
      this->synced_ms_ = now;
      Sync sync{this->book_.digest(), static_cast<uint8_t>(this->book_.live_count()),
                static_cast<uint8_t>((connected ? SYNC_CONNECTED : 0) | (ap_active ? SYNC_AP : 0))};
      uint8_t frame[SYNC_SIZE];
      dual_mcu::link.send(dual_mcu::MessageType::WIFI_SYNC, frame, static_cast<uint8_t>(encode_sync(sync, frame)));
    }
  }

  void publish_(esphome::wifi::WiFiComponent *wifi, bool connected, uint32_t now) {
    if (now - this->published_ms_ < 500) return;
    this->published_ms_ = now;
    Snapshot s;
    s.connected = connected;
    s.ap_active = wifi->is_ap_active();
    if (connected) {
      s.ssid = this->last_ssid_;
      for (auto &ip : wifi->get_ip_addresses()) {
        if (ip.is_ip4()) {
          s.ip = ip.str();
          break;
        }
      }
    }
    if (wifi->has_ap()) {
      auto ap = wifi->get_ap();
      s.ap_ssid.assign(ap.get_ssid().c_str(), ap.get_ssid().size());
      s.ap_password.assign(ap.get_password().c_str(), ap.get_password().size());
    }
    s.saved = this->book_.live();
    if (!connected) {
      // What the chip sees, strongest first, each SSID once.
      std::vector<std::pair<std::string, std::pair<int, bool>>> seen;
      for (auto &scan : wifi->get_scan_result()) {
        if (scan.get_is_hidden()) continue;
        const std::string ssid(scan.get_ssid().c_str(), scan.get_ssid().size());
        if (!valid_ssid(ssid)) continue;
        auto it = std::find_if(seen.begin(), seen.end(), [&](const auto &e) { return e.first == ssid; });
        if (it == seen.end()) {
          seen.push_back({ssid, {scan.get_rssi(), scan.get_with_auth()}});
        } else if (scan.get_rssi() > it->second.first) {
          it->second.first = scan.get_rssi();
        }
      }
      std::sort(seen.begin(), seen.end(), [](const auto &a, const auto &b) { return a.second.first > b.second.first; });
      std::string json = "[";
      for (size_t i = 0; i < seen.size() && i < 20; i++) {
        if (i) json += ',';
        json += "{\"ssid\":\"" + json_escape(seen[i].first) + "\",\"rssi\":" + std::to_string(seen[i].second.first) +
                ",\"lock\":" + (seen[i].second.second ? "true" : "false") + "}";
      }
      s.scan_json = json + "]";
    }
    s.attempt_ssid = this->attempt_ssid_;
    s.attempt = this->attempt_ == Attempt::CONNECTING  ? "connecting"
                : this->attempt_ == Attempt::CONNECTED ? "connected"
                : this->attempt_ == Attempt::FAILED    ? "failed"
                                                       : "idle";
    s.reason = this->attempt_ == Attempt::FAILED ? this->reason_ : std::string();
    s.holding_ap = this->hold_until_ != 0;
    s.failed_recently = this->attempt_ == Attempt::FAILED && now - this->failed_ms_ < FAILED_SHOW_MS;
    s.digest = this->book_.digest();
    s.peer_seen = this->peer_seen_ && now - this->peer_ms_ < PEER_TIMEOUT_MS;
    s.peer_same = s.peer_seen && this->peer_.digest == s.digest;
    s.peer_connected = s.peer_seen && (this->peer_.flags & SYNC_CONNECTED) != 0;
    s.peer_live = this->peer_.live;
    PromptInput in;
    in.connected = connected;
    in.ap_active = s.ap_active;
    in.configured = !this->book_.empty() && !(this->sim_until_ != 0 && this->sim_empty_);
    in.offline_ms = this->offline_since_ == 0 ? 0 : now - this->offline_since_;
    in.joined_ago_ms = this->joined_ms_ == 0 ? UINT32_MAX : now - this->joined_ms_;
    in.holding_ap = s.holding_ap;
    s.prompt = this->compiled_ ? Prompt::NONE : prompt_for(in);
    s.last_ssid = !this->last_ssid_.empty() ? this->last_ssid_
                  : this->book_.empty()     ? std::string()
                                            : this->book_.live().front().ssid;
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->snapshot_ = std::move(s);
  }

  static std::string json_escape(const std::string &in) {
    std::string out;
    for (unsigned char c : in) {
      if (c == '"' || c == '\\') {
        out += '\\';
        out += static_cast<char>(c);
      } else if (c < 0x20) {
        char buf[8];
        snprintf(buf, sizeof(buf), "\\u%04x", c);
        out += buf;
      } else {
        out += static_cast<char>(c);
      }
    }
    return out;
  }

  Book book_;
  esphome::ESPPreferenceObject pref_;
  bool compiled_{false};
  uint32_t booted_ms_{0};
  uint32_t active_digest_{0};
  bool was_connected_{false};
  bool was_ap_{false};
  bool setup_seen_{false};
  uint32_t offline_since_{0};
  uint32_t rebuild_ms_{0};
  uint32_t reopen_ms_{0};
  uint32_t joined_ms_{0};
  std::string last_ssid_;
  Attempt attempt_{Attempt::IDLE};
  std::string attempt_ssid_;
  AttemptWatch watch_;
  std::string reason_;
  uint32_t failed_ms_{0};
  uint32_t hold_until_{0};  // 0: the access point is not kept
  // Wi-Fi events, written by the event task.
  static constexpr uint32_t EVENTS = 16;
  std::atomic<int> events_[EVENTS]{};
  std::atomic<uint32_t> events_written_{0};
  uint32_t events_read_{0};
  bool events_registered_{false};
  uint32_t sim_until_{0};
  bool sim_empty_{false};
  // link
  Sync peer_;
  bool peer_seen_{false};
  uint32_t peer_ms_{0};
  bool sync_due_{true};
  bool push_due_{false};
  uint32_t synced_ms_{0};
  uint32_t pushed_ms_{0};
  uint32_t save_due_ms_{0};
  uint32_t published_ms_{0};
  // shared with the HTTP thread
  std::mutex mutex_;
  std::vector<Request> requests_;
  int sim_request_{0};
  bool sim_request_empty_{false};
  bool finish_requested_{false};
  uint32_t touched_ms_{0};
  Snapshot snapshot_;
};

inline Manager manager;

}  // namespace pw_wifi
