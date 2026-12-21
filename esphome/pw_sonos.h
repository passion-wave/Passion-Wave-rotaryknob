#pragma once
#include <esp_heap_caps.h>
#include "pw_quiet.h"
// Direct Sonos route for the ESP32-S3 (4.1, step A2).
//
// Network I/O runs in two FreeRTOS tasks so the LVGL loop never waits on the
// speaker. The command task plays, sets volume and polls. The background task
// appends the rest of a long playlist after a fast start: the speaker needs
// ~18 s for 3,830 tracks and keeps playing meanwhile (progress log, step 15).
// The ESPHome loop only posts commands, copies a snapshot and persists the
// learned playlist starts.

#include <algorithm>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <utility>
#include <vector>

#include "esp_http_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"

#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"
#include "esphome/core/preferences.h"

#include "media_route.h"
#include "pw_sonos_protocol.h"

namespace pw_sonos {

static const char *const TAG = "pw_sonos";

enum class PlayResult : uint8_t { NONE = 0, OK = 1, FAILED = 2, UNSUPPORTED = 3 };

// Tracks enqueued before playback starts; the rest follows in the background.
static constexpr size_t FAST_START_TRACKS = 3;

// A catalog station as the speaker reports it (wrapped transport URI).
struct Station {
  std::string title, uri;
};

struct Snapshot {
  uint32_t version{0};
  bool reachable{false};
  bool busy{false};             // a play command is running
  std::string transport_state;  // PLAYING, PAUSED_PLAYBACK, STOPPED, TRANSITIONING
  std::string title;
  std::string artist;
  uint32_t position_seconds{0};
  uint32_t duration_seconds{0};
  int volume_pct{-1};
  uint32_t play_sequence{0};    // sequence of the last finished play command
  PlayResult play_result{PlayResult::NONE};
  int learned_sn{-1};           // learn mode: account of a Sonos-app Spotify track
  std::string cover;            // absolute album art URL, empty if none
  bool radio{false};            // a station the knob started plays
  int track_number{0};          // 1-based queue position (cover carousel), 0 unknown
  bool queue{false};            // a queue track plays (no station, no plain stream)
  bool shuffle{false};          // play mode of the speaker, or the wish while it is pending
  bool repeat_one{false};
};

// One page of the speaker queue for the cover carousel.
struct QueuePage {
  int start{0};
  int total{0};
  bool ok{false};
  std::vector<QueueEntry> entries;
};

// Flash record of a playlist's first tracks (one preference per playlist).
struct StoredStart {
  uint8_t count;
  char ids[FAST_START_TRACKS][23];
  char titles[FAST_START_TRACKS][48];
};

class Client {
 public:
  // Loop thread, on catalog changes: lets the client recognise a station it
  // did not start itself (after a restart, or from the Sonos app).
  void stations(std::vector<Station> list) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->stations_ = std::move(list);
  }

