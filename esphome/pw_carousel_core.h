#pragma once
// 4.1 beta.3: cover carousel model (docs/v41-turnpilot-benchmark.md).
//
// On the full-screen cover a horizontal swipe browses the queue: earlier and
// later tracks, as far as the queue goes. A tap starts the shown track; after
// IDLE_MS without input the carousel returns to the playing track. This part
// holds no LVGL or network code, so it runs in the host tests.
//
// Indices are 0-based queue positions. The provider (Sonos Direkt or Music
// Assistant through Home Assistant) answers page requests with entries.

#include <cstdint>
#include <map>
#include <string>
#include <utility>

namespace pw_carousel {

static constexpr int PAGE = 10;                // entries per request
static constexpr uint32_t IDLE_MS = 6000;      // back to the playing track
static constexpr uint32_t RETRY_MS = 5000;     // unanswered page request
static constexpr int KEEP = 30;                // entries kept around the target

struct Entry {
  std::string title;
  std::string artist;
  std::string art;  // cover URL, "" for none
  std::string ref;  // provider reference that starts this track
};

class Model {
 public:
  // Swipe on the cover: open the carousel one step away from the playing
  // track (delta -1 or +1). The queue is read again on every open: it may
  // have changed in the Sonos or Music Assistant app meanwhile.
  void open(int delta, uint32_t now) {
    this->entries_.clear();
    this->requested_.clear();
    this->generation_ = 0;
    this->current_ = -1;
    this->total_ = 0;
    this->open_ = true;
    this->offset_ = 0;
    this->last_input_ = now;
    this->step(delta, now);
  }
  void close() {
    this->open_ = false;
    this->offset_ = 0;
  }
  bool is_open() const { return this->open_; }

  // Queue position of the playing track and queue length. A different
  // generation (another queue) drops every entry and pending request.
  void set_queue(int current, int total, uint32_t generation) {
    const bool other = generation != this->generation_;
    const bool replaced = this->generation_ != 0;
    if (other) {
      this->entries_.clear();
      this->requested_.clear();
      this->generation_ = generation;
    }
    const int before = other ? -1 : this->target();
    this->current_ = current;
    this->total_ = total;
    // Keep the browsed track when the playing one moves on.
    // The first answer keeps the swipe made while the queue was unknown.
    if (other && replaced) this->offset_ = 0;
    else if (before >= 0 && this->open_ && current >= 0) this->offset_ = before - current;
    this->clamp_();
  }
  bool known() const { return this->current_ >= 0 && this->total_ > 0; }
  int current() const { return this->current_; }
  int total() const { return this->total_; }
  int offset() const { return this->offset_; }
  uint32_t generation() const { return this->generation_; }

  void put(int index, Entry entry) {
    if (index < 0 || (this->total_ > 0 && index >= this->total_)) return;
    this->entries_[index] = std::move(entry);
    this->prune_();
  }
  const Entry *entry(int index) const {
    auto it = this->entries_.find(index);
    return it == this->entries_.end() ? nullptr : &it->second;
  }

  // Moves the browsed position. False at either end of the queue.
  bool step(int delta, uint32_t now) {
    this->last_input_ = now;
    const int before = this->offset_;
    this->offset_ += delta;
    this->clamp_();
    this->prune_();
    return this->offset_ != before;
  }
  // Browsed queue position, -1 while the queue is unknown.
  int target() const { return this->known() ? this->current_ + this->offset_ : -1; }
  bool expired(uint32_t now) const { return this->open_ && now - this->last_input_ >= IDLE_MS; }

  // Next page to ask the provider for: the page of the browsed track first,
  // then the pages of its neighbours. `start` -1 means "the page around the
  // playing track" (queue not known yet).
  bool next_request(int *start, int *count, uint32_t now) {
    if (!this->open_) return false;
    if (!this->known()) return this->ask_(-1, now, start, count);
    const int target = this->target();
    for (int index : {target, target + 1, target - 1, target + 2}) {
      if (index < 0 || index >= this->total_ || this->entry(index) != nullptr) continue;
      if (this->ask_(index - index % PAGE, now, start, count)) return true;
    }
    return false;
  }
  // The provider answered (or failed) the page at `start`.
  void answered(int start) { this->requested_.erase(start); }

 private:
  bool ask_(int page, uint32_t now, int *start, int *count) {
    auto it = this->requested_.find(page);
    if (it != this->requested_.end() && now - it->second < RETRY_MS) return false;
    this->requested_[page] = now;
    *start = page;
    *count = PAGE;
    return true;
  }
  void clamp_() {
    if (!this->known()) return;
    const int low = -this->current_, high = this->total_ - 1 - this->current_;
    if (this->offset_ < low) this->offset_ = low;
    if (this->offset_ > high) this->offset_ = high;
  }
  void prune_() {
    const int centre = this->target() >= 0 ? this->target() : this->current_;
    if (centre < 0) return;
    for (auto it = this->entries_.begin(); it != this->entries_.end();) {
      const int distance = it->first > centre ? it->first - centre : centre - it->first;
      it = distance > KEEP ? this->entries_.erase(it) : std::next(it);
    }
  }

  bool open_{false};
  int offset_{0};
  int current_{-1};
  int total_{0};
  uint32_t generation_{0};
  uint32_t last_input_{0};
  std::map<int, Entry> entries_;
  std::map<int, uint32_t> requested_;
};

// FNV-1a: queue identity as a generation number.
inline uint32_t generation_of(const std::string &queue) {
  uint32_t h = 2166136261u;
  for (unsigned char c : queue) {
    h ^= c;
    h *= 16777619u;
  }
  return h == 0 ? 1 : h;
}

// Caption above the browsed title.
// `stations`: the carousel pages through the radio list (beta.4).
inline std::string caption(int offset, bool stations = false) {
  const char *noun = stations ? "Sender" : "Titel";
  if (offset == 0) return "Läuft gerade";
  if (offset == 1) return std::string("Nächster ") + noun;
  if (offset == -1) return std::string("Voriger ") + noun;
  const int n = offset > 0 ? offset : -offset;
  return std::to_string(n) + " " + noun + (offset > 0 ? " weiter" : " zurück");
}

}  // namespace pw_carousel
