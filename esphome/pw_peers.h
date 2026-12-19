#pragma once
// 4.1 beta.14 (PW-WEB-005): take over entries from another Orbit knob.
//
// The parent's browser cannot read the other knob (other origin), so this S3
// does it: find the knobs (mDNS), log in there with that knob's PIN and read
// its catalog. The choice then goes through /api/catalog/import. The other
// knob needs nothing new: it answers /api/login and /api/catalog as always.
//
// * Both steps run in a task of their own (the web server task has 4 KB).
// * Only knobs from the last search are contacted, named by their MAC.
// * The PIN is used once: never stored, never logged.

#include <mutex>
#include <string>
#include <vector>

#include <esp_heap_caps.h>
#include <esp_http_client.h>
#include <esp_netif_ip_addr.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <mdns.h>

#include "esphome/components/json/json_util.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"
#include "pw_catalog.h"
#include "pw_peers_core.h"
#include "pw_quiet.h"

namespace pw_peers {

static const char *const PTAG = "pw_peers";

class Client {
 public:
  // {"scanning":…,"peers":[{"id","name"}]}; starts a search when asked to.
  std::string peers(bool search) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (search && !this->scanning_) {
      this->scanning_ = true;
      if (xTaskCreatePinnedToCore(&Client::scan_task_, "pw_peers", 6144, this, 1, nullptr, 0) != pdPASS)
        this->scanning_ = false;
    }
    std::string out = std::string("{\"scanning\":") + (this->scanning_ ? "true" : "false") + ",\"peers\":[";
    for (size_t i = 0; i < this->peers_.size(); i++) {
      if (i) out += ',';
      out += "{\"id\":\"" + this->peers_[i].mac + "\",\"name\":\"" + pw_catalog::json_escape(this->peers_[i].name) + "\"}";
    }
    return out + "]}";
  }

