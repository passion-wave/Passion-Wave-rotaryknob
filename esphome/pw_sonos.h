#pragma once
// Direct Sonos route for the ESP32-S3 (4.1, step A2).
//
// A single background task owns all network I/O so the LVGL loop never waits
// on the speaker: enqueueing a large Spotify playlist blocks the Sonos for up
// to ~20 s (docs/v41-progress-log.md, step 9). The ESPHome loop only posts
// commands and copies an immutable snapshot.

#include <chrono>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>

#include "esp_http_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"

#include "esphome/core/hal.h"
#include "esphome/core/log.h"

#include "media_route.h"
#include "pw_sonos_protocol.h"

namespace pw_sonos {

static const char *const TAG = "pw_sonos";

enum class PlayResult : uint8_t { NONE = 0, OK = 1, FAILED = 2, UNSUPPORTED = 3 };

struct Snapshot {
  uint32_t version{0};
  bool reachable{false};
  bool busy{false};             // a long command (enqueue) is running
  std::string transport_state;  // PLAYING, PAUSED_PLAYBACK, STOPPED, TRANSITIONING
  std::string title;
  std::string artist;
  uint32_t position_seconds{0};
  uint32_t duration_seconds{0};
  int volume_pct{-1};
  uint32_t play_sequence{0};    // sequence of the last finished play command
  PlayResult play_result{PlayResult::NONE};
  int learned_sn{-1};           // learn mode: account of a Sonos-app Spotify track
};

class Client {
 public:
  void configure(const std::string &target_uuid, uint32_t spotify_sn, uint32_t spotify_sid_fallback) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->target_uuid_ = target_uuid;
    this->sn_ = spotify_sn;
    this->sid_fallback_ = spotify_sid_fallback;
  }

  void start() {
    if (this->task_ != nullptr) return;
    xTaskCreatePinnedToCore(&Client::task_entry_, "pw_sonos", 8192, this, 2, &this->task_, 0);
  }