  void configure(const std::string &target_uuid, uint32_t spotify_sn, uint32_t spotify_sid) {
    bool moved;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      moved = this->target_uuid_ != target_uuid;
      this->target_uuid_ = target_uuid;
      this->sn_ = spotify_sn;
      this->sid_ = spotify_sid;
      if (moved) this->snapshot_.reachable = false;
    }
    if (moved) {  // another speaker: resolve it again
      std::lock_guard<std::mutex> lock(this->host_mutex_);
      this->host_.clear();
    }
    this->wake_.notify_all();
  }

  Snapshot snapshot() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->snapshot_;
  }

  void start() {
    if (this->task_ != nullptr) return;
    xTaskCreatePinnedToCore(&Client::task_entry_, "pw_sonos", 10240, this, 2, &this->task_, 0);
    xTaskCreatePinnedToCore(&Client::background_entry_, "pw_sonos_bg", 8192, this, 1, &this->background_task_, 0);
  }

  bool ready() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->snapshot_.reachable;
  }

  // Loop thread. Returns the play sequence number, or 0 when the content
  // cannot be played on this route (unknown type or reference).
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
      if (ref.kind == Kind::SPOTIFY_PLAYLIST) cmd.first = load_start_(ref.id);
    }
    std::lock_guard<std::mutex> lock(this->mutex_);
    cmd.sequence = ++this->play_sequence_;
    // A newer selection supersedes queued but not yet started selections.
    for (auto it = this->queue_.begin(); it != this->queue_.end();)
      it = it->op == Op::PLAY ? this->queue_.erase(it) : it + 1;
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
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
    this->wake_.notify_all();
    return true;
  }

  // Timer/alarm signal: the speaker's built-in Sonos chime at an absolute
  // volume. Runs only after the speaker confirmed exactly that volume, so a
  // failed SetVolume can never sound the chime at the previous level.
  bool chime(int pct) {
    if (pct <= 0 || pct > 100) return false;
    Command cmd;
    cmd.op = Op::CHIME;
    cmd.value = pct;
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
    return true;
  }

  bool transport(media_route::Transport action) {
    Command cmd;
    cmd.op = Op::TRANSPORT;
    cmd.value = static_cast<int>(action);
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (action == media_route::Transport::PREVIOUS) {
      const uint32_t now = esphome::millis();
      if (!previous_goes_back(now, this->last_previous_ms_, this->had_previous_)) cmd.value = RESTART;
      this->last_previous_ms_ = now;
      this->had_previous_ = true;
    }
    // Only the newest skip counts (step 23): presses that wait for the
    // background append would otherwise run one after another.
    if (action != media_route::Transport::PLAY_PAUSE)
      for (auto it = this->queue_.begin(); it != this->queue_.end();)
        it = it->op == Op::TRANSPORT && is_skip_(it->value) ? this->queue_.erase(it) : it + 1;
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
    return true;
  }

  // Shuffle or "repeat title" (PW-MEDIA-014). The wish shows at once; the
  // command task confirms it with the speaker's own answer.
  bool mode(media_route::Mode which, bool on) {
    const bool is_shuffle = which == media_route::Mode::SHUFFLE;
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->snapshot_.radio) return false;  // a station has no order and no titles
    int value = (is_shuffle ? on : this->snapshot_.shuffle) ? MODE_SHUFFLE : 0;
    if (is_shuffle ? this->snapshot_.repeat_one : on) value |= MODE_REPEAT_ONE;
    // Only the newest wish counts; it holds both values.
    for (auto it = this->queue_.begin(); it != this->queue_.end();)
      it = it->op == Op::MODE ? this->queue_.erase(it) : it + 1;
    Command cmd;
    cmd.op = Op::MODE;
    cmd.value = value;
    cmd.sequence = ++this->mode_sequence_;
    this->mode_pending_ = true;
    this->snapshot_.shuffle = (value & MODE_SHUFFLE) != 0;
    this->snapshot_.repeat_one = (value & MODE_REPEAT_ONE) != 0;
    this->snapshot_.version++;
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
    return true;
  }

  // Reads the speaker's Sonos favorites on the command task. The result is
  // collected with take_favorites(). False while a read is still running.
  bool import_favorites() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->favorites_state_ == FavoritesState::RUNNING) return false;
    this->favorites_state_ = FavoritesState::RUNNING;
    this->favorites_.clear();
    Command cmd;
    cmd.op = Op::FAVORITES;
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
    return true;
  }

  enum class FavoritesState : uint8_t { IDLE, RUNNING, DONE, FAILED };

  // Loop thread: hands over a finished read once (DONE or FAILED).
  bool take_favorites(std::vector<Favorite> *out, bool *ok) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->favorites_state_ != FavoritesState::DONE && this->favorites_state_ != FavoritesState::FAILED)
      return false;
    *ok = this->favorites_state_ == FavoritesState::DONE;
    *out = std::move(this->favorites_);
    this->favorites_.clear();
    this->favorites_state_ = FavoritesState::IDLE;
    return true;
  }

  bool favorites_running() {
    std::lock_guard<std::mutex> lock(this->mutex_);
    return this->favorites_state_ == FavoritesState::RUNNING;
  }

  // Cover carousel: one page of the queue (0-based start). The answer is
  // collected with take_queue_page().
  void queue_page(int start, int count) {
    Command cmd;
    cmd.op = Op::QUEUE_PAGE;
    cmd.value = std::max(0, start);
    cmd.sequence = static_cast<uint32_t>(std::clamp(count, 1, 20));
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
  }
  bool take_queue_page(QueuePage *out) {
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (this->pages_.empty()) return false;
    *out = std::move(this->pages_.front());
    this->pages_.pop_front();
    return true;
  }
  // Cover carousel: plays the queue entry at the 0-based `index`.
  bool play_queue_index(int index) {
    if (index < 0) return false;
    Command cmd;
    cmd.op = Op::PLAY_INDEX;
    cmd.value = index;
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->queue_.push_back(cmd);
    this->wake_.notify_all();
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

  // Loop thread: persists playlist starts the tasks learned. Preferences are
  // not thread-safe, so the tasks only hand them over.
  void loop() {
    std::pair<std::string, std::vector<QueueTrack>> item;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (this->learned_.empty()) return;
      item = std::move(this->learned_.front());
      this->learned_.pop_front();
    }
    StoredStart stored{};
    stored.count = static_cast<uint8_t>(std::min(item.second.size(), FAST_START_TRACKS));
    for (size_t i = 0; i < stored.count; i++) {
      std::strncpy(stored.ids[i], item.second[i].id.c_str(), sizeof(stored.ids[i]) - 1);
      std::strncpy(stored.titles[i], item.second[i].title.c_str(), sizeof(stored.titles[i]) - 1);
    }
    auto pref = esphome::global_preferences->make_preference<StoredStart>(start_key_(item.first), true);
    if (pref.save(&stored)) ESP_LOGI(TAG, "Fast start stored (%u tracks)", stored.count);
  }

 private:
  enum class Op : uint8_t { PLAY, VOLUME, TRANSPORT, CHIME, FAVORITES, QUEUE_PAGE, PLAY_INDEX, MODE };
  struct Command {
    Op op{Op::PLAY};
    Kind kind{Kind::UNKNOWN};
    std::string uri;  // radio URL or Spotify id
    std::string title;
    std::vector<QueueTrack> first;  // learned playlist start (fast start)
    int value{0};
    uint32_t sequence{0};
  };
  struct Append {
    uint32_t sequence{0};
    std::string playlist;
    Enqueue container;
    std::vector<QueueTrack> first;
  };

  static uint32_t start_key_(const std::string &playlist) { return esphome::fnv1_hash("pw_sonos_start_" + playlist); }

  static std::vector<QueueTrack> load_start_(const std::string &playlist) {
    StoredStart stored{};
    auto pref = esphome::global_preferences->make_preference<StoredStart>(start_key_(playlist), true);
    std::vector<QueueTrack> out;
    if (!pref.load(&stored) || stored.count == 0 || stored.count > FAST_START_TRACKS) return out;
    for (size_t i = 0; i < stored.count; i++) {
      stored.ids[i][sizeof(stored.ids[i]) - 1] = '\0';
      stored.titles[i][sizeof(stored.titles[i]) - 1] = '\0';
      if (!is_base62_id(stored.ids[i])) return {};
      out.push_back({stored.ids[i], stored.titles[i]});
    }
    return out;
  }

  static void task_entry_(void *arg) { static_cast<Client *>(arg)->run_(); }
  static void background_entry_(void *arg) { static_cast<Client *>(arg)->run_background_(); }

  // Next command to run. While the background task appends, the speaker does
  // not answer AVTransport (step 17): a new playlist and Next/Previous wait for
  // it. Volume (RenderingControl) and Pause/Play (mute, see execute_) pass.
  static bool waits_for_append_(const Command &cmd) {
    return cmd.op == Op::PLAY || cmd.op == Op::CHIME || cmd.op == Op::FAVORITES || cmd.op == Op::QUEUE_PAGE ||
           cmd.op == Op::PLAY_INDEX || cmd.op == Op::MODE ||
           (cmd.op == Op::TRANSPORT && cmd.value != static_cast<int>(media_route::Transport::PLAY_PAUSE));
  }

  bool take_runnable_(Command *out) {
    for (auto it = this->queue_.begin(); it != this->queue_.end(); ++it) {
      if (this->appending_ && waits_for_append_(*it)) continue;
      *out = std::move(*it);
      this->queue_.erase(it);
      return true;
    }
    return false;
  }

  void run_() {
    uint32_t next_poll = 0;
    for (;;) {
      pw_quiet::hold();  // beta.13 (PW-FW-009)
      Command cmd;
      bool have = false;
      {
        std::unique_lock<std::mutex> lock(this->mutex_);
        have = this->take_runnable_(&cmd);
        const uint32_t now = esphome::millis();
        const uint32_t wait = static_cast<int32_t>(next_poll - now) > 0 ? next_poll - now : 0;
        if (!have && wait > 0) {
          this->wake_.wait_for(lock, std::chrono::milliseconds(wait));
          have = this->take_runnable_(&cmd);
        }
      }
      if (have) {
        this->execute_(cmd);
        next_poll = esphome::millis() + 300;  // reflect the command quickly
        continue;
      }
      if (static_cast<int32_t>(esphome::millis() - next_poll) >= 0) {
        const bool playing = this->poll_();
        next_poll = esphome::millis() + (playing ? 1000 : (this->host_copy_().empty() ? 10000 : 3000));
      }
    }
  }

  void run_background_() {
    for (;;) {
      Append job;
      {
        std::unique_lock<std::mutex> lock(this->mutex_);
        this->background_wake_.wait(lock, [this] { return this->append_pending_; });
        job = std::move(this->append_);
        this->append_pending_ = false;
      }
      pw_quiet::hold();  // beta.13 (PW-FW-009)
      this->append_rest_(job);
      std::lock_guard<std::mutex> lock(this->mutex_);
      this->appending_ = false;
      if (this->deferred_pause_) {
        Command pause;
        pause.op = Op::TRANSPORT;
        pause.value = DEFERRED_PAUSE;
        this->queue_.push_front(pause);
      }
      if (this->volume_retry_ >= 0) {  // volume the busy speaker did not apply
        bool queued = false;
        for (auto &cmd : this->queue_) {
          if (cmd.op == Op::VOLUME) queued = true;
        }
        if (!queued) {
          Command retry;
          retry.op = Op::VOLUME;
          retry.value = this->volume_retry_;
          this->queue_.push_front(retry);
        }
        this->volume_retry_ = -1;
      }
      this->wake_.notify_all();
    }
  }

  // ------------------------------------------------------------- network --

  std::string host_copy_() {
    std::lock_guard<std::mutex> lock(this->host_mutex_);
    return this->host_;
  }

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
    std::lock_guard<std::mutex> lock(this->host_mutex_);
    if (found != this->host_) ESP_LOGI(TAG, "Sonos target resolved");
    this->host_ = found;
    return true;
  }

  // POST one SOAP action. Keeps at most `max_bytes` of the response body.
  bool request_(const Soap &s, std::string *response = nullptr, int timeout_ms = 4000, size_t max_bytes = 16384) {
    std::string host = this->host_copy_();
    if (host.empty()) {
      if (!this->resolve_()) return false;
      host = this->host_copy_();
    }
    esp_http_client_config_t cfg{};
    cfg.host = host.c_str();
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
    // A rejection carries the UPnP errorCode in its body: read it even when
    // the caller wants no response, so the log names the cause.
    std::string fault;
    std::string *sink = response != nullptr ? response : (status != 200 ? &fault : nullptr);
    if (ok && sink != nullptr) {
      sink->clear();
      if (sink == &fault) max_bytes = 1024;
      char chunk[512];
      int n;
      while ((n = esp_http_client_read(client, chunk, sizeof(chunk))) > 0) {
        if (sink->size() + n <= max_bytes) sink->append(chunk, n);
      }
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    if (!ok) {
      bool appending;
      {
        std::lock_guard<std::mutex> lock(this->mutex_);
        appending = this->appending_;
      }
      // A busy speaker (background append) answers late; that is no reason
      // to re-resolve. Otherwise DHCP may have moved it.
      if (!appending) {
        std::lock_guard<std::mutex> lock(this->host_mutex_);
        this->host_.clear();
      }
      return false;
    }
    if (status != 200)
      ESP_LOGW(TAG, "%s rejected: HTTP %d, UPnP error %s", s.action.c_str(), status,
               upnp_error(sink != nullptr ? *sink : std::string()).c_str());
    return status == 200;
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
    bool appending;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      appending = this->appending_;
    }
    const uint32_t started = esphome::millis();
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
          this->station_track_uri_.clear();
        }
        this->snapshot_.version++;
        ESP_LOGW(TAG, "Play %s after %u ms (%s)", result == PlayResult::OK ? "started" : "failed",
                 static_cast<unsigned>(esphome::millis() - started),
                 cmd.kind == Kind::RADIO ? "radio" : cmd.first.empty() ? "full enqueue" : "fast start");
        return;
      }
      case Op::VOLUME: {
        // The speaker acknowledged SetVolume during a background append without
        // applying it (step 17). Read the value back; retry after the append.
        const bool ok = this->request_(set_volume(cmd.value));
        std::string answer;
        int actual = -1;
        if (ok && this->request_(rc("GetVolume"), &answer, 1500)) {
          const std::string value = xml_tag(answer, "CurrentVolume");
          if (!value.empty()) actual = std::atoi(value.c_str());
        }
        {
          std::lock_guard<std::mutex> lock(this->mutex_);
          if (actual >= 0 && actual != this->snapshot_.volume_pct) {
            this->snapshot_.volume_pct = actual;
            this->snapshot_.version++;
          }
          if (actual == cmd.value) {
            this->volume_retry_ = -1;
          } else if (appending) {
            this->volume_retry_ = cmd.value;
          }
        }
        ESP_LOGW(TAG, "Volume %d -> speaker %d (%s, %u ms%s)", cmd.value, actual, ok ? "ok" : "failed",
                 static_cast<unsigned>(esphome::millis() - started), appending ? ", during append" : "");
        return;
      }
      case Op::FAVORITES: {
        // Pages of 20: each favorite carries its full DIDL metadata.
        std::vector<Favorite> list;
        bool ok = true;
        const std::string host = this->host_copy_();
        for (uint32_t start = 0; start < FAVORITES_MAX; start += FAVORITES_PAGE) {
          std::string response;
          if (!this->request_(browse_favorites(start, FAVORITES_PAGE), &response, 8000, 65536)) {
            ok = false;
            break;
          }
          std::vector<Favorite> page = parse_favorites(response, host.empty() ? this->host_copy_() : host);
          const int returned = std::atoi(xml_tag(response, "NumberReturned").c_str());
          const int total = std::atoi(xml_tag(response, "TotalMatches").c_str());
          for (auto &item : page) list.push_back(std::move(item));
          if (returned < static_cast<int>(FAVORITES_PAGE) || start + returned >= static_cast<uint32_t>(total)) break;
        }
        {
          std::lock_guard<std::mutex> lock(this->mutex_);
          this->favorites_ = std::move(list);
          this->favorites_state_ = ok ? FavoritesState::DONE : FavoritesState::FAILED;
        }
        ESP_LOGI(TAG, "Sonos favorites read: %s (%u ms)", ok ? "ok" : "failed",
                 static_cast<unsigned>(esphome::millis() - started));
        return;
      }
      case Op::QUEUE_PAGE: {
        QueuePage page;
        page.start = cmd.value;
        std::string response;
        page.ok = this->request_(browse_queue(cmd.value, cmd.sequence), &response, 8000, 65536);
        if (page.ok) {
          page.entries = parse_queue_entries(response, this->host_copy_());
          page.total = std::atoi(xml_tag(response, "TotalMatches").c_str());
        }
        std::lock_guard<std::mutex> lock(this->mutex_);
        if (this->pages_.size() >= 4) this->pages_.pop_front();
        this->pages_.push_back(std::move(page));
        return;
      }
      case Op::PLAY_INDEX: {
        const bool ok = this->request_(seek_track(static_cast<uint32_t>(cmd.value) + 1)) &&
                        this->request_(pw_sonos::play());
        ESP_LOGI(TAG, "Carousel: queue track %d %s", cmd.value + 1, ok ? "playing" : "failed");
        return;
      }
      case Op::MODE: {
        // "Repeat all" from the Sonos app stays unless a title repeats.
        PlayMode mode;
        this->read_mode_(&mode);
        mode.shuffle = (cmd.value & MODE_SHUFFLE) != 0;
        if ((cmd.value & MODE_REPEAT_ONE) != 0) mode.repeat = Repeat::ONE;
        else if (mode.repeat == Repeat::ONE) mode.repeat = Repeat::OFF;
        const bool ok = this->request_(set_play_mode(mode));
        {
          std::lock_guard<std::mutex> lock(this->mutex_);
          if (this->mode_sequence_ == cmd.sequence) this->mode_pending_ = false;
        }
        const bool known = this->refresh_mode_();  // the speaker's answer counts, also after a refusal
        ESP_LOGW(TAG, "Play mode %s: %s (%u ms)", play_mode_name(mode), ok ? "ok" : known ? "refused" : "failed",
                 static_cast<unsigned>(esphome::millis() - started));
        return;
      }
      case Op::CHIME: {
        std::string answer;
        int actual = -1;
        if (this->request_(set_volume(cmd.value)) && this->request_(rc("GetVolume"), &answer, 1500)) {
          const std::string value = xml_tag(answer, "CurrentVolume");
          if (!value.empty()) actual = std::atoi(value.c_str());
        }
        const bool ok = actual == cmd.value && this->request_(set_uri(CHIME_URI, "")) &&
                        this->request_(pw_sonos::play());
        {
          std::lock_guard<std::mutex> lock(this->mutex_);
          if (actual >= 0) this->snapshot_.volume_pct = actual;
          this->station_.clear();
          this->station_uri_.clear();
          this->snapshot_.version++;
        }
        ESP_LOGW(TAG, "Alarm chime at %d%% (speaker %d): %s", cmd.value, actual, ok ? "playing" : "skipped");
        return;
      }
      case Op::TRANSPORT: {
        const auto action = static_cast<media_route::Transport>(cmd.value);
        bool ok;
        if (is_skip_(cmd.value) && !this->station_.empty()) {
          ok = true;  // a radio station has no tracks to skip (UPnP 701)
        } else if (cmd.value == RESTART) {
          ok = this->request_(seek_start());
        } else if (action == media_route::Transport::NEXT) {
          ok = this->request_(avt("Next"));
        } else if (action == media_route::Transport::PREVIOUS) {
          ok = this->request_(avt("Previous"));
        } else if (appending || cmd.value == DEFERRED_PAUSE) {
          ok = this->pause_while_appending_(cmd.value == DEFERRED_PAUSE);
        } else {
          std::string state;
          {
            std::lock_guard<std::mutex> lock(this->mutex_);
            state = this->snapshot_.transport_state;
          }
          ok = this->request_(state == "PLAYING" ? avt("Pause") : pw_sonos::play());
          if (ok) {  // show it now; the speaker may report late
            std::lock_guard<std::mutex> lock(this->mutex_);
            if (this->snapshot_.transport_state == "PLAYING") {
              this->position_base_ = this->snapshot_.position_seconds;
            } else {
              this->position_at_ms_ = esphome::millis();
            }
            this->snapshot_.transport_state = state == "PLAYING" ? "PAUSED_PLAYBACK" : "PLAYING";
            this->snapshot_.version++;
          }
        }
        if (appending)
          ESP_LOGW(TAG, "Transport during background append: %s after %u ms", ok ? "ok" : "failed",
                   static_cast<unsigned>(esphome::millis() - started));
        return;
      }
    }
  }

  // Pause/Play while the speaker appends: mute at once (RenderingControl still
  // answers), pause for real when the append is done, then unmute.
  static constexpr const char *CHIME_URI = "x-rincon-buzzer:0";  // Sonos alarm chime
  static constexpr int DEFERRED_PAUSE = 100;
  static constexpr int RESTART = 101;  // Previous pressed once: current track from the start
  static constexpr int MODE_SHUFFLE = 1, MODE_REPEAT_ONE = 2;
  static constexpr uint32_t MODE_POLL_MS = 5000;

  bool read_mode_(PlayMode *out) {
    std::string answer;
    return this->request_(avt("GetTransportSettings"), &answer, 1500) &&
           parse_play_mode(xml_tag(answer, "PlayMode"), out);
  }
  // Takes the speaker's mode over, also a change from the Sonos app. A newer
  // wish of the user stays until its own command ran.
  bool refresh_mode_() {
    PlayMode mode;
    this->mode_read_at_ms_ = esphome::millis();
    const bool known = this->read_mode_(&mode);
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (!known) return false;  // again after MODE_POLL_MS
    if (this->mode_pending_) return true;
    const bool one = mode.repeat == Repeat::ONE;
    if (mode.shuffle != this->snapshot_.shuffle || one != this->snapshot_.repeat_one) {
      this->snapshot_.shuffle = mode.shuffle;
      this->snapshot_.repeat_one = one;
      this->snapshot_.version++;
    }
    return true;
  }
  static bool is_skip_(int value) {
    return value == static_cast<int>(media_route::Transport::NEXT) ||
           value == static_cast<int>(media_route::Transport::PREVIOUS) || value == RESTART;
  }
  bool pause_while_appending_(bool append_done) {
    bool playing, deferred;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      playing = this->snapshot_.transport_state == "PLAYING";
      deferred = this->deferred_pause_;
    }
    if (append_done) {  // queued by the background task
      if (!deferred) return true;
      const bool paused = this->request_(avt("Pause"));
      this->request_(rc("SetMute", "<DesiredMute>0</DesiredMute>"));
      std::lock_guard<std::mutex> lock(this->mutex_);
      this->deferred_pause_ = false;
      return paused;
    }
    const bool ok = this->request_(rc("SetMute", playing ? "<DesiredMute>1</DesiredMute>" : "<DesiredMute>0</DesiredMute>"));
    if (ok) {
      std::lock_guard<std::mutex> lock(this->mutex_);
      this->deferred_pause_ = playing;
      if (playing) {
        this->position_base_ = this->snapshot_.position_seconds;
      } else {
        this->position_at_ms_ = esphome::millis();
      }
      this->snapshot_.transport_state = playing ? "PAUSED_PLAYBACK" : "PLAYING";
      this->snapshot_.version++;
    }
    return ok;
  }

  bool start_queue_() {
    if (!this->request_(set_uri("x-rincon-queue:" + this->target_uuid_copy_() + "#0", ""))) return false;
    this->request_(set_play_mode({}));  // shuffle and repeat off: episodes from part 1
    this->mode_read_at_ms_ = esphome::millis() - MODE_POLL_MS;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (!this->mode_pending_) this->snapshot_.shuffle = this->snapshot_.repeat_one = false;
    }
    this->request_(avt("Seek", "<Unit>TRACK_NR</Unit><Target>1</Target>"));
    return this->request_(pw_sonos::play());
  }

  PlayResult play_(const Command &cmd) {
    if (!this->ensure_standalone_()) return PlayResult::FAILED;
    if (cmd.kind == Kind::RADIO) {
      if (!this->request_(set_uri(radio_transport_uri(cmd.uri), radio_metadata(cmd.title)))) {
        ESP_LOGW(TAG, "Radio stream refused: %s", radio_transport_uri(cmd.uri).c_str());
        return PlayResult::FAILED;
      }
      return this->request_(pw_sonos::play()) ? PlayResult::OK : PlayResult::FAILED;
    }
    uint32_t sn, sid;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      sn = this->sn_;
      sid = this->sid_;
    }
    if (sid == 0 || sn == 0) return PlayResult::UNSUPPORTED;
    const Enqueue container = spotify_enqueue({cmd.kind, cmd.uri}, sid, sn);
    if (!this->request_(avt("RemoveAllTracksFromQueue"))) return PlayResult::FAILED;

    // Fast start: the learned first tracks play at once (1.1 s on the Roam 2),
    // the background task appends the whole playlist and removes the duplicates.
    if (cmd.kind == Kind::SPOTIFY_PLAYLIST && !cmd.first.empty()) {
      bool queued = true;
      for (const auto &track : cmd.first)
        queued = queued && this->request_(add_to_queue(spotify_enqueue({Kind::SPOTIFY_TRACK, track.id}, sid, sn,
                                                                       track.title)));
      if (queued && this->start_queue_()) {
        // Read the new title while the speaker still answers quickly; during
        // the append it reports state late (step 16).
        const uint32_t deadline = esphome::millis() + 3000;
        std::string transport;
        while (static_cast<int32_t>(deadline - esphome::millis()) > 0 &&
               (!this->request_(avt("GetTransportInfo"), &transport, 1500) ||
                xml_tag(transport, "CurrentTransportState") != "PLAYING"))
          vTaskDelay(pdMS_TO_TICKS(150));
        this->poll_();
        std::lock_guard<std::mutex> lock(this->mutex_);
        this->append_ = {cmd.sequence, cmd.uri, container, cmd.first};
        this->append_pending_ = true;
        this->appending_ = true;
        this->background_wake_.notify_one();
        return PlayResult::OK;
      }
      ESP_LOGW(TAG, "Fast start failed; enqueueing the whole playlist");
      if (!this->request_(avt("RemoveAllTracksFromQueue"))) return PlayResult::FAILED;
    }

    // Full enqueue: the speaker expands the whole container before it answers
    // (3,830 tracks: ~18 s).
    std::string added;
    if (!this->request_(add_to_queue(container), &added, 120000)) {
      ESP_LOGW(TAG, "Enqueue did not answer in time");
      return PlayResult::FAILED;
    }
    if (!this->start_queue_()) return PlayResult::FAILED;
    if (cmd.kind == Kind::SPOTIFY_PLAYLIST) this->learn_start_(cmd.uri, 0);
    return PlayResult::OK;
  }

  // Reads the playlist's first tracks from the queue, starting at `offset`.
  std::vector<QueueTrack> read_queue_(uint32_t offset) {
    std::string response;
    if (!this->request_(browse_queue(offset, FAST_START_TRACKS), &response, 8000)) return {};
    return parse_queue_tracks(response);
  }

  void learn_start_(const std::string &playlist, uint32_t offset) {
    std::vector<QueueTrack> tracks = this->read_queue_(offset);
    if (tracks.empty()) return;
    for (const auto &track : tracks)
      if (track.id.empty()) return;  // only Spotify tracks can be re-enqueued
    std::lock_guard<std::mutex> lock(this->mutex_);
    this->learned_.emplace_back(playlist, std::move(tracks));
  }

  // Background task: append the whole playlist behind the fast-start tracks.
  void append_rest_(const Append &job) {
    const uint32_t started = esphome::millis();
    const bool ok = this->request_(add_to_queue(job.container), nullptr, 120000);
    ESP_LOGW(TAG, "Background append %s after %u ms", ok ? "done" : "failed",
             static_cast<unsigned>(esphome::millis() - started));
    if (!ok) return;
    {
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (this->play_sequence_ != job.sequence) return;  // a newer selection replaces this queue
    }
    const uint32_t n = job.first.size();
    const std::vector<QueueTrack> appended = this->read_queue_(n);
    bool same = appended.size() == n;
    for (size_t i = 0; same && i < n; i++) same = appended[i].id == job.first[i].id;
    if (same) {
      this->request_(remove_track_range(n + 1, n), nullptr, 8000);
    } else {
      // The playlist changed since it was learned: keep the queue, store the new start.
      ESP_LOGW(TAG, "Playlist start changed; relearning");
      this->learn_start_(job.playlist, n);
    }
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
    {
      // The speaker answers late while it appends; keep the command task free
      // for volume and transport and show the last state meanwhile.
      std::lock_guard<std::mutex> lock(this->mutex_);
      if (this->appending_) {
        if (this->snapshot_.transport_state == "PLAYING") {
          const uint32_t position =
              this->position_base_ + (esphome::millis() - this->position_at_ms_) / 1000;
          if (position != this->snapshot_.position_seconds) {
            this->snapshot_.position_seconds = position;
            this->snapshot_.version++;
          }
        }
        return true;
      }
    }
    std::string transport, position, volume;
    const bool ok = this->request_(avt("GetTransportInfo"), &transport) &&
                    this->request_(avt("GetPositionInfo"), &position) &&
                    this->request_(rc("GetVolume"), &volume);
    const std::string host = this->host_copy_();
    if (ok && !this->station_.empty()) {
      // A redirecting stream reports the redirect target as TrackURI while
      // the transport URI stays ours (Bayern 3, step 23): accept it once.
      const std::string track = xml_unescape(xml_tag(position, "TrackURI"));
      if (track != this->station_uri_ && track != this->station_track_uri_) {
        std::string media;
        if (this->request_(avt("GetMediaInfo"), &media, 1500) &&
            xml_unescape(xml_tag(media, "CurrentURI")) == this->station_uri_)
          this->station_track_uri_ = track;
      }
    } else if (ok) {
      // A stream the knob did not start: one GetMediaInfo per new track tells
      // whether a catalog station plays (greyed skips, station title, cover).
      const std::string track = xml_unescape(xml_tag(position, "TrackURI"));
      const bool streamy = track.rfind("x-rincon-mp3radio:", 0) == 0 ||
                           xml_unescape(xml_tag(position, "TrackMetaData")).find("r:streamContent>") != std::string::npos;
      std::string media;
      if (streamy && track != this->probed_track_uri_) {
        this->probed_track_uri_ = track;
        if (this->request_(avt("GetMediaInfo"), &media, 1500)) {
          const std::string current = xml_unescape(xml_tag(media, "CurrentURI"));
          std::lock_guard<std::mutex> lock(this->mutex_);
          for (const auto &station : this->stations_) {
            if (station.uri != current) continue;
            this->station_ = station.title;
            this->station_uri_ = current;
            this->station_track_uri_ = track == current ? "" : track;
            ESP_LOGW(TAG, "Radio recognised: %s", station.title.c_str());
            break;
          }
        }
      }
    }
    if (ok) {
      // The carousel browses Q:0, the queue the knob and the Sonos app fill.
      // Music Assistant and other cloud queues play x-rincon-queue:<uuid>#<n>
      // with n != 0: their tracks are not in Q:0. One GetMediaInfo per track.
      const std::string track = xml_unescape(xml_tag(position, "TrackURI"));
      std::string media;
      if (track != this->queue_probed_track_uri_ && this->request_(avt("GetMediaInfo"), &media, 1500)) {
        this->queue_probed_track_uri_ = track;
        this->local_queue_ = is_local_queue(xml_unescape(xml_tag(media, "CurrentURI")));
      }
    }
    if (ok && esphome::millis() - this->mode_read_at_ms_ >= MODE_POLL_MS) this->refresh_mode_();
    std::lock_guard<std::mutex> lock(this->mutex_);
    if (!ok && this->appending_) return true;  // append started meanwhile: speaker busy, not gone
    Snapshot next = this->snapshot_;
    next.reachable = ok;
    if (ok) {
      next.transport_state = xml_tag(transport, "CurrentTransportState");
      const std::string meta = xml_unescape(xml_tag(position, "TrackMetaData"));
      const std::string stream = xml_unescape(xml_tag(meta, "r:streamContent"));
      const std::string title = xml_unescape(xml_tag(meta, "dc:title"));
      const std::string creator = xml_unescape(xml_tag(meta, "dc:creator"));
      const std::string track_uri = xml_unescape(xml_tag(position, "TrackURI"));
      if (!this->station_.empty() && track_uri != this->station_uri_ && track_uri != this->station_track_uri_) {
        this->station_.clear();  // something else plays now (Sonos app, other route)
        this->station_uri_.clear();
        this->station_track_uri_.clear();
      }
      next.radio = !this->station_.empty();
      // Radio art from the speaker is a generic tile: the catalog cover is used.
      next.cover = next.radio ? "" : album_art_url(host, xml_unescape(xml_tag(meta, "upnp:albumArtURI")));
      if (!this->station_.empty()) {  // radio: station as title, running song as artist line
        next.title = this->station_;
        next.artist = stream;
      } else if (looks_like_stream_file(title)) {  // a stream the knob did not start
        next.title = stream;
        next.artist = "";
      } else {
        next.title = title;
        next.artist = creator;
      }
      next.position_seconds = parse_hms(xml_tag(position, "RelTime"));
      this->position_base_ = next.position_seconds;
      this->position_at_ms_ = esphome::millis();
      next.duration_seconds = parse_hms(xml_tag(position, "TrackDuration"));
      const std::string vol = xml_tag(volume, "CurrentVolume");
      next.volume_pct = vol.empty() ? -1 : std::atoi(vol.c_str());
      next.learned_sn = learned_account(track_uri);
      next.track_number = std::atoi(xml_tag(position, "Track").c_str());
      next.queue = this->local_queue_ && next.track_number > 0 && !next.radio && stream.empty() && !looks_like_stream_file(title);
    }
    const bool changed = next.reachable != this->snapshot_.reachable ||
                         next.transport_state != this->snapshot_.transport_state ||
                         next.title != this->snapshot_.title || next.artist != this->snapshot_.artist ||
                         next.position_seconds != this->snapshot_.position_seconds ||
                         next.duration_seconds != this->snapshot_.duration_seconds ||
                         next.volume_pct != this->snapshot_.volume_pct || next.learned_sn != this->snapshot_.learned_sn ||
                         next.track_number != this->snapshot_.track_number || next.queue != this->snapshot_.queue;
    if (changed) {
      next.version = this->snapshot_.version + 1;
      this->snapshot_ = next;
    }
    return ok && next.transport_state == "PLAYING";
  }

  std::mutex mutex_;
  std::condition_variable wake_;             // command task
  std::condition_variable background_wake_;  // background task
  std::deque<Command> queue_;
  Snapshot snapshot_;
  TaskHandle_t task_{nullptr};
  TaskHandle_t background_task_{nullptr};
  uint32_t play_sequence_{0};
  Append append_;
  bool append_pending_{false};
  bool appending_{false};  // background append running: new playlists wait
  int volume_retry_{-1};   // volume to apply again after the append
  bool mode_pending_{false};  // a shuffle/repeat wish waits for the speaker
  uint32_t mode_sequence_{0};
  bool deferred_pause_{false};  // muted during the append; pause when it is done
  std::deque<std::pair<std::string, std::vector<QueueTrack>>> learned_;  // to persist (loop thread)
  std::vector<Favorite> favorites_;
  FavoritesState favorites_state_{FavoritesState::IDLE};
  std::deque<QueuePage> pages_;  // carousel answers (loop thread takes them)
  static constexpr uint32_t FAVORITES_PAGE = 20;
  static constexpr uint32_t FAVORITES_MAX = 100;
  // Configuration (mutex).
  std::string target_uuid_;
  uint32_t sn_{0};
  uint32_t sid_{9};
  // Speaker address (host_mutex_); both tasks use it.
  std::mutex host_mutex_;
  std::string host_;
  // Command-task state.
  uint32_t mode_read_at_ms_{0};  // last GetTransportSettings
  uint32_t position_base_{0};    // last polled position (seconds)
  uint32_t position_at_ms_{0};   // when it was polled
  std::string station_;
  std::string station_uri_;
  std::string station_track_uri_;  // redirect target the speaker reports
  std::string probed_track_uri_;   // last stream checked against stations_
  std::string queue_probed_track_uri_;  // last track checked for the Q:0 transport
  bool local_queue_{false};         // the transport plays x-rincon-queue:<uuid>#0
  std::vector<Station> stations_;
  uint32_t last_previous_ms_{0};
  bool had_previous_{false};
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
  media_route::route.mode = [](media_route::Mode which, bool on) { return client.mode(which, on); };
  media_route::route.chime = [](int pct) { return client.chime(pct); };
}