  // False: unknown knob, or another one is being read.
  bool load(const std::string &mac, const std::string &pin) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->loading_) return false;
    for (const auto &peer : this->peers_) {
      if (peer.mac != mac) continue;
      auto *job = new Job{this, peer.ip, pin};
      this->loading_ = true;
      this->error_.clear();
      this->catalog_.clear();
      if (xTaskCreatePinnedToCore(&Client::load_task_, "pw_peer_cat", 8192, job, 1, nullptr, 0) == pdPASS) return true;
      this->loading_ = false;
      delete job;
      return false;
    }
    return false;
  }

  // {"loading":…,"error":"…","catalog":{…}|null}; the catalog is handed out once.
  std::string result() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    std::string out = std::string("{\"loading\":") + (this->loading_ ? "true" : "false") + ",\"error\":\"" +
                      this->error_ + "\",\"catalog\":";
    if (this->catalog_.empty()) return out + "null}";
    out.reserve(out.size() + this->catalog_.size() + 2);
    out.append(this->catalog_.data(), this->catalog_.size());
    this->catalog_ = pw_catalog::pstring();
    return out + "}";
  }

 private:
  struct Job {
    Client *self;
    std::string ip, pin;
  };

  static void scan_task_(void *arg) {
    auto *self = static_cast<Client *>(arg);
    self->scan_();
    vTaskDelete(nullptr);
  }

  void scan_() {
    pw_quiet::hold();
    std::vector<Peer> found;
    mdns_result_t *results = nullptr;
    const esp_err_t err = mdns_query_ptr("_passionwave", "_tcp", 3000, MAX_PEERS * 2, &results);
    if (err != ESP_OK) ESP_LOGW(PTAG, "Search failed: %s", esp_err_to_name(err));
    char own[esphome::MAC_ADDRESS_BUFFER_SIZE];
    esphome::get_mac_address_into_buffer(own);
    for (auto *r = results; r != nullptr; r = r->next) {
      std::string ip;
      for (auto *a = r->addr; a != nullptr && ip.empty(); a = a->next) {
        if (a->addr.type != ESP_IPADDR_TYPE_V4) continue;
        char text[16];
        esp_ip4addr_ntoa(&a->addr.u_addr.ip4, text, sizeof(text));
        ip = text;
      }
      Txt txt;
      for (size_t i = 0; i < r->txt_count; i++) {
        if (r->txt[i].key != nullptr)
          txt.emplace_back(r->txt[i].key, r->txt[i].value != nullptr ? r->txt[i].value : "");
      }
      add_peer(&found, txt, r->hostname != nullptr ? r->hostname : "", ip, own);
    }
    if (results != nullptr) mdns_query_results_free(results);
    sort_peers(&found);
    ESP_LOGW(PTAG, "%u other knobs found", static_cast<unsigned>(found.size()));
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->peers_ = std::move(found);
    this->scanning_ = false;
  }

  static void load_task_(void *arg) {
    auto *job = static_cast<Job *>(arg);
    job->self->read_(job);
    std::fill(job->pin.begin(), job->pin.end(), '\0');
    delete job;
    vTaskDelete(nullptr);
  }

  void read_(Job *job) {
    pw_quiet::hold();
    std::string token, error;
    if (!job->pin.empty()) {  // digits only, checked by the route
      pw_catalog::pstring answer;
      const int status = request_(job->ip, "/api/login", "{\"pin\":\"" + job->pin + "\"}", "", 512, &answer);
      error = error_for(status);
      if (error.empty()) {
        esphome::json::parse_json(reinterpret_cast<const uint8_t *>(answer.data()), answer.size(), [&](JsonObject o) {
          token = o["token"] | "";
          return true;
        });
        if (token.size() != 32) error = "peer_offline";
      }
    }
    pw_catalog::pstring catalog;
    if (error.empty()) {
      error = error_for(request_(job->ip, "/api/catalog", "", token, pw_catalog::MAX_JSON, &catalog));
      // Handed to the page inside another object: it has to be one.
      bool valid = false;
      if (error.empty())
        esphome::json::parse_json(reinterpret_cast<const uint8_t *>(catalog.data()), catalog.size(), [&](JsonObject o) {
          valid = o["items"].is<JsonArray>();
          return true;
        });
      if (error.empty() && !valid) error = "peer_old";
    }
    ESP_LOGW(PTAG, "Catalog of another knob: %s", error.empty() ? "read" : error.c_str());
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->error_ = error;
    this->catalog_ = error.empty() ? std::move(catalog) : pw_catalog::pstring();
    this->loading_ = false;
  }

  // HTTP status, 0 when the knob did not answer. POST when there is a body.
  static int request_(const std::string &ip, const char *path, const std::string &body, const std::string &token,
                      size_t limit, pw_catalog::pstring *out) {
    esp_http_client_config_t cfg{};
    cfg.host = ip.c_str();
    cfg.port = 80;
    cfg.path = path;
    cfg.timeout_ms = 5000;
    cfg.transport_type = HTTP_TRANSPORT_OVER_TCP;
    cfg.disable_auto_redirect = true;
    cfg.method = body.empty() ? HTTP_METHOD_GET : HTTP_METHOD_POST;
    esp_http_client_handle_t c = esp_http_client_init(&cfg);
    if (c == nullptr) return 0;
    if (!token.empty()) esp_http_client_set_header(c, "X-PW-Token", token.c_str());
    if (!body.empty()) esp_http_client_set_header(c, "Content-Type", "application/json");
    int status = 0;
    if (esp_http_client_open(c, static_cast<int>(body.size())) == ESP_OK &&
        (body.empty() || esp_http_client_write(c, body.data(), static_cast<int>(body.size())) ==
                             static_cast<int>(body.size())) &&
        esp_http_client_fetch_headers(c) >= 0) {
      status = esp_http_client_get_status_code(c);
      char chunk[512];
      int n;
      while (status == 200 && (n = esp_http_client_read(c, chunk, sizeof(chunk))) > 0) {
        if (out->size() + n > limit) {
          status = 0;
          break;
        }
        out->append(chunk, n);
      }
    }
    esp_http_client_close(c);
    esp_http_client_cleanup(c);
    return status;
  }

  std::mutex mutex_;
  bool scanning_{false}, loading_{false};
  std::vector<Peer> peers_;
  std::string error_;
  pw_catalog::pstring catalog_;
};

inline Client client;

}  // namespace pw_peers