  bool ready() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->snapshot_.reachable;
  }

  // Returns the play sequence number, or 0 when the content cannot be played
  // on this route (unknown type or reference).
  uint32_t play(const std::string &type, const std::string &uri, const std::string &title) {
    Command cmd;
    cmd.op = Op::PLAY;
    cmd.title = title;
    if (type == "radio" && is_http_url(uri)) {
      cmd.kind = Kind::RADIO;
      cmd.uri = uri;
    } else {
      const SpotifyRef ref = parse_spotify(uri);
      if (ref.kind == Kind::UNKNOWN) return 0;
      cmd.kind = ref.kind;
      cmd.uri = ref.id;
    }
    std::lock_guard<std::mutex> lock(this->mutex_);
    cmd.sequence = ++this->play_sequence_;
    // A newer selection supersedes queued but not yet started selections.
    for (auto it = this->queue_.begin(); it != this->queue_.end();)
      it = it->op == Op::PLAY ? this->queue_.erase(it) : it + 1;
    this->queue_.push_back(cmd);
    this->wake_.notify_one();
    return cmd.sequence;
  }

  bool volume(int pct) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    for (auto &queued : this->queue_) {
      if (queued.op == Op::VOLUME) {  // coalesce encoder detents
        queued.value = pct;
        return true;
      }
    }
    Command cmd;
    cmd.op = Op::VOLUME;
    cmd.value = pct;
    this->queue_.push_back(cmd);
    this->wake_.notify_one();
    return true;
  }

  bool transport(media_route::Transport action) {
    Command cmd;
    cmd.op = Op::TRANSPORT;
    cmd.value = static_cast<int>(action);
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->queue_.push_back(cmd);
    this->wake_.notify_one();
    return true;
  }

  // Copies the snapshot when it changed since `*seen`. Called from the loop.
  bool snapshot_if_newer(uint32_t *seen, Snapshot *out) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->snapshot_.version == *seen) return false;
    *out = this->snapshot_;
    *seen = this->snapshot_.version;
    return true;
  }

 private:
  enum class Op : uint8_t { PLAY, VOLUME, TRANSPORT };
  struct Command {
    Op op{Op::PLAY};
    Kind kind{Kind::UNKNOWN};
    std::string uri;
    std::string title;
    int value{0};
    uint32_t sequence{0};
  };

  static void task_entry_(void *arg) { static_cast<Client *>(arg)->run_(); }

  void run_() {
    uint32_t next_poll = 0;
    for (;;) {
      Command cmd;
      bool have = false;
      {
        std::unique_lock<std::mutex> lock(this->mutex_);
        const uint32_t now = esphome::millis();
        const uint32_t wait = static_cast<int32_t>(next_poll - now) > 0 ? next_poll - now : 0;
        if (this->queue_.empty() && wait > 0) this->wake_.wait_for(lock, std::chrono::milliseconds(wait));
        if (!this->queue_.empty()) {
          cmd = this->queue_.front();
          this->queue_.pop_front();
          have = true;
        }
      }
      if (have) {
        this->execute_(cmd);
        next_poll = esphome::millis() + 300;  // reflect the command quickly
        continue;
      }
      if (static_cast<int32_t>(esphome::millis() - next_poll) >= 0) {
        const bool playing = this->poll_();
        next_poll = esphome::millis() + (playing ? 1000 : (this->host_.empty() ? 10000 : 3000));
      }
    }
  }

  // ------------------------------------------------------------- network --

  bool resolve_() {
    std::string target;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      target = this->target_uuid_;
    }
    if (target.empty()) return false;
    const int sock = lwip_socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sock < 0) return false;
    timeval tv{0, 250000};
    lwip_setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    sockaddr_in dst{};
    dst.sin_family = AF_INET;
    dst.sin_port = htons(1900);
    dst.sin_addr.s_addr = inet_addr("239.255.255.250");
    const size_t len = std::strlen(SSDP_SEARCH);
    for (int i = 0; i < 2; i++)
      lwip_sendto(sock, SSDP_SEARCH, len, 0, reinterpret_cast<sockaddr *>(&dst), sizeof(dst));
    char buffer[1024];
    const uint32_t deadline = esphome::millis() + 2500;
    std::string found;
    while (found.empty() && static_cast<int32_t>(deadline - esphome::millis()) > 0) {
      const int n = lwip_recvfrom(sock, buffer, sizeof(buffer) - 1, 0, nullptr, nullptr);
      if (n <= 0) continue;
      std::string uuid, host;
      if (parse_ssdp(std::string(buffer, n), &uuid, &host) && uuid == target) found = host;
    }
    lwip_close(sock);
    if (found.empty()) return false;
    if (found != this->host_) ESP_LOGI(TAG, "Sonos target resolved");
    this->host_ = found;
    return true;
  }

  // POST one SOAP action. Keeps at most `max_bytes` of the response body.
  bool request_(const Soap &s, std::string *response = nullptr, int timeout_ms = 4000, size_t max_bytes = 16384) {
    if (this->host_.empty() && !this->resolve_()) return false;
    esp_http_client_config_t cfg{};
    cfg.host = this->host_.c_str();
    cfg.port = 1400;
    cfg.path = s.path.c_str();
    cfg.method = HTTP_METHOD_POST;
    cfg.timeout_ms = timeout_ms;
    cfg.disable_auto_redirect = true;
    cfg.transport_type = HTTP_TRANSPORT_OVER_TCP;
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (client == nullptr) return false;
    const std::string action = s.soap_action();
    esp_http_client_set_header(client, "Content-Type", "text/xml; charset=\"utf-8\"");
    esp_http_client_set_header(client, "SOAPACTION", action.c_str());
    bool ok = esp_http_client_open(client, s.body.size()) == ESP_OK &&
              esp_http_client_write(client, s.body.data(), s.body.size()) == static_cast<int>(s.body.size()) &&
              esp_http_client_fetch_headers(client) >= 0;
    const int status = ok ? esp_http_client_get_status_code(client) : 0;
    if (ok && response != nullptr) {
      response->clear();
      char chunk[512];
      int n;
      while ((n = esp_http_client_read(client, chunk, sizeof(chunk))) > 0) {
        if (response->size() + n <= max_bytes) response->append(chunk, n);
      }
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    if (!ok) {
      this->host_.clear();  // re-resolve: DHCP may have moved the speaker
      return false;
    }
    if (status != 200) ESP_LOGW(TAG, "%s rejected: HTTP %d", s.action.c_str(), status);
    return status == 200;
  }

  // Spotify service id from the speaker; falls back to the configured value.
  uint32_t spotify_sid_() {
    if (this->sid_ != 0) return this->sid_;
    std::string services;
    if (this->request_(soap(MUSIC_SERVICES_PATH, "MusicServices", "ListAvailableServices", ""), &services, 6000,
                       96 * 1024)) {
      this->sid_ = find_service_id(xml_unescape(services));
    }
    if (this->sid_ == 0) this->sid_ = this->sid_fallback_;
    return this->sid_;
  }

  // E7: a grouped target leaves its group before it plays.
  bool ensure_standalone_() {
    std::string media;
    if (!this->request_(avt("GetMediaInfo"), &media)) return false;
    if (xml_unescape(xml_tag(media, "CurrentURI")).rfind("x-rincon:", 0) != 0) return true;
    ESP_LOGI(TAG, "Target follows a group; detaching it");
    return this->request_(avt("BecomeCoordinatorOfStandaloneGroup"));
  }

  // ------------------------------------------------------------ commands --

  void execute_(const Command &cmd) {
    switch (cmd.op) {
      case Op::PLAY: {
        this->set_busy_(true);
        const PlayResult result = this->play_(cmd);
        std::lock_guard<std::mutex> lock(this->mutex_);
        this->snapshot_.busy = false;
        this->snapshot_.play_sequence = cmd.sequence;
        this->snapshot_.play_result = result;
        if (result == PlayResult::OK) {
          this->station_ = cmd.kind == Kind::RADIO ? cmd.title : "";
          this->station_uri_ = cmd.kind == Kind::RADIO ? radio_transport_uri(cmd.uri) : "";
        }
        this->snapshot_.version++;
        break;
      }
      case Op::VOLUME:
        this->request_(set_volume(cmd.value));
        break;
      case Op::TRANSPORT: {
        const auto action = static_cast<media_route::Transport>(cmd.value);
        if (action == media_route::Transport::NEXT) {
          this->request_(avt("Next"));
        } else if (action == media_route::Transport::PREVIOUS) {
          this->request_(avt("Previous"));
        } else {
          std::string state;
          {
            std::lock_guard<std::mutex> lock(this->mutex_);
            state = this->snapshot_.transport_state;
          }
          this->request_(state == "PLAYING" ? avt("Pause") : pw_sonos::play());
        }
        break;
      }
    }
  }

  PlayResult play_(const Command &cmd) {
    if (!this->ensure_standalone_()) return PlayResult::FAILED;
    if (cmd.kind == Kind::RADIO) {
      if (!this->request_(set_uri(radio_transport_uri(cmd.uri), radio_metadata(cmd.title)))) return PlayResult::FAILED;
      return this->request_(pw_sonos::play()) ? PlayResult::OK : PlayResult::FAILED;
    }
    uint32_t sn;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      sn = this->sn_;
    }
    const uint32_t sid = this->spotify_sid_();
    if (sid == 0 || sn == 0) return PlayResult::UNSUPPORTED;
    const Enqueue enqueue = spotify_enqueue({cmd.kind, cmd.uri}, sid, sn);
    std::string udn = "x-rincon-queue:" + this->target_uuid_copy_() + "#0";
    if (!this->request_(avt("RemoveAllTracksFromQueue"))) return PlayResult::FAILED;
    // Large playlists block the speaker while it expands them (3,830 tracks:
    // 18.7 s). A timeout here is not a failure: check the queue before retrying.
    std::string added;
    if (!this->request_(add_to_queue(enqueue), &added, 120000)) {
      ESP_LOGW(TAG, "Enqueue did not answer in time");
      return PlayResult::FAILED;
    }
    if (!this->request_(set_uri(udn, ""))) return PlayResult::FAILED;
    this->request_(avt("SetPlayMode", "<NewPlayMode>NORMAL</NewPlayMode>"));  // shuffle off: episodes from part 1
    this->request_(avt("Seek", "<Unit>TRACK_NR</Unit><Target>1</Target>"));
    return this->request_(pw_sonos::play()) ? PlayResult::OK : PlayResult::FAILED;
  }

  std::string target_uuid_copy_() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->target_uuid_;
  }

  void set_busy_(bool busy) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->snapshot_.busy = busy;
    this->snapshot_.version++;
  }

  // Returns true while the speaker plays (faster polling).
  bool poll_() {
    std::string transport, position, volume;
    const bool ok = this->request_(avt("GetTransportInfo"), &transport) &&
                    this->request_(avt("GetPositionInfo"), &position) &&
                    this->request_(rc("GetVolume"), &volume);
    std::lock_guard<std::mutex> lock(this->mutex_);
    Snapshot next = this->snapshot_;
    next.reachable = ok;
    if (ok) {
      next.transport_state = xml_tag(transport, "CurrentTransportState");
      const std::string meta = xml_unescape(xml_tag(position, "TrackMetaData"));
      const std::string stream = xml_unescape(xml_tag(meta, "r:streamContent"));
      const std::string title = xml_unescape(xml_tag(meta, "dc:title"));
      const std::string creator = xml_unescape(xml_tag(meta, "dc:creator"));
      const std::string track_uri = xml_unescape(xml_tag(position, "TrackURI"));
      if (!this->station_.empty() && track_uri != this->station_uri_) {
        this->station_.clear();  // something else plays now (Sonos app, other route)
        this->station_uri_.clear();
      }
      if (!this->station_.empty()) {  // radio: station as title, running song as artist line
        next.title = this->station_;
        next.artist = stream;
      } else {
        next.title = title;
        next.artist = creator;
      }
      next.position_seconds = parse_hms(xml_tag(position, "RelTime"));
      next.duration_seconds = parse_hms(xml_tag(position, "TrackDuration"));
      const std::string vol = xml_tag(volume, "CurrentVolume");
      next.volume_pct = vol.empty() ? -1 : std::atoi(vol.c_str());
      next.learned_sn = learned_account(track_uri);
    }
    const bool changed = next.reachable != this->snapshot_.reachable ||
                         next.transport_state != this->snapshot_.transport_state ||
                         next.title != this->snapshot_.title || next.artist != this->snapshot_.artist ||
                         next.position_seconds != this->snapshot_.position_seconds ||
                         next.duration_seconds != this->snapshot_.duration_seconds ||
                         next.volume_pct != this->snapshot_.volume_pct || next.learned_sn != this->snapshot_.learned_sn;
    if (changed) {
      next.version = this->snapshot_.version + 1;
      this->snapshot_ = next;
    }
    return ok && next.transport_state == "PLAYING";
  }

  std::mutex mutex_;
  std::condition_variable wake_;
  std::deque<Command> queue_;
  Snapshot snapshot_;
  TaskHandle_t task_{nullptr};
  uint32_t play_sequence_{0};
  // Configuration (mutex) and task-owned state.
  std::string target_uuid_;
  uint32_t sn_{0};
  uint32_t sid_fallback_{9};
  uint32_t sid_{0};
  std::string host_;
  std::string station_;
  std::string station_uri_;
};

inline Client client;

// Installs this client as the media route (see media_route.h).
inline void install_route() {
  media_route::route.ready = [] { return client.ready(); };
  media_route::route.play = [](const std::string &type, const std::string &uri, const std::string &title) {
    return client.play(type, uri, title);
  };
  media_route::route.volume = [](int pct) { return client.volume(pct); };
  media_route::route.transport = [](media_route::Transport action) { return client.transport(action); };
}

}  // namespace pw_sonos