// Every Sonos speaker on the network with its room name (web interface,
// speaker choice). Blocks ~2.5 s plus one description request per speaker;
// call from the web server task, never from the ESPHome loop.
struct Speaker {
  std::string uuid, host, room, model;
};

// First `max_bytes` of a speaker page, read into PSRAM (malloc stays internal
// under CONFIG_SPIRAM_USE_CAPS_ALLOC; a growing std::string ran it out).
inline std::string http_get_head(const std::string &host, const char *path, size_t max_bytes = 4096) {
  esp_http_client_config_t cfg{};
  cfg.host = host.c_str();
  cfg.port = 1400;
  cfg.path = path;
  cfg.timeout_ms = 1500;
  cfg.transport_type = HTTP_TRANSPORT_OVER_TCP;
  esp_http_client_handle_t c = esp_http_client_init(&cfg);
  if (c == nullptr) return "";
  char *buf = static_cast<char *>(heap_caps_malloc(max_bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
  size_t len = 0;
  if (buf != nullptr && esp_http_client_open(c, 0) == ESP_OK && esp_http_client_fetch_headers(c) >= 0 &&
      esp_http_client_get_status_code(c) == 200) {
    int n;
    while (len < max_bytes && (n = esp_http_client_read(c, buf + len, max_bytes - len)) > 0) len += n;
  }
  esp_http_client_close(c);
  esp_http_client_cleanup(c);
  std::string head;
  if (buf != nullptr) {
    // Keep only the part with the names: a small internal string.
    const std::string all(buf, len);
    heap_caps_free(buf);
    for (const char *tag : {"roomName", "modelName"}) {
      const std::string value = xml_tag(all, tag);
      head += "<" + std::string(tag) + ">" + value + "</" + std::string(tag) + ">";
    }
  }
  return head;
}

inline std::vector<Speaker> scan_speakers() {
  std::vector<Speaker> found;
  const int sock = lwip_socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
  if (sock < 0) return found;
  timeval tv{0, 250000};
  lwip_setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
  sockaddr_in dst{};
  dst.sin_family = AF_INET;
  dst.sin_port = htons(1900);
  dst.sin_addr.s_addr = inet_addr("239.255.255.250");
  for (int i = 0; i < 3; i++)
    lwip_sendto(sock, SSDP_SEARCH, std::strlen(SSDP_SEARCH), 0, reinterpret_cast<sockaddr *>(&dst), sizeof(dst));
  char buffer[1024];
  const uint32_t deadline = esphome::millis() + 2500;
  while (static_cast<int32_t>(deadline - esphome::millis()) > 0 && found.size() < 32) {
    const int n = lwip_recvfrom(sock, buffer, sizeof(buffer) - 1, 0, nullptr, nullptr);
    if (n <= 0) continue;
    Speaker s;
    if (!parse_ssdp(std::string(buffer, n), &s.uuid, &s.host)) continue;
    bool known = false;
    for (const auto &f : found) known = known || f.uuid == s.uuid;
    if (!known) found.push_back(s);
  }
  lwip_close(sock);
  for (auto &s : found) {
    const std::string xml = http_get_head(s.host, "/xml/device_description.xml");
    s.room = xml_unescape(xml_tag(xml, "roomName"));
    s.model = xml_unescape(xml_tag(xml, "modelName"));
  }
  return found;
}

}  // namespace pw_sonos
